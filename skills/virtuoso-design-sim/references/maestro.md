# Maestro (`maestro` view): setup, run, readback

Recommended path for dc / ac / tran with reusable outputs. For other analyses see "Other analyses" below.

## Setup

Use `scripts/create_and_run_maestro.py` or `vb.setup_maestro(...)` (see `scripts/vb_helpers.py` for full SKILL/option syntax):

```python
import vb_helpers as vb
c = vb.get_client()
vb.setup_maestro(c, lib, tb_cell, "MAIN_TEST",
    analyses={
        "dc": {"saveOppoint": True, "dev": "/V_IN", "param": "dc", "start": "0", "stop": "1.0", "incrType": "Linear", "stepTypeLin": "Step Size", "step": "0.25"},
        "ac": {"start": "10k", "stop": "100M", "incrType": "Logarithmic", "stepTypeLog": "Points Per Decade", "dec": "20"},
        "tran": {"stop": "3u", "errpreset": "moderate"},
    },
    variables={"VDD": "1.0", "VCM": "0.5", "W1": "10u", "ITAIL": "50u"},
    net_outputs={"VIN_w": "/VIN", "VOUT_w": "/VOUT"},
    expr_outputs={"DC_OP": 'VDC("/VOUT")', "BW_3DB": 'bandwidth(mag(VF("/VOUT")) 3 "low")', "VOUT_MAX": 'ymax(VT("/VOUT"))'},
)
```

- `analyses`: one entry per analysis. For a DC operating point only, give `"dc": {"saveOppoint": True}` (no sweep keys). Add `"_enable": False` to switch one off.
- `variables`: every design variable used in the DUT and the testbench must have a value here, or the netlister stops.
- `expr_outputs`: scalar measurements. Copy expressions from `<analog-skill>/references/verification/maestro_expressions.md` (`<analog-skill>` = folder of the `analog-design-methodology` skill). Name each output exactly like the metric in `spec.json`. An output that already exists is replaced: calling `setup_maestro` again with a new expression changes it (the raw `maeAddOutput` call keeps the old expression and still returns `t`).
- `setup_maestro` checks every option key against Maestro before writing, closes its setup session in every case, and saves nothing on an error.
- `specs`: optional `{output name: (operator, limit)}` passed to `maeSetSpec` (`"gt"`/`"min"` for `> limit`, `"lt"`/`"max"` for `< limit`, `"range"` with `"lo hi"` / `(lo, hi)` formatted as `list("lo" "hi")`; note that `"minimum"`/`"maximum"` in `maeSetSpec` are optimizer minimize/maximize goals). Pass/fail judgement does not need it: `spec_check.py` does that from the CSV.

### Operating-point outputs for the bench gate

```python
ops = vb.op_expr_outputs({"M1": "/I0/M1", "M3": "/I0/M3", "M5": "/I0/M5"})   # id, gm, gds, vds, vdsat, region per device
vb.setup_maestro(c, lib, tb_cell, "MAIN_TEST", analyses={"dc": {"saveOppoint": True}}, expr_outputs=ops)
```
The instance path is the hierarchy seen from the testbench (`/<DUT instance name>/<device name>`). After the run, pass the scalar readback to `scripts/op_table.py --scalars-file` ([references/results_handoff.md](results_handoff.md)).

## Run in GUI mode and read back (ICADVM18.1 gotchas)

1. Check `c.maestro.list_session_states()` first so you don't disrupt open user Maestro windows.
2. `session = c.maestro.open_gui_session(lib, tb_cell)` → `c.maestro.save_setup(lib, tb_cell, session=session)` → `history, status = c.maestro.run_and_wait(session=session, timeout=300)` (`history = history.strip('"')`).
3. **ICADVM18.1 readback**: `c.maestro.read_results()` returns `{}` on ICADVM18.1 (`maeExportOutputView` rejects `?testName`). Use **`vb.read_maestro_scalars(c, session, "MAIN_TEST", history)`** (calls `maeOpenResults` + `maeGetResultOutputs` + `maeGetOutputValue` without `?session` on inner calls; avoid `maeCloseResults()`), **`vb.export_maestro_csv(c, session, history, "./mae.csv")`**, or `c.maestro.export_waveform(session, 'VT("/VOUT")', "./vout.txt", analysis="tran", history=history)`.
4. Call `c.maestro.close_gui_session(session, save=True)` to release the edit lock. During autonomous tuning iterations, inspect waveforms/eyes directly via `scripts/wave_plot.py` without popping up windows; when delivering final Maestro results (or when the user asks to view Maestro on VNC), reopen Maestro in Read-Only (`mode="r"`) directly on the `Results` tab via **`vb.open_maestro_results_readonly(c, lib, tb_cell, history=history)`** (`deOpenCellView(..., "r")` + `axlViewHistoryResults`) so the user can browse scalar results and waveforms without holding a `.cdslck`.

One-command version:

```text
python <skill>/scripts/create_and_run_maestro.py --lib <lib> --tb-cell tb_<dut> --test-name MAIN_TEST --dc-op --ac-start 10k --ac-stop 100M --tran-stop 3u --net-output VOUT:/VOUT --expr-output "A0:value(dB20(VF(\"/VOUT\")) 1)" --run --csv-out ./mae.csv
```

A run is valid only if: `status` is `done`, no simulated point failed, the history name is new, and every expected output has a number. `done` only means Maestro ended the run; a Spectre crash in one point still ends as `done`, so read the point logs before closing the session:

```python
points = vb.maestro_point_logs(c, session, history, "MAIN_TEST", download_to="./mae_point")   # [{"log", "status", "errors", "summary", ...}]
```
Every `status` must be `ok`. `download_to` also copies the first point's `spectre.out` and the netlist Maestro really simulated (`point_input.scs`): run `scripts/netlist_tool.py info` on it to confirm the analysis statements and variable values. `run_variants.py` does the point check itself. An output that reads `nil` is `INVALID` (wrong net name, analysis not enabled, or expression error) — fix it before judging the design.

## Several runs with different variable values (sensitivity, code sweeps, revisions)

```text
python <skill>/scripts/run_variants.py --lib <lib> --tb-cell tb_<dut> --test MAIN_TEST --base-vars base_vars.json --knobs W1,L4,ITAIL,CC --pert 20 --out-dir sens --condition tt_27 --dry-run
```
- `--dry-run` prints the plan (which variable changes to what, which CSV each run writes) and the `spec_check.py sens` command to run afterwards. Check it, then run again without `--dry-run`.
- Explicit variants (code sweeps, revisions): `--variants variants.json` with `{"code0": {"B0": "0", "B1": "0"}, "code1": {"B0": "1", "B1": "0"}}`.
- Each run gets a status in the console and in `<out-dir>/run_status.json`:

| Status | Meaning | CSV | Next |
|---|---|---|---|
| `VALID` | run `done`, every point's `spectre.out` read and none failed, every output a number | yes | use it |
| `UNCHECKED` | as VALID, but the point logs were not read (log folder not readable, `--no-point-check`) | yes | compare trends only; read each point with `vb.maestro_point_logs` before any `PASS`/`FAIL` |
| `PARTIAL` | as VALID or UNCHECKED, some outputs `nil` | yes, rows say `INVALID` | fix those expressions or nets |
| `INVALID` | run `done` but a point failed or nothing was read back | no | troubleshooting, then rerun |
| `ERROR` | run never started (setup failed) | no | fix the setup error |
| `UNKNOWN` | run started, end not confirmed (timeout, lost link, Ctrl+C) | no | see below |
| `NOT_RUN` | skipped after an earlier stop | no | rerun after the fix |

- Known end (no `UNKNOWN`): sessions are closed and the base values are written back. Exit code 0 = every run usable, 1 = some not.
- `UNKNOWN` (exit code 3): the session and history stay open, the base values are **not** restored, later runs are not started. Ask the user to look at the Maestro window: still running → wait; finished → read it with `vb.read_maestro_scalars`. Then run the printed `--restore-only --close-session <session>` command. Never start a new run on that testbench before this.
- A longer `--timeout` is the fix for a slow but healthy run; do not shorten it to save time.
- IF `run_variants.py` stops at a bridge call: do the same loop by hand — for each variant call `vb.setup_maestro(..., variables=<base + change>)`, then the four run/readback steps above, then `scripts/results_to_csv.py scalars`.

## Corners and Monte Carlo in Maestro

1. **Inspect existing Maestro corners headlessly first (`?mode "r"`):** call `vb.read_maestro_corners_and_vars(c, lib, tb_cell)` before asking or editing. If the user already configured corners and per-rail voltages in Maestro, **follow their Maestro corner table directly**. Keep routine visual checks non-intrusive via `scripts/export_view_image.py` (`hiExportImage`) and `scripts/wave_plot.py`; only open a foreground VNC window (`vb.open_and_fit_schematic(c, lib, tb_cell, view="maestro", mode="r")`) when the user asks for live GUI demonstration/assistance.
2. **When no Maestro corner table exists yet (mandatory ≥17 corners):** ask the user for `(normal_V, low_V, high_V)` of **every distinct named voltage source** on `tb_<dut>` (`VDD`, `VDDA`, `VDDIO`, …), record the confirmed table in the project's `AGENTS.md`, and run **at least 17 corners**: `(TT, normal_V, 85°C)` + `{SS, FF, SF, FS} × {low_V, high_V} × {-40°C, 125°C}` (`1 + 4×4 = 17` corners, never just `tt_27 / ss_85 / ff_0`).
3. **Write the corner table with the wrapper, not with hand-written SKILL** (ICADVM18.1 verified; the test must exist):
   ```text
   python <skill>/scripts/netlist_tool.py pvt17 --rail VDD=<nom>,<low>,<high> --include-tpl "include \"<model file>\" section={proc}" --out corners17.json
   python <skill>/scripts/maestro_corners.py --lib <lib> --tb-cell tb_<dut> --test-name MAIN_TEST --matrix corners17.json
   python <skill>/scripts/maestro_corners.py --lib <lib> --tb-cell tb_<dut> --show
   ```
   - Python form: `vb.setup_maestro_corners(c, lib, tb_cell, "MAIN_TEST", corners)` with the same JSON. Each corner gets the simulator temperature (corner variable `temperature`), every rail value and its own model file + section list (`{proc_mos}` / `{proc_pas}` templates give typical passives for `sf`/`fs`; a kit with several model files takes one `--include-tpl` per file). The result is read back and compared; a difference raises an error.
   - Because every corner carries its models, the model files of the test are cleared and the empty Nominal column is switched off: each point then loads exactly one model set. A point that fails with "undefined model" or "duplicate definition" means this rule was broken; read the include lines of its netlist.
   - `--enable a,b,c` runs a few corners first (prove the setup, estimate the run time); enable all before sign-off. Corners that already existed under other names are left alone and listed.
   - Nothing is written when an enabled corner outside the table has no model files itself (it runs on the test's model files, which would be cleared): choose `--disable-others` or `--keep-test-models` (then no corner may load a model twice). The cleared test model files are saved in `<matrix>.before.json`.
   - Extra per-corner values (a trim code, a bias that follows the supply): add them to that corner's `params` in the JSON before writing.
   - Name each corner exactly like the entries in the `conditions` list of `spec.json` (`tt_vnom_85`, `ss_vlow_125`, …) so the Detail CSV converts without renaming.
   - Specs in `vb.setup_maestro(specs=...)`: `"max"`/`"lt"` is an upper limit, `"min"`/`"gt"` a lower limit, `"range"` takes `"lo hi"`. (`maeSetSpec ?maximum` / `?minimum` are optimiser goals and show as `fail` on a good result.)
   - Long runs: set `run_and_wait(timeout=...)` above the expected time of all enabled points. After a timeout the run is still alive: do **not** close the session (it opens an exit question that blocks Virtuoso); wait and read the history, or stop it with `maeStopSimulation(?session <session>)` first.
   - Monte Carlo run mode and DC mismatch: classic `spectre` only (never Spectre X mode), through the standalone path.
   - IF the Maestro corner setup cannot be confirmed in two attempts: use the standalone Spectre path (`scripts/netlist_tool.py pvt17` + `corners`, see [references/spectre_standalone.md](spectre_standalone.md)).

## Other analyses (stb, noise, pss/pnoise, sp, dcmatch)

`maeSetAnalysis` takes the analysis name and an option list whose keys are the analysis-form field names. The keys for `dc`, `ac`, `tran` shown above are verified, and so is the loop-stability analysis (ICADVM18.1):

```python
"stb": {"start": "1k", "stop": "100G", "incrType": "Logarithmic", "stepTypeLog": "Points Per Decade", "dec": "20", "probe": "/IPRB"}
```
`probe` is the schematic path of the `iprobe` instance in the feedback wire. Phase margin output: `getData("phaseMargin" ?result "stb_margin")` (not `phaseMargin(...)` of the loop gain, see the Maestro expressions file).

Noise (verified, ICADVM18.1):

```python
"noise": {"start": "1", "stop": "10G", "incrType": "Logarithmic", "stepTypeLog": "Points Per Decade", "dec": "20",
          "outType": "voltage", "p": "/VOUT", "n": "/gnd!", "inType": "voltage", "inVsrc": "/V_IN", "iprobe": "/V_IN"}
```
The `iprobe` key carries the input source; `inType` and `inVsrc` alone write a statement without it and give no error, so read the statement back (step 3 below). Outputs: `getData("out" ?result "noise")`, integrated as in the Maestro expressions file.

For any other analysis (`sp`, `pss`, `pnoise`, `dcmatch` ...):

1. List its keys on the running session (the test must exist; the analysis need not be enabled):
   ```python
   keys = vb.maestro_analysis_keys(c, lib, tb_cell, "MAIN_TEST", "noise")     # {key: current value}
   ```
   This is `maeGetAnalysis(<test> <analysis> ?includeEmpty t)`, the method the Maestro manual gives.
2. Set only keys from that list. `vb.setup_maestro` refuses any other key and prints the valid ones.
3. After the first run, confirm the statement Maestro wrote: `vb.maestro_point_logs(..., download_to=...)`, then `python <skill>/scripts/netlist_tool.py info <point_input.scs>`.
4. IF the analysis still does not appear in that netlist after two attempts: run it through the standalone Spectre path ([references/spectre_standalone.md](spectre_standalone.md), `python <skill>/scripts/netlist_tool.py snippet <analysis>`).

DC mismatch and Monte Carlo: use the standalone path. They need the model section with mismatch statistics, which the typical-corner Maestro setup usually does not include.
