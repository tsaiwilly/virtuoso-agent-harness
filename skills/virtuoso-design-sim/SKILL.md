---
name: virtuoso-design-sim
description: "Use when creating Cadence Virtuoso schematic or Verilog-A DUT cells, generating symbols, building independent testbench schematics, setting up and running Maestro (ADE Assembler) or Spectre simulations (sim, simulations, dc, ac, tran, stb, noise, sp, pss, pnoise, rj, dj, psij, jitter, MC, monte carlo, mismatch, DC mismatch, dcmatch, corners, sweep, sensitivity, 模擬, 仿真, 測試平台), reading results back, or converting results for spec checking. Enforces classic Spectre (no Spectre X) for DC mismatch. TRIGGER whenever the user asks to design/simulate circuits, build a testbench, create Verilog-A/symbol/Maestro, or run any analog/mixed-signal simulation."
---

# Virtuoso design, symbol, testbench, Maestro and simulation

Build DUTs, symbols and independent benches; run Maestro (default) or standalone Spectre. Use `analog-design-methodology` for design, sizing, tuning, verification and revision choices.

## Mandatory rules

1. **Zero hardcoding**: locate CLI/Python as in `virtuoso-control` Step 1 (workspace `virtuoso-bridge-lite/.venv/`, else `~/.virtuoso-bridge/toolkit_dir.txt`). Resolve library dirs via `ddGetObj("<lib>")~>readPath`. Confirm `<lib>`/`<cell>` with the user.
2. **Physical DUT + LVS-clean parasitic caps**: verified PDK transistors, R and C at every leaf. The one exception: an `analogLib/cap` `CPAR_<net>` to `VSS` with **`lvsIgnore = t`** (`vb.set_lvs_ignore_cap`, sized via `analog_calc.py parcap`) on every dynamic node (clock, data, latch, oscillator phase, internal pole). Ideal sources, `gnd`, external loads, probes and Maestro only in `tb_<dut_cell>` ([physical audit](references/physical_schematic.md), [hierarchy & symbols](references/hierarchy_and_symbols.md)).
3. **DC mismatch = classic `spectre` ONLY**: never use Spectre X for `dcmatch` or DC `montecarlo` (multi-threaded `--mode aps` is encouraged for long transient PLL/CDR/ADC runs).
4. **Preserve existing work & shared CIWs**: `create()` for new cells, `modify()` for edits (never `"w"`). Before changing an existing cell (if unspecified), **ask whether to edit in place or copy once to a user-chosen name** — never spawn `_v2`/`_v3`. Check `client.maestro.list_session_states()` first; never blindly dismiss unknown dialogs (`virtuoso-bridge doctor`).
5. **Never invent names**: look up SKILL functions, bridge APIs, PDK pins, CDF parameters and Maestro keys (`skill-find` / `skill-info`, `scripts/inspect_cell_info.py`, `scripts/vb_helpers.py`).
6. **First-pass paper-grade symbols & proven benches**: `vb.generate_symbol` / `scripts/symbol_gen.py` places **Power + Current-Source Inputs on TOP**, **GND + Current-Source Sinks on BOTTOM**, **Data/Clk(`>`)/Ctrl on LEFT**, **Outputs on RIGHT** with standard shapes (`inv`, `nand`, `ota`, `slicer`, `ctle`, `cp`, `vco`, `summer`, `pfd`, `div`, `lpf`) on the first pass. Prove exported pin map, returns, stimulus and `op_table.py` before trusting numbers.
7. **Mandatory ≥17-corner multi-rail PVT**: never use a 3-corner shortcut (`tt_27/ss_85/ff_0`). Check `vb.read_maestro_corners_and_vars` and `AGENTS.md`: follow existing Maestro corners when present; else ask `(normal_V, low_V, high_V)` for **every distinct voltage source** on `tb_<dut_cell>`, save in `AGENTS.md`, and run **≥17 corners** (`(TT, normal_V, 85°C)` + `{SS,FF,SF,FS} × {low_V,high_V} × {-40°C,125°C}` via `scripts/netlist_tool.py pvt17`).
8. **Zero-interruption native PNG & waveform rendering first (`noVNC` for interactive demo/fallback)**: run simulations/netlists/DB reads in the background.
   - **Schematic/symbol visual gate**: export `2400 px` lossless PNGs via `scripts/export_view_image.py` / `vb.export_view_image` (`hiExportImage(?exportRegion 'entireDesign)`, `--theme cad|paper`, zero focus steal, zero `.cdslck`) and inspect via `read`.
   - **Waveform & eye gate**: render lossless PNGs directly from `.raw` PSF / `.csv` via `scripts/wave_plot.py` (`eye` 2D persistence NRZ/PAM4 + Golden-CDR, `tran`, `bode`, `hist`) and inspect via `read`.
   - **`noVNC` on-demand**: start `noVNC` (`setup_vnc.py --target <host:display> --ensure`, no saved passwords) **only** when the user requests live Virtuoso GUI guidance/demo (`mode="r"` via `vb.open_and_fit_schematic` or `vb.open_maestro_results_readonly`) or when `hiExportImage` is absent.

## Virtuoso version & paths

Verified on ICADVM18.1, Spectre 19.1; on other releases check each SKILL function with `skill-info` (`<skill>` = this folder; `<analog-skill>` = sibling `analog-design-methodology`; keep work files in project folder).
1. Record `vb.run_skill_safe(c, 'getVersion(t)')` in `design_state.md`; prefer `vb.*` wrappers and verify unfamiliar SKILL via `skill-info`.
2. With several Virtuoso profiles, confirm which profile to use, record it in `design_state.md`, and pass `--profile <name>` (`-p <name>`).

## Tools (`import vb_helpers as vb` for custom flows; MCP `skill_search`/`skill_read`/`run_tool` when offered)

| Tool | Use for |
|---|---|
| `scripts/vb_helpers.py` | `get_client`, `run_skill_safe`, `set_cdf_params`, `set_lvs_ignore_cap`, `read_cdf_values`, `read_all_term_xy`, `wire_and_glued_label`, `add_schematic_note`, `export_view_image` (`hiExportImage` zero-VNC PNG), `open_and_fit_schematic` (`mode="r"` default), `open_maestro_results_readonly`, `read_maestro_corners_and_vars`, `setup_maestro_corners`, `generate_symbol` (smart 1st-pass symbols), `create_veriloga_cell`, `setup_maestro`, `maestro_analysis_keys`, `op_expr_outputs`, `read_maestro_scalars`, `maestro_point_logs`, `export_maestro_csv`, `inspect_psf_raw`, `to_real_list`, `write_series_csv` |
| `scripts/export_view_image.py` | zero-interruption high-res lossless PNG export (`--view schematic|symbol|layout --theme cad|paper`) via `hiExportImage(?exportRegion 'entireDesign)` |
| `scripts/wave_plot.py` (no bridge) | direct `.raw` PSF / `.csv` → lossless PNG (`eye` 2D persistence NRZ/PAM4 eye + Golden-CDR, `tran`, `bode`, `hist`) |
| `scripts/symbol_gen.py` | first-pass publication-style symbol generator (`--style auto|inv|nand|ota|slicer|ctle|cp|vco|summer|pfd|div|lpf|box`; Top=VDD+`IBIAS*`, Bot=VSS+`ISINK*`, Left=In/Clk/Ctrl, Right=Out) |
| `scripts/inspect_cell_info.py` | read-only: libraries, cells, views, symbol pins, CDF (`--lib L --cell C --sizing`) |
| `scripts/create_veriloga_dut.py` | zero-popup Verilog-A DUT + symbol + CDF (`--lib L --cell C --va-file F`) |
| `scripts/create_and_run_maestro.py` | create `maestro`, configure `dc`/`ac`/`tran` + outputs, `--run` and read results |
| `scripts/maestro_corners.py` | write a `pvt17` corner JSON into Maestro (temperature, rails, models per corner; read back) or `--show` it |
| `scripts/run_variants.py` | repeat Maestro test across variable sets (`--dry-run` shows plan) |
| `scripts/run_spectre.py` | run netlists with classic Spectre; flags parameter collisions as `INVALID` |
| `scripts/psf_inspect.py` | inspect `.raw/`; `--csv-out` / `--json-out` (UTF-8) |
| `scripts/netlist_tool.py` (no bridge) | `info`, `edit`, `pvt17` (≥17-corner multi-rail matrix), `corners`, `snippet` |
| `scripts/op_table.py` (no bridge) | S4 gate on `.raw/` or JSON: currents, headroom & regions vs hand design |
| `scripts/results_to_csv.py` (no bridge) | scalars, Detail CSV, `dcmatch`, `mc`, `noise`, `pnoise` → `metric,condition,value` |
| `scripts/wave_to_csv.py` (no bridge) | exported waveform text → CSV |
| `scripts/audit_dut.py` | recursive read-only physical master inventory check on DUT hierarchy |
| `scripts/schematic_layout_check.py` (no bridge) | `audit` (`--check-annotations` for `cdsParam` halos, symmetry, 4-way dots) & `route` |
| `scripts/canvas_import_audit.py` (no bridge) | `critique` & `manifest` on a circuit-blueprint JSON schematic export |

## Read exactly the file you need

| You are about to... | Read first |
|---|---|
| Create a Verilog-A or schematic DUT, set sizes, make sizes tunable, generate the symbol | [DUT and symbol](references/dut_and_symbol.md), [Blueprint drafting & critique](references/analog_canvas_mastery.md) |
| Build a testbench; choose sources, loads and probes for a measurement | [testbench recipes](references/testbench_recipes.md) |
| Set up, run and read Maestro; run several variable sets; corners/MC in Maestro | [Maestro](references/maestro.md) |
| Run stb, noise, sp, pss/pnoise, dcmatch, Monte Carlo or a corner loop from a netlist | [standalone Spectre](references/spectre_standalone.md) |
| Check the operating point; convert results and waveforms for the calculators and `spec_check.py` | [results hand-off](references/results_handoff.md) |
| Handle an error, a `nil` result or a suspicious number | [troubleshooting](references/troubleshooting.md) |

## Steps and gates

A gate passed is recorded at once: `python <analog-skill>/scripts/design_flow.py gate <ID> --evidence "..."` (S4–S7).

**1. Verify bridge & library.** Run `virtuoso-bridge status` (`start` if down; see `virtuoso-control`), then `python <skill>/scripts/inspect_cell_info.py --lib <lib> --cell <dev> --sizing` for every PDK/analogLib master. Gate: real pin & CDF names recorded.

**2. Create DUT & symbol** ([DUT and symbol](references/dut_and_symbol.md)). Use design variables for tunable sizes. Gate: `check_and_save` zero errors, warnings reviewed, `audit_dut.py` & `schematic_layout_check.py` clean, `export_view_image.py` PNG reviewed.

**3. Build independent `tb_<dut_cell>`** ([testbench recipes](references/testbench_recipes.md)). Gate: `check_error_count == 0`, nets/sources named, `note` header clear.

**4. Prove bench, then check bias.** Confirm sources, returns, stimulus, convergence, and numeric outputs (else `INVALID`), then check DC operating points via `scripts/op_table.py` ([results hand-off](references/results_handoff.md)). Gate: exit code 0 (a flagged device on a proven bench is a design finding → return to `analog-design-methodology`, never tune blindly; dynamic blocks check static bias devices only).

**5. Choose simulation path and run.**

| Analysis | Path |
|---|---|
| `dc`, `ac`, `tran` | **Maestro** ([Maestro](references/maestro.md)) — option keys verified |
| Sensitivity / code sweeps | **Maestro** + `scripts/run_variants.py` |
| `stb` | **Maestro** (keys verified, see [Maestro](references/maestro.md)) or standalone |
| `noise`, `sp`, `pss`/`pnoise` | Maestro (`vb.maestro_analysis_keys`) or **standalone Spectre** ([standalone Spectre](references/spectre_standalone.md)) |
| `dcmatch`, Monte Carlo | **standalone Spectre**, classic mode, mismatch model section |
| PVT corner loop | Maestro (`scripts/maestro_corners.py`, Detail CSV) or `scripts/netlist_tool.py pvt17` + `corners` + standalone runs |

Gate: Maestro `status == done` with zero failed points (`vb.maestro_point_logs`), or `res.ok` (standalone), fresh history/raw, no `nil` outputs. `UNCHECKED` = trends only until `spectre.out` is verified. If `UNKNOWN`, start nothing on that bench and follow its printed recovery steps.

**6. Hand over results** ([results hand-off](references/results_handoff.md)): `scripts/results_to_csv.py` → `metric,condition,value`; `scripts/wave_to_csv.py` / `wave_plot.py` for waveforms & eyes; `python <analog-skill>/scripts/spec_check.py check --spec spec.json results.csv` for verdict.

**7. Report**: cell/test/analyses/conditions, history/raw path, gate verdict, files/PNGs written, `spec_check.py` table, unverified items.

## Status words

`PASS` / `FAIL` come only from `spec_check.py` on a valid run. `INVALID` = the run or the bench is not trustworthy (floating node, wrong stimulus, failed gate, `nil` output, nonconvergence, stale file): fix the bench. `NOT RUN` = not simulated. A simulator exit code of 0 only proves the simulator ran.

## When something fails

Look the symptom up in [troubleshooting](references/troubleshooting.md), apply the listed action once, and do not retry an unchanged call. After two failed attempts on the same step, stop and give the user the exact error text.
