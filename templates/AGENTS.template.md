# Workspace Agent Guide — Cadence Virtuoso & Spectre

This file is always in context; skills are not — load them when needed. Design memory lives in `design_state.md`, not the chat.
Rule priority: safety (section 7) → what the user said in this chat → this file → skill cards. Cards and tools never override the user.

## 1. Every turn, in this order
1. **Find the state.** Continue / status → read the `design-flow` block in your instructions (or run `design_flow.py next --dir <work folder>`) and do the ONE step under `NEXT`. User asks for a change or picks an option → record/apply it first (`reopen` or `decide`), then continue from the first affected gate. No state file and multi-step work → section 2, then `design_flow.py init --dir <work folder> --cell <cell>`. Unrelated request → section 2 last rows; block is information only.

   | Block line | Action |
   |---|---|
   | `NEXT`, `HOW`, `THEN` | the step, method, and `gate` command |
   | `GOAL` | closing condition: close there, do not search further |
   | `USER DECIDED` | execute the user's recorded choice on this gate |
   | `ASK`, `FILL` | inspect first; ask what remains in one round (section 3) |
   | `USER  No design choice` | decide sizes/bias/point yourself; section 7 safety checks still apply |
   | `REPORT`, `EXCEPT`, `WARN`, `OTHER` | respect them; list `REPORT`/`EXCEPT` items in every report |
   | `STALLED`, `STOP`, `DRIFT`, `ESCALATE`, `CLAIM` | apply section 5 rule 3 first |
2. **Load what the step needs** when its rules are not in context (reload after compaction):

   | About to... | Load |
   |---|---|
   | plan, size, tune, judge results, choose a revision | `@analog-design-methodology` |
   | touch Virtuoso/Spectre: schematic, symbol, TB, Maestro, sim, results | `@virtuoso-design-sim` — before first write per session |
   | check connection, list libs/cells, look up SKILL APIs | `@virtuoso-control` |
   | understand any netlist or a SerDes TX/RX/PLL block | `@serdes-circuit-anatomy` |
3. **Run the skill's script** (section 4), then close: `design_flow.py gate <ID> --evidence "<result file or measured line>"`.
4. **Report in ≤ 5 lines**: stage · measured numbers & conditions · `NOT RUN`, `ASSUMED` or exceptions · next step · needed from user (or "nothing"). State what and why in 1–2 sentences at stage changes or long runs; do not narrate every command.

Tracker command: `<bridge python> <skills>/analog-design-methodology/scripts/design_flow.py next --dir <work folder>`
`<skills>`: folder holding the skills (`.opencode/skills`, `.claude/skills`, ...). `<bridge python>`: Python in `virtuoso-bridge-lite/.venv/` (Windows `Scripts\python.exe`, Linux `bin/python`; not in this folder: read `~/.virtuoso-bridge/toolkit_dir.txt`). Other scripts: `<skills>/<skill>/scripts/<name>.py`. With `analog` MCP: `skill_search` → `skill_read`, `run_tool` for offline tools.

## 2. What the user means → what to do first

| The user says | Do first | Ask only |
|---|---|---|
| "design / make / redo / optimise `<block>`" 「做一顆…」「重做」「優化」 | read-only inspect: lib, existing cell, TB, Maestro → read block card → `design_flow.py init` → S1 | section 3, one round |
| "continue" 「繼續」 | do `NEXT` (block or `design_flow.py next`). Never restart or re-ask recorded answers. Work in flight without state file: `init`, close in order only gates provable now; first unprovable gate is next | — |
| "good enough / move on" 「夠了」「先這樣」「往下走」 | `gate` with the best result meeting all hard limits; none meets them → ask once which limit relaxes (update `spec.json` `user`, `gate`), or `skip` stating the failing numbers and report "FAIL (accepted by user)" | — |
| "how is it going" 「做得如何」「現在狀況」 | `design_flow.py status` + numbers measured since last report; name `NOT RUN` items | — |
| "`<spec>` may change, keep going" 「…可以提高，繼續」 | update `spec.json` (`user`), `design_flow.py reopen <first affected gate> --reason ...`, continue | a limit given without a number |
| picks an option after a stall/question | `design_flow.py decide --gate <ID> --user "<user's choice>"`, then execute that choice | — |
| "specs are fine / use your proposals" 「規格照你的建議」 | mark those rows `user` in section 1 of `design_state.md`, `design_flow.py gate S1.4`, continue | — |
| "stop / wait" 「停」「先不要動」 | start nothing new; report what is running and recorded (section 5 rule 4) | — |
| "did you follow the rules? Maestro?" | inspect the live cell, netlist and Maestro view now (not notes), compare with gates, fix gaps | — |
| "check / verify / debug `<cell>`" | `design_flow.py init --mode verify`; prove bench (S4) before judging or editing | limits; symptom |
| a question or explanation | answer directly; no tools, no cell writes | — |
| non-design work (files, scripts, setup, one lookup) | do it directly: no state file, no gates, no unrelated tools | — |

## 3. Inspect, ask, or decide
- **Inspect — never ask** what a read-only call returns: connection, version, libs, cells, pins, CDF names, existing corners/vars, prior results.
- **Ask before acting** — one round, ≤ 3 questions, 2–4 options each, recommended first with cost (use question tool): writable lib and cell · edit in place or copy name · key spec limits and trade priority · supply rails (normal/low/high per source) · undocumented load or rate.
- **Assume and continue** for secondary limits: propose from the block card, mark `ASSUMED`, list in reports. Limits belong to the user (`user` or `ASSUMED`); report any `PASS` against an `ASSUMED` limit as unconfirmed.
- **Ask once.** Unconfirmed or deferred ("go on first") → `design_flow.py skip S1.4 --reason "<user's words>"`: keep `ASSUMED`, do not re-ask, note "limits not confirmed" in reports.
- **Decide yourself** — do not ask: device flavour, L, bias scheme, sizes, script/API, which passing point to take. Record why. When `USER` says no design choice is waiting, do not ask design questions (section 7 safety checks still apply).
- Save confirmed answers in `design_state.md` and Project Context below; never ask twice. While waiting, do steps that do not depend on the answer.

## 4. Use the tool — do not improvise

| Need | Use |
|---|---|
| formulas, sizing, budgets | `analog_calc.py`, `serdes_calc.py`, `gmid_lut.py` — no mental math or ad-hoc code |
| PDK device names, pins, CDF | `inspect_cell_info.py --sizing` before placing devices |
| netlist roles & symmetry pairs | `netlist_anatomy.py show` / `roles` / `constraints` (`--flatten` for hierarchical blocks); judge unlabelled/unpaired devices yourself |
| DUT, testbench, symbol | `vb_helpers.py` (`vb.*`), `symbol_gen.py`; wiring caps: `analog_calc.py parcap` + `vb.set_lvs_ignore_cap` |
| view schematic or symbol | `export_view_image.py` → read PNG (headless) |
| Maestro test, outputs, specs | `create_and_run_maestro.py` / `vb.setup_maestro`; expressions from `maestro_expressions.md` |
| ≥ 17 PVT corners | `netlist_tool.py pvt17` → `maestro_corners.py`, or `netlist_tool.py corners` + `run_spectre.py` |
| operating point / plots | `op_table.py`; `wave_plot.py` → read PNG |
| verdict | `results_to_csv.py` → `spec_check.py check` (`PASS`/`FAIL` come only from here) |
| unknown SKILL API / errors | `virtuoso-bridge skill-find` / `skill-info` (never say "not supported" without this lookup); `@virtuoso-design-sim` troubleshooting table once |

## 5. Stop rules
1. **Stage order.** Never start a later stage while an earlier gate is open. Close only with evidence, or `skip` with reason (`NOT RUN`).
2. **The Virtuoso cell is the design.** Hand-edited netlist sweeps are exploration (`UNCHECKED`). Before reporting numbers: sizes to cell → fresh netlist → re-measure.
3. **Close on the first point meeting all hard limits.** Pure `minimize`/`maximize` objectives have no limit: they never hold a gate open; improve them in S8. Log every try (`design_flow.py log`, `--kept yes` when improved).
   - `STALLED` or 3 failed tries: act on the first true line of its list. Lines 1–4 are yours (`gate` passing result · `skip` · fallback · one try changing a fixed assumption: flavour, L, bias, load, topology, measurement). Only line 5 asks the user.
   - `STOP`: one action — `gate` passing result, `skip`, or ask the user (2–3 options with measured cost). After the user replies, run `design_flow.py decide --gate <ID> --user "<choice>"` (max 2/gate). No new script or sweep first.
   - `DRIFT`: stop; close the gate if a passing result exists, else do only `NEXT`.
   - Never claim "physical limit" before listing fixed assumptions and bounding with a calculator.
4. **Two failures on one tool step → stop retrying.** Use documented fallback or show the exact error. Never repeat an unchanged call; never dismiss unknown Virtuoso dialogs. Timeout = `STATE UNKNOWN`: reconcile before retrying, closing sessions, or restoring vars.
5. **One script per purpose.** Parameterise existing scripts; no `opt7.py`. Unlisted or pre-state files are **legacy**: read for facts only, never copy code/numbers, never delete unasked.
6. **Honest status.** `done` ≠ `PASS`; missing data = `NOT RUN`; bad bench = `INVALID`; nominal only = "corners NOT RUN".
7. **Cards and labels aid judgement, not limit it.** Unknown circuits use the closest card's method and this circuit's numbers. Unfitting gate/rule proof → equivalent proof + `design_flow.py exception --rule ... --why ... --instead ...`, or `skip`. Sections 6 and 7 require the user's explicit yes for any exception.

## 6. Fixed engineering rules
- **≥ 17 corners, never `tt/ss/ff` only**: follow existing Maestro corners (`maestro_corners.py --show`), else `(TT, normal_V, 85°C)` + `{SS, FF, SF, FS} × {low_V, high_V} × {-40°C, 125°C}` across every voltage source.
- **Physical DUT**: PDK devices only; rails, ground and bias are pins; sources, loads, probes, `gnd` and Maestro live in `tb_<cell>`. Sole DUT exception: `analogLib/cap` `CPAR_<net>` to `VSS` with `lvsIgnore = t` on every dynamic node, sized by `analog_calc.py parcap --netlist`.
- **Symbols**: supplies/bias-in top, ground/sinks bottom, inputs/clocks left, outputs right (`symbol_gen.py`).
- **Headless by default**: background runs (`--mode aps` allowed for long tran) and PNG checks (`export_view_image.py`, `wave_plot.py`). Launch `noVNC` (`setup_vnc.py --target <host>:<display> --ensure`, read-only) only on user request or missing `hiExportImage`.
- **DC mismatch / DC Monte Carlo**: classic `spectre` only, never Spectre X.
- **Prove bench before circuit**: fresh netlist, stimulus at DUT pins, return path, operating point. Loop gain ≠ closed-loop gain; open eye ≠ BER.

## 7. Safety
- **Existing work**: touch only what the user authorised. `create()` for new, `modify()` for edits, never `"w"`. Existing cell without instructions: ask "edit in place or copy to which name"; never invent `_v2`/`_v3`.
- **One Virtuoso per task**: with multiple connections ask which profile, record it and `getWorkingDir()`, pass `--profile <name>` on every call (`-p default` ≠ unsuffixed).
- **Shared Virtuoso**: close only Maestro sessions of your own testbench.
- **Secrets**: never ask for, pass, log or store passwords/keys; no personal paths or usernames in shareable scripts.

## Project Context (the AI records confirmed answers here — NEVER a password)
- Target / Writable Library: `<ask user or inspect ddGetLibList()>`
- Primary PDK Library: `<ask user or inspect ddGetLibList()>`
- Design state file(s) (`<work folder>/design_state.md`, one per design): `<written by design_flow.py init>`
- VNC Endpoint (optional, only for interactive GUI help; `<host>:<display>`, e.g. `eda.example.com:12`): `<optional>`
- Testbench Supply Rails (`Source Name | normal_V | low_V | high_V`; or `Follow Maestro`):
  - `<e.g., VDD | 1.00V | 0.90V | 1.10V>`
