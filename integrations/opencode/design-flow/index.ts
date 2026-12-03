// Design-flow turn hook for OpenCode V2.
//
// The design tracker (design_flow.py) only helps when it is called. A model that continues an old plan after a
// context compaction does not call it. This plugin calls it for the model:
//   - at every user message it runs `design_flow.py brief` and puts the answer into the session instructions
//     (key "design-flow"): the open gate, how to close it, a stall or stop notice (deterministic text, so the
//     entry does not change and does not invalidate prompt caches when the design state did not change);
//   - after every execution of design_flow.py it refreshes that entry;
//   - inside a long turn it adds a notice when many tool calls or new scripts in the design folder went by
//     without running the tracker;
//   - at the stop level of the tracker it refuses the creation of new scripts inside the design folder tree.
// A user turn counts for the stall check only when the turn before it worked on the design, so questions and
// unrelated tasks do not count. A project without a design_state.md is scanned once per user turn and left alone.
// Nothing here ever throws into the prompt path.
//
// Install: copy this folder to <project>/.opencode/plugins/design-flow/ or to ~/.config/opencode/plugins/design-flow/
// (the console offers a checkbox for it when installing the skills; delete plugins/design-flow/ to disable).
// Options (opencode.json "plugins": [{ "package": "./.opencode/plugins/design-flow", "options": {...} }]):
//   block: false  -> never refuse a new script;   debug: true -> write debug.log next to this file.

import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import * as fs from "node:fs"
import * as os from "node:os"
import * as path from "node:path"

const KEY = "design-flow"
const STATE = "design_state.md"
const SKIP = new Set(["node_modules", ".git", ".venv", "venv", "virtuoso-bridge-lite", "__pycache__", ".opencode", "simulation"])
const DRIFT_CALLS = 25 // tool calls on the design in one turn without the tracker
const DRIFT_SCRIPTS = 3 // new scripts in the design folder in one turn without the tracker
const TRACKER_CMD = /\bdesign_flow\.py["']?\s+(init|next|brief|gate|skip|reopen|decide|log|exception|note|status)\b/
const DIR_ARG = /--dir\s+(?:"([^"]+)"|'([^']+)'|([^\s"';&|)]+))/ // the same expression as _DIR_ARG in hooks/design_flow_hook.py
const ROOT_DESIGN_TOKEN =
  /\b(design_state\.md|spec\.json|\.design_flow\.json|virtuoso-bridge|spectre|analog_calc|serdes_calc|gmid_lut|spec_check|netlist_tool|netlist_anatomy|op_table|wave_plot|results_to_csv|export_view_image|symbol_gen|inspect_cell_info|maestro_corners|create_and_run_maestro|run_spectre|run_variants)\b|\b[\w.-]+\.(scs|ocn|il|va|vams|s4p|sp|cir|raw|psf|csv|py)\b/i

type Stats = {
  calls: number
  scripts: Set<string>
  told: number
  level: number
  touched: boolean
  scanned: boolean
  all: string[]
  folder?: string
  selected?: string
}

function isFile(p: string): boolean {
  try {
    return fs.statSync(p).isFile()
  } catch {
    return false
  }
}

function toolkit(): string | undefined {
  try {
    return fs.readFileSync(path.join(os.homedir(), ".virtuoso-bridge", "toolkit_dir.txt"), "utf8").trim() || undefined
  } catch {
    return undefined
  }
}

function findPython(dir: string): string {
  const roots = [dir, toolkit()].filter((r): r is string => !!r)
  for (const root of roots)
    for (const rel of [["Scripts", "python.exe"], ["bin", "python"]]) {
      const p = path.join(root, "virtuoso-bridge-lite", ".venv", ...rel)
      if (isFile(p)) return p
    }
  return process.platform === "win32" ? "python" : "python3"
}

function findTracker(dir: string): string | undefined {
  const tail = ["skills", "analog-design-methodology", "scripts", "design_flow.py"]
  return [path.join(dir, ".opencode", ...tail), path.join(os.homedir(), ".config", "opencode", ...tail)].find(isFile)
}

/** Folders holding design_state.md: paths named in AGENTS.md always come before unregistered folders found by scanning. */
function stateFolders(dir: string): string[] {
  const age = (f: string) => {
    try {
      return fs.statSync(path.join(f, STATE)).mtimeMs
    } catch {
      return 0
    }
  }
  const named = new Set<string>()
  try {
    for (const line of fs.readFileSync(path.join(dir, "AGENTS.md"), "utf8").split(/\r?\n/)) {
      if (!/Design state file|設計進度檔/.test(line)) continue
      for (const m of line.matchAll(/`([^`<>]*design_state\.md)`/g)) {
        const p = path.resolve(dir, m[1])
        if (isFile(p)) named.add(path.dirname(p))
      }
    }
  } catch {}
  const scanned = new Set<string>()
  let seen = 0
  const walk = (folder: string, depth: number) => {
    if (seen > 3000) return
    let entries: fs.Dirent[] = []
    try {
      entries = fs.readdirSync(folder, { withFileTypes: true })
    } catch {
      return
    }
    seen += entries.length
    const resolved = path.resolve(folder)
    if (entries.some((e) => e.isFile() && e.name === STATE) && !named.has(resolved)) scanned.add(resolved)
    if (depth >= 3) return
    for (const e of entries) if (e.isDirectory() && !SKIP.has(e.name) && !e.name.startsWith(".")) walk(path.join(folder, e.name), depth + 1)
  }
  walk(dir, 0)
  return [...[...named].sort((a, b) => age(b) - age(a)), ...[...scanned].sort((a, b) => age(b) - age(a))]
}

function run(file: string, args: string[], cwd: string): Promise<string> {
  return new Promise((resolve) => {
    try {
      execFile(
        file,
        args,
        { cwd, timeout: 20_000, windowsHide: true, maxBuffer: 1 << 20, env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" } },
        (_error, stdout) => resolve(typeof stdout === "string" ? stdout : ""),
      )
    } catch {
      resolve("")
    }
  })
}

const slashed = (text: string) => text.replace(/\\+/g, "/").toLowerCase()

/** True when `full` lies inside `folder` (including subfolders), excluding tool/sim/hidden directories. */
function inDesignTree(folder: string, full: string): boolean {
  const rel = path.relative(path.resolve(folder), path.resolve(full))
  if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) return false
  const first = rel.split(/[\\/]/)[0]
  return !SKIP.has(first) && !first.startsWith(".")
}

/** True only when a tool call actually ran design_flow.py (not when searching or reading files mentioning its name). */
function ranTracker(tool: string | undefined, input: Record<string, unknown> | undefined): boolean {
  if (!input) return false
  if (input.tool === "design_flow") return true
  if (tool === "shell" || tool === "bash") return TRACKER_CMD.test(String(input.command ?? ""))
  if (tool === "execute") return /run_tool\s*\([^)]*["']design_flow["']/.test(String(input.code ?? ""))
  return false
}

/** Extract --dir passed to design_flow.py so switching designs in a multi-block workspace updates the active folder. */
function trackerDirArg(dir: string, input: Record<string, unknown> | undefined): string | undefined {
  if (!input) return undefined
  if (Array.isArray(input.args)) {
    const idx = input.args.indexOf("--dir")
    if (idx >= 0 && typeof input.args[idx + 1] === "string") return path.resolve(dir, input.args[idx + 1])
  }
  const text = typeof input.args === "string" ? input.args : String(input.command ?? input.code ?? "")
  const m = text.match(DIR_ARG)
  const raw = m?.[1] ?? m?.[2] ?? m?.[3]
  return raw ? path.resolve(dir, raw) : undefined
}

/** True when a tool input works on the design: inside its subfolder, or (when at project root) on design artifacts/tools. */
function inFolder(dir: string, folder: string | undefined, input: unknown): boolean {
  if (!folder) return false
  const text = slashed(JSON.stringify(input ?? {}))
  const rel = slashed(path.relative(dir, folder))
  if (!rel) return ROOT_DESIGN_TOKEN.test(text)
  const full = slashed(path.resolve(folder))
  if (text.includes(full)) return true
  return new RegExp(`(^|[^a-z0-9_.-])${rel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(/|"|$)`).test(text)
}

export default Plugin.define({
  id: "design-flow",
  async setup(ctx) {
    const dir = ctx.location.directory
    const options = (ctx.options ?? {}) as { block?: boolean; debug?: boolean }
    const stats = new Map<string, Stats>()
    const last = new Map<string, string>()

    const debug = (...parts: unknown[]) => {
      if (!options.debug && process.env.DESIGN_FLOW_DEBUG !== "1") return
      try {
        const line = parts.map((p) => (typeof p === "string" ? p : JSON.stringify(p))).join(" ")
        fs.appendFileSync(path.join(dir, ".opencode", "plugins", "design-flow", "debug.log"), `${new Date().toISOString()} ${line}\n`)
      } catch {}
    }

    const of = (sessionID: string): Stats => {
      let s = stats.get(sessionID)
      if (!s) stats.set(sessionID, (s = { calls: 0, scripts: new Set(), told: 0, level: 0, touched: false, scanned: false, all: [] }))
      return s
    }

    const refreshFolders = (s: Stats) => {
      if (!s.scanned) {
        s.all = stateFolders(dir)
        s.scanned = true
      }
      s.folder = s.selected && isFile(path.join(s.selected, STATE)) ? s.selected : s.all[0]
    }

    /** Text of the tracker for the active design of this project; "" when there is none. */
    const brief = async (s: Stats, turn: boolean, prompt = false): Promise<string> => {
      const tracker = findTracker(dir)
      refreshFolders(s)
      const folder = s.folder
      if (!tracker || !folder) return ""
      const out = (
        await run(
          findPython(dir),
          [tracker, "brief", ...(prompt ? ["--prompt"] : []), ...(turn ? ["--turn"] : []), "--dir", folder],
          dir,
        )
      ).trim()
      s.level = /^STOP: /m.test(out) ? 2 : /^STALLED: /m.test(out) ? 1 : 0
      return out
    }

    const put = async (sessionID: string, s: Stats, body: string, notice = "") => {
      if (!body) {
        if (last.has(sessionID)) {
          last.delete(sessionID)
          await ctx.session.instructions.entry.remove({ sessionID, key: KEY }).catch(() => {})
        }
        return
      }
      const where = s.folder ? path.relative(dir, s.folder) || "." : "."
      const others = s.all
        .filter((f) => f !== s.folder)
        .map((f) => path.relative(dir, f) || ".")
        .sort()
      const head =
        others.length && !s.selected
          ? `Design tracker (workspace hook): newest of ${s.all.length} designs here ("${where}"), read from its design_state.md.\n`
          : `Design tracker (workspace hook): the present state of the design in "${where}", read from its design_state.md. It replaces any older plan in this conversation.\n`
      const value =
        head +
        `Continue or status: do what NEXT says, then record it with design_flow.py gate. ` +
        `The user asks for a change or chooses an option: apply/record what the user said first (reopen or decide), then continue from the first affected gate. ` +
        `Unrelated message: do that; this block is then only information.\n` +
        (others.length ? `OTHER  Other design(s) here: ${others.join(", ")}. Follow the design the user's message names (--dir <folder>).\n` : "") +
        (notice ? notice + "\n" : "") +
        body
      if (last.get(sessionID) === value) return
      last.set(sessionID, value)
      await ctx.session.instructions.entry.put({ sessionID, key: KEY, value })
    }

    await ctx.session.hook("prompt", async (event) => {
      try {
        const sessionID = (event as { sessionID?: string }).sessionID
        if (!sessionID) return
        const s = of(sessionID)
        const worked = s.touched // the turn that just ended worked on the design: this message is one more turn on its gate
        s.calls = 0
        s.told = 0
        s.touched = false
        s.scanned = false
        s.scripts.clear()
        debug("prompt", sessionID, worked ? "counts as a design turn" : "not counted")
        await put(sessionID, s, await brief(s, worked, true))
      } catch (error) {
        debug("prompt hook failed", String(error))
      }
    })

    await ctx.tool.hook("execute.before", async (event) => {
      const e = event as { sessionID?: string; tool?: string; input?: Record<string, unknown> }
      let refuse = ""
      try {
        if (options.block === false || e.tool !== "write" || !e.sessionID) return
        const s = of(e.sessionID)
        const target = String(e.input?.path ?? e.input?.filePath ?? "")
        if (s.level !== 2 || !s.folder || !/\.py$/i.test(target)) return
        const full = path.resolve(dir, target)
        if (inDesignTree(s.folder, full) && !isFile(full))
          refuse =
            `design-flow: the open gate is at the STOP level, so ${path.basename(full)} was not created. No new script now. ` +
            `Do one of: design_flow.py gate <ID> --evidence "<a result that passes>", design_flow.py skip <ID> --reason "...", ` +
            `design_flow.py decide --gate <ID> --user "<what the user chose>" (after the user answered), ` +
            `or ask the user with 2-3 options. Editing an existing script is still allowed.`
      } catch (error) {
        debug("before hook failed", String(error))
      }
      if (refuse) throw new Error(refuse)
    })

    await ctx.tool.hook("execute.after", async (event) => {
      try {
        const e = event as { sessionID?: string; tool?: string; input?: Record<string, unknown>; status?: string }
        if (!e.sessionID) return
        const s = of(e.sessionID)
        if (ranTracker(e.tool, e.input)) {
          debug("after", e.tool ?? "?", "tracker was called: refresh")
          const explicit = trackerDirArg(dir, e.input)
          if (explicit && isFile(path.join(explicit, STATE))) s.selected = explicit
          s.calls = 0
          s.told = 0
          s.touched = true
          s.scanned = false
          s.scripts.clear()
          await put(e.sessionID, s, await brief(s, false))
          return
        }
        refreshFolders(s)
        if (!inFolder(dir, s.folder, e.input)) return
        s.touched = true
        s.calls += 1
        const target = String(e.input?.path ?? e.input?.filePath ?? "")
        const full = target ? path.resolve(dir, target) : ""
        if (e.tool === "write" && /\.py$/i.test(target) && s.folder && inDesignTree(s.folder, full) && e.status !== "error")
          s.scripts.add(path.basename(target))
        const due = s.calls >= DRIFT_CALLS * (s.told + 1) || (s.scripts.size >= DRIFT_SCRIPTS && s.told === 0)
        if (!due) return
        const body = await brief(s, false)
        if (!body) return
        s.told += 1
        debug("after", "drift notice", s.calls, [...s.scripts])
        const names = [...s.scripts].slice(0, 6).join(", ")
        await put(
          e.sessionID,
          s,
          body,
          `DRIFT  ${s.calls} tool calls` +
            (s.scripts.size ? ` and ${s.scripts.size} new script(s) (${names})` : "") +
            ` on this design in this turn without design_flow.py. Unless the user asked for these exact steps in this ` +
            `turn, stop where you are. A result that already passes closes the gate: record it with design_flow.py gate. ` +
            `Otherwise do the one step under NEXT; do not start another script.`,
        )
      } catch (error) {
        debug("after hook failed", String(error))
      }
    })

    debug("loaded", dir)
  },
})
