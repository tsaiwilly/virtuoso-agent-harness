# Troubleshooting: symptom → cause → action

Rule: read the error, find it in this table, do the listed action once. Do not retry the same call unchanged. After two failed attempts on the same step, stop and report the exact error text to the user.

## Connection and SKILL

| Symptom | Cause | Action |
|---|---|---|
| `Cannot import virtuoso_bridge` | wrong Python | run with the toolkit's venv Python (Windows `.venv\Scripts\python.exe`, Linux `.venv/bin/python`; locate it as in SKILL.md, rule 1) |
| connection refused / `no tunnel running` / `WinError 10054` | bridge tunnel down | `virtuoso-bridge status` → `virtuoso-bridge start`; follow `virtuoso-control` |
| call hangs or times out | a modal dialog is open in Virtuoso | `virtuoso-bridge inspect-dialogs` / `virtuoso-bridge doctor`; never dismiss an unknown dialog blindly |
| `undefined function <name>` | invented or version-specific SKILL function | `virtuoso-bridge skill-find <prefix>` and `skill-info <name>`; `vb.run_skill_safe` adds hints automatically |
| `too few/many arguments` | wrong signature | `skill-info <function>`; `vb.run_skill_safe` prints the argument list |
| SKILL syntax error | `//` comment, single-quoted string, `if` without else | `;` comments, `"double quotes"`, `when(...)` for a single branch; put long SKILL in a `.il` file |

## Schematic, symbol, parameters

| Symptom | Cause | Action |
|---|---|---|
| `instance not found` from `wire(...)` | a pin name was passed to `wire()` | `wire()` connects two instances only; connect pins with `label` + `pin`, or `pin_at_term` |
| all instances vanished / parameters are `0` | existing schematic opened in `"w"` mode | never use `"w"` on an existing cell; restore from the user's copy; use `modify()` |
| `cdfGetInstByName` / `cdfSetParam` undefined | these functions do not exist | `vb.set_cdf_params(...)` |
| `set_instance_params` fails without a window | it needs a GUI edit window | `vb.set_cdf_params(...)` (headless) |
| `has no CDF parameter(s) [...]` | wrong parameter name | the error lists the valid names; or `inspect_cell_info.py --lib <lib> --cell <device>` |
| `Floating net` warnings after labeling | label stubs from `schematic_label_instance_term` | `vb.label_wires_clean(...)` |
| label landed on the wrong wire | crossing wires near `add_net_label_to_transistor` stubs | remove redundant wires; `label(..., bind_label_to_wire=True)` |
| `undefined function dbFindOpenCellViewByName` when generating a symbol | `client.symbol.generate_from_schematic` on ICADVM18.1 | `vb.generate_symbol(client, lib, cell)` |
| modal `_schDBox` popup when creating a Verilog-A cell | `_teExtractLCVInfo` ran before the symbol existed | `vb.create_veriloga_cell(...)` (symbol first) |
| `check_error_count > 0` | unconnected pin, shorted nets, missing symbol | read `rep.diagnostics`; fix; check and save again before netlisting |
| a size shows `0` or a callback error after setting a variable name | PDK callback cannot evaluate a variable | keep numbers in the schematic; change sizes with `vb.set_cdf_params` between runs |
| `a CDF callback changed the value(s) you set` (`ValueError` from `vb.set_cdf_params`) | the kit derives that parameter from others (total width = finger width × fingers) or snaps it to a grid | `inspect_cell_info.py --cell <device> --sizing`; set finger width and finger count; read back with `vb.read_cdf_values` |
| device current is a fraction of the hand value, widths in the netlist are too small | total width was set together with the finger count and the callback recomputed it | same action; check `w=` and `nf=` of each device in the exported netlist |
| `inspect_cell_info.py --cell <PDK device>` prints hundreds of parameters | PDK devices carry layout and stress parameters | add `--sizing`, `--params <names>` or `--grep <text>` |

## Netlist and simulation

| Symptom | Cause | Action |
|---|---|---|
| `export_netlist` failed but an `input.scs` exists | stale file from an earlier run | do not read it; fix the export error first |
| devices netlisted as bare `pmos`/`nmos` | `analogLib` generic devices were placed | use the PDK devices |
| pulse source behaves like a sine / `v1`,`v2` ignored | `analogLib/vsource` left at `srcType="sine"` | pass `"srcType": "pulse"`, or use `vpulse` |
| netlister stops on an undefined variable | a design variable has no value | add it to `variables=` in `vb.setup_maestro` (Maestro) or `--param` (netlist) |
| `netlist_tool.py info` prints `parameters WITHOUT a value` | a schematic export declares design variables by name only | `netlist_tool.py edit ... --params-file base_vars.json` (plus `--param` for overrides) |
| Spectre: `Unexpected operator "/". Expected quoted string` on an include line | the shell removed the quotes of the statement (PowerShell) | `--add-include "<file> section=<name>"`: the tool writes the quotes |
| `setup_maestro failed: ... has no option key` | a key that Maestro does not have for that analysis | use a key from the printed list (`vb.maestro_analysis_keys`) |
| an output keeps its old value after its expression was changed | raw `maeAddOutput` keeps the old expression of an existing name | `vb.setup_maestro(... expr_outputs=...)` replaces it; or `maeDeleteOutput` first |
| phase margin negative (true value − 180°) | `phaseMargin(...)` applied to Spectre's stb loop gain | `getData("phaseMargin" ?result "stb_margin")` |
| 0 errors but a result that ignores a design variable (a resistor behaves as 0 Ω, a reference sits at VBE) | a model file defines a parameter with the same name (case-insensitive) and replaced the value | `run_spectre.py` prints `INVALID ... did not use these parameter values`; rename the variable in the schematic and in `base_vars.json`, export again |
| Monte Carlo sigma far larger than `dcmatch`, min/max far apart | some samples are in another operating state (start-up failure, latch) | `results_to_csv.py mc` lists them; open one iteration, fix the design (start-up circuit), rerun |
| NaN or shifted columns when reading a `dc` sweep | the swept variable and a saved net have the same name | use `psf_inspect.py` (reads by position), or do not save that net in the sweep run |
| `Ambiguous output redirect.` from `run_shell_command` | the host shell is csh | drop `2>&1` |
| `dcmatch` or Monte Carlo reports a variation of exactly 0 | model section without mismatch statistics, or `method=standard` on a kit that uses statistics blocks | `INVALID`: include the mismatch section, `method=statistics variations=mismatch` ([references/spectre_standalone.md](spectre_standalone.md), Mismatch) |
| every corner run fails with `section not found` | the included file is a wrapper with only the typical section | `drop_include` / `add_include` in the corner matrix |
| PowerShell stops at a bridge command that printed to stderr | `$ErrorActionPreference='Stop'` together with `2>&1` on a native program | do not redirect stderr; check `$LASTEXITCODE` |
| corner did not change the results | section not replaced | `netlist_tool.py` prints a WARNING when no `section=` matched; read the include lines with `netlist_tool.py info` |
| Spectre "success" but results look wrong | success was inferred from non-empty data | check `res.ok` (standalone) or the run `status` (Maestro) and the operating-point gate |
| Maestro `status` is `done` but outputs are `nil` or odd | a point failed (Spectre error) and the run still ended | read that point's `spectre.out`; `run_variants.py` marks such runs `INVALID` |
| `run_variants.py` reports `UNCHECKED` | the point logs were not read: log folder not readable, or `--no-point-check` | read them with `vb.maestro_point_logs` (session still open) or open `spectre.out` of each point; no error there = the numbers stand. Until then use them for trends only |
| results belong to another Virtuoso than expected | several Virtuoso connected and the default connection was switched during the task | compare `profile` and `virtuoso_workdir` in `run_status.json` with `design_state.md`; rerun with `--profile <name>` |
| `run_variants.py` prints `STATE UNKNOWN` (exit code 3) | run started, end not confirmed (timeout, lost connection, Ctrl+C) | start nothing on that testbench; user checks the Maestro window; then the printed `--restore-only --close-session` command |
| every call times out right after `run_and_wait` timed out and the session was closed | closing a Maestro window with a live run opens an exit question (modal) that blocks Virtuoso | ask the user to answer the dialog (or get their permission to dismiss that one window); next time wait, or `maeStopSimulation(?session <session>)` before closing |
| Maestro Nominal column shows `sim err`, corners are fine | corners carry the model files, the test itself has none | switch the Nominal column off (`maestro_corners.py` does it) or run a `tt` corner instead |
| a corner point fails with "undefined model" or a duplicate definition | model list of that corner incomplete, or the test-level model file is loaded as well | `maestro_corners.py --show`; write the table again with one `--include-tpl` per model file |
| spec column says `maximize` / `minimize` and marks a good value `fail` | `maeSetSpec ?maximum` / `?minimum` are optimiser goals | `vb.setup_maestro(specs={"OUT": ("max", "3.5")})` writes an upper limit (`?lt`); `"min"` a lower limit (`?gt`) |
| `maeOpenSetup failed`, or the view is locked | an earlier script left a Maestro session open (raw SKILL without `maeCloseSession`) | `client.maestro.list_session_states()`; close only sessions of your own testbench; use the `vb.*` wrappers, which always close |
| transient is huge / slow | everything saved, `strobeoutput=all` | `--save "<nets>"`; `strobeperiod=... strobeoutput=strobeonly` |
| DC mismatch / Monte Carlo results inconsistent | Spectre X was used | classic `spectre` only |
| no convergence at one corner | start-up state, floating node, extreme bias | check for floating nodes first (`check_and_save` diagnostics, operating point); only then add initial conditions or a supply ramp; report the corner as `INVALID`, do not drop it silently |

## Results

| Symptom | Cause | Action |
|---|---|---|
| `c.maestro.read_results()` returns `{}` (empty Maestro readback) | ICADVM18.1 (`maeExportOutputView` rejects `?testName`) | `vb.read_maestro_scalars(...)` or `vb.export_maestro_csv(...)` |
| an output reads `nil` / `eval err` | wrong net or instance path, analysis disabled, expression error | check names against the schematic; confirm the analysis ran; simplify to `VDC`, `value`, `cross`, `ymax` |
| `TypeError` on `min()`/`max()`/`<` with PSF data | complex-typed DC/tran vectors | `vb.to_real_list(...)` |
| bus net not found in PSF | backslash-escaped name | use the raw key, e.g. `r"DOUT\<0\>"`; list keys with `psf_inspect.py` |
| `results_to_csv.py detail` picks wrong columns | export layout differs | `--show-columns`, then `--metric-col/--value-col/--cond-col` |
| `wave_to_csv.py`: `no numeric rows` | export failed or the expression is not a waveform | re-export; check the expression in the calculator |
| a waveform column is constant | stimulus not reaching the node | bench `INVALID`: check source type/parameters, connectivity, enable pins |
| `op_table.py`: device `NOT FOUND` | different instance path or operating-point names | list real names (Results Browser or `psf_inspect.py`), use the inner device path for subcircuit devices |
| operating point far from the hand design | wrong variable value, mirror ratio, floating bias, wrong source polarity; or, on a verified bench, a wrong hand model or DUT | check the bench first; if it is confirmed, it is a design finding: redo the hand design for that device; do not start tuning sizes |
| another user's Maestro session is open | shared CIW | do not close it; `list_session_states()`; ask the user |
