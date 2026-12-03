---
name: virtuoso-control
description: "Operate Cadence Virtuoso and Spectre from an AI coding agent (OpenCode, Claude Code, Codex) via virtuoso-bridge-lite (Remote). Automatically checks setup/connection, guides installation if missing, and executes SKILL, schematic/symbol/layout, library, Maestro, and Spectre tasks safely."
---

# Virtuoso Control Skill

Use this skill whenever the user wants to **operate Cadence Virtuoso or Spectre** (e.g., list libraries/cells, inspect or edit schematics, create symbols from Verilog-A/schematics, check & save, run Spectre simulations, query Cadence SKILL docs), or asks how to get started controlling Virtuoso from the agent.

## Step 1: Identify the Target, Then Verify Bridge Readiness

Offline design planning, spec interpretation, and netlist reading do not need a live Bridge connection.

Locate the local CLI:
1. Check the current workspace first: `virtuoso-bridge-lite/.venv/` holds the CLI and Python (Windows `Scripts\virtuoso-bridge.exe`, `Scripts\python.exe`; Linux `bin/virtuoso-bridge`, `bin/python`).
2. If not found in the current workspace (e.g., when the agent is opened in another project folder), read `toolkit_dir.txt` in `.virtuoso-bridge` under the home folder (Windows `%USERPROFILE%\`, Linux `~/`; recorded by the setup tool) and use the same files under `<toolkit_dir>/virtuoso-bridge-lite/.venv/` (references: `<toolkit_dir>/virtuoso-bridge-lite/skills/virtuoso/references/`).

Before a live call, inspect local configuration without connecting: run `virtuoso-bridge profile list --json` (pin the intended `.env` with `--env FILE` when needed), then `virtuoso-bridge profile show`. A configured profile is not proof of a running or correct CIW.

- If several connections are configured or the target is unclear, ask which named profile the user wants. Record the selected profile and verified `getWorkingDir()` in the task record. Pass `-p <name>` on **every** CLI call and `--profile <name>` on every helper that supports it; with Python, use the client constructor's explicit profile parameter. If a live write cannot be pinned, stop. Never assume `-p default` selects the unsuffixed profile.
- If only an unambiguous unsuffixed profile exists, use `status` without `-p` after `profile show` confirms `(default)`. Do not override a venv binding or switch the global default to make a task work.
- Older clients may lack `profile list` or `profile show`. Inspect the selected local configuration without disclosing credentials and use an explicitly confirmed named profile, or a confirmed single-profile setup. If the target still cannot be proven, ask before connecting.

Run `status` for the selected target, for example:

```text
virtuoso-bridge status -p <confirmed-profile>
```

Handle the result as follows:
1. **Not installed yet** (`.venv` or `virtuoso-bridge.exe` missing, or `~/.virtuoso-bridge/.env` missing):
   - Use the `virtuoso-bridge-setup` skill, or tell the user they can double-click the console EXE on Windows (GUI; the release attaches it as `console.exe`, a local build may be named `VirtuosoBridge控制台.exe`) or run `python3 <kit>/installer check` and the commands that follow in that skill (CLI; `python3 <kit>/installer gui` for a window; `<kit>` = the folder holding `installer/`, the unzipped release or a clone of the repo).
   - Never hardcode or guess server IP, username, or password.
2. **Installed, tunnel not running** (`no tunnel running` / `WinError 10054`):
   - A status-only request does not authorize starting or deploying. If the user wants the tunnel started, use `start` with the same confirmed profile.
   - If the CIW daemon is not yet loaded, give the user the exact `load("...")` line printed by `start` and ask them to paste it into **their own** Virtuoso CIW (never another colleague's CIW), then re-run `status` and `eval '1+2'` on that profile.
3. **`[daemon] OK`**:
   - Confirm `eval 'getWorkingDir()'` before relying on the target. A live connection does not grant permission to edit libraries or prove simulator results.
   - For CLI versions that return JSON from `eval`, check the response `status`, `errors` and `output` as well as the process exit code. A successful connection or command is not an engineering acceptance result.
   - **Zero-Interruption Native PNG & Direct Waveform Rendering First (`noVNC` for Interactive Assistance / Fallback)**:
     - At meaningful stage transitions, give a brief 1–2 sentence update explaining **what** you are doing and **why** (not too frequent on trivial calls, never verbose).
     - Run simulations, netlist exports, CDF edits, and SKILL DB queries headlessly in the background so the user's Virtuoso workspace is never hijacked.
     - **Primary schematic/symbol/layout visual check**: export crisp `2400 px` lossless PNGs via `export_view_image.py` / `vb.export_view_image` (`hiExportImage(?exportRegion 'entireDesign)` in read-only mode, `--theme cad|paper`, immediately closing any temporary window so focus and `.cdslck` are untouched) and inspect the PNG directly via `read`.
     - **Primary waveform & eye-diagram visual check**: render lossless PNGs directly from Spectre `.raw` PSF or `.csv` via `wave_plot.py` (`eye` 2D persistence NRZ/PAM4 eye + Golden-CDR, `tran`, `bode`, `hist`) and inspect via `read`.
     - **On-demand `noVNC` interactive assistance / fallback**: use `noVNC` (`python <vnc-skill>/setup_vnc.py --target <host>:<display> --ensure`, saving `<host>:<display>` in `AGENTS.md` **without** passwords) **only** when the user asks you to visually demonstrate, locate, or assist with Virtuoso GUI features/dialogs live on screen (always `mode="r"` via `vb.open_and_fit_schematic`, or `vb.open_maestro_results_readonly` at final Maestro delivery), or when an older Virtuoso lacks `hiExportImage`.

## Step 2: Choose the Right Interface

Always read the corresponding detailed reference inside `virtuoso-bridge-lite/skills/virtuoso/references/` before complex operations:

| Task | Command / Python API | Reference Doc |
|---|---|---|
| Quick SKILL expression | `virtuoso-bridge eval 'EXPR'` | `virtuoso-bridge-lite/skills/virtuoso/references/client-basics.md` |
| Run `.il` SKILL script | `virtuoso-bridge load file.il` | `client-basics.md` |
| Inspect libraries / cells / views | `VirtuosoClient` -> `client.library` or `ddGetLibList()` | `library-python-api.md` |
| Schematic read / create / modify | `client.schematic` (preserve existing edits; refresh PDK/CDF callbacks) | `schematic-python-api.md`, `schematic-skill-api.md` |
| Symbol create / edit | `client.symbol` | `symbol-python-api.md` |
| Layout / GDS | `client.layout` | `layout-python-api.md`, `layout-skill-api.md` |
| ADE Maestro / GUI sim | `client.maestro` or `virtuoso-design-sim` skill | `maestro-python-api.md`, `simulation-flow.md` |
| Verilog-A / Schematic DUT -> Symbol -> Testbench -> Maestro / Spectre (sim, dc, ac, tran, noise, rj/dj/psij, MC, DC mismatch, 仿真) | Load the `virtuoso-design-sim` skill | `virtuoso-design-sim` skill |
| Standalone Spectre simulation | `virtuoso-bridge-lite/skills/spectre/SKILL.md` | `virtuoso-bridge-lite/skills/spectre/SKILL.md` |
| Look up Cadence SKILL docs | `virtuoso-bridge skill-find <name>` / `skill-info <name>` / `doc-search <query>` | `local-docs.md`, `skill-finder-python-api.md` |
| Connection / dialog issues | `virtuoso-bridge doctor` (read-only) | `connection.md`, `shared-ciw-dialogs.md`, `troubleshooting.md` |

## Step 2.5: Before Writing Any SKILL (Anti-Hallucination & Debug Rule)

**Never guess SKILL function names, keyword arguments, or PDK CDF parameter names from memory.**

1. **Prefer existing Python APIs / Golden Scripts first**:
   - Use `client.schematic`, `client.symbol`, `client.library`, `client.maestro`, `SpectreSimulator`, or the ready-to-run helper scripts in `virtuoso-design-sim/scripts/` instead of hand-writing multi-line raw SKILL.
2. **Mandatory live verification BEFORE running raw SKILL**:
   - Check exact syntax: `virtuoso-bridge skill-find <func_or_prefix>`
   - Read full arguments, return value, and examples from `$CDSHOME/doc`: `virtuoso-bridge skill-info <func_name>`
   - Search the Cadence documentation installed on the server when needed: `virtuoso-bridge doc-search "<query>"` *(first run builds a local SQLite index in ~60s; subsequent searches are instant)*.
   - Check actual library/cell pins and CDF before referencing any device: `virtuoso-design-sim/scripts/inspect_cell_info.py --lib <LIB> --cell <CELL>`.
3. **SKILL & Remote Shell Anti-Footgun Cheat Sheet**:
   - **Comments**: Use `;` (semicolon), NEVER `//` or `#`.
   - **Strings vs Symbols**: Strings MUST use `"double quotes"`. Single quote `'foo` is a Lisp symbol, NOT a string.
   - **Property access**: Use `~>` on database/CDF objects (`cv~>instances`, `p~>value`) and `->` on disembodied property lists (`dpl->pinList`).
   - **Conditionals**: Use `when(cond expr1 ...)` for single-branch `if`, or `if(cond then ... else ...)` (`if(cond expr)` without an else-branch fails).
   - **Local scope**: Wrap multi-statement blocks in `let((v1 v2) ...)` so variables do not leak globally.
   - **Python -> SKILL escaping & Windows UTF-8**: Prefer saving a `.py`/`.il` script or piping via stdin with `PYTHONUTF8=1` (`PowerShell` native argument passing strips inner `\"` quotes, and `Virtuoso®` window titles contain `\xae`, which crashes stdout on a non-UTF-8 Windows console code page (e.g. a legacy ANSI/DBCS page) without `PYTHONUTF8=1`; PowerShell `>` also writes UTF-16LE BOM).
   - **SKILL point-list precedence**: Write bounding boxes as `list(list(x1 y1) list(x2 y2))`, never `x1-0.4:y1-0.4` (`:` binds tighter than `-` in SKILL). After `hiResizeWindow(w ...)`, call `hiFlush()` and pause briefly before `schZoomFit(1.0 0.95 w)` so X11 applies the new geometry first.
   - **Debugging errors**: Wrap uncertain SKILL calls in `errset(expr t)` to capture the exact `*Error*` detail instead of blindly retrying.
   - **Remote SSH on `/bin/csh` hosts**: Never pass bash syntax (`2>/dev/null`, `$(...)`) directly to SSH; pipe via `tr -d '\r' | bash -s` or `sh -c '...'`.
4. **3-Step Debug Protocol (Stop Retry Loops)**:
   - *Connection refused*: check `status` on the pinned target; run `start` on that target only when the user authorized starting it.
   - *Timeout / hang*: run `virtuoso-bridge inspect-dialogs` / `virtuoso-bridge doctor` (never auto-dismiss an unknown popup).
   - *SKILL `*Error*`*: run `virtuoso-bridge skill-info <failing_func>` and inspect the actual `ddGetObj`/`cdfGetBaseCellCDF` object before editing code.

## Step 3: Safety Rules

1. **Preserve user designs**: Never delete or overwrite existing cellviews without explicit user approval (`create()` for new/authorized, `modify()` for edits).
2. **Check & Save + Callbacks**: Refresh PDK/CDF callbacks and Check & Save before netlisting or simulating.
3. **Shared CIW & Popup Protection**: Never touch another colleague's CIW/X11 display; read `virtuoso-bridge-lite/skills/virtuoso/references/shared-ciw-dialogs.md` before popup-prone calls.

## Example Prompts

- "Check the virtuoso-bridge connection; if it is not connected, start it."
- "List my current Virtuoso working directory and the cells in `<your_lib>`."
- "Look up how to use the Cadence SKILL function `schCreateInst`."
- "With `virtuoso-design-sim`, build the circuit / Verilog-A, symbol, independent testbench and Maestro run in `<your_lib>`."
