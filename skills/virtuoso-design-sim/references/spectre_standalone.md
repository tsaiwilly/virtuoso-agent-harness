# Standalone Spectre: export netlist, edit, run, read PSF

Use this path when Maestro option keys for an analysis are not confirmed, for corner loops, and for anything scripted end-to-end. The netlist is plain text: you can see exactly what will be simulated.

## Flow

1. Export: `exp = client.schematic.export_netlist(lib, tb_cell, Path("./netlist_out"))` → read `Path(exp["input_file"])` (note: the dict key is `"input_file"`). Never read a stale `input.scs` if `export_netlist` failed.
2. Inspect it against the intended circuit and sources **before** running:
   ```text
   python <skill>/scripts/netlist_tool.py info netlist_out/input.scs
   ```
   It lists parameters, model includes and sections, temperature, saved signals and analyses. `analogLib/pmos`/`nmos` netlist as bare `pmos`/`nmos`, not PDK models: use the PDK devices.
   A schematic export declares the design variables **without values** (`parameters VDD CL WF1`); `info` lists them as `parameters WITHOUT a value` and Spectre cannot run the file until step 3 gives every one a value.
3. Edit a **copy** (the tool never changes the original):
   ```text
   python <skill>/scripts/netlist_tool.py edit netlist_out/input.scs --out run/tb_ac.scs --params-file base_vars.json --save "VIN VOUT" --add-analysis "ac ac start=10k stop=100M dec=20" --add-analysis "dcOp dc"
   ```
   - `--params-file base_vars.json` gives every design variable its baseline value; `--param NAME=VALUE` overrides one (a candidate size, a corner supply). Never pass `-param X=Y` on the Spectre command line.
   - `--save "<nets and device values>"` replaces `saveOptions options save=allpub` by `save <nets>` + `save=selected`. Devices inside the DUT are named `<DUT instance>.<device>`, e.g. `XDUT.M1:oppoint`.
   - For long transients use `strobeperiod=... strobeoutput=strobeonly`, never `strobeoutput=all`.
   - Exit code 1 and a `WARNING` line mean the copy is not runnable (a variable still has no value, an include did not match).
4. Run with classic Spectre and read the verdict line of every netlist:
   ```text
   python <skill>/scripts/run_spectre.py --netlist run/tb_ac.scs --work-dir run
   ```
   Each netlist gets `<work-dir>/<name>/<name>.raw` and `spectre.out`. `OK` = Spectre finished without errors; `FAIL` prints the error lines. `--netlist a.scs b.scs` or `"run/*.scs"` runs several; `--timeout` for long transients; `--show-warnings` lists the distinct warnings. A netlist with `dcmatch` or `montecarlo` is refused in any mode other than classic. `INVALID ... the simulator did not use these parameter values`: a model file defines a parameter with the same name as a design variable (names can be case-insensitive: `R1` = `r1`) and replaced it; the run has 0 errors and wrong numbers. Rename the variable (never short generic names such as `R1`, `R2`, `C1`), export again. (Custom Python: `SpectreSimulator.from_env(spectre_args=spectre_mode_args("spectre"), ...)` from the toolkit's `virtuoso-bridge-lite/skills/spectre/SKILL.md`; verify `res.ok`.)
5. Parse the raw folder with `scripts/psf_inspect.py` (`--json-out op.json` writes clean UTF-8 JSON without Windows PowerShell UTF-16 `>` redirection) or pass the `.raw` folder / `dcOpInfo.info` **directly** to `scripts/op_table.py --op <raw_dir>`:
   ```text
   python <skill>/scripts/op_table.py --op <raw> --expect expected_id.csv                  # direct S4 gate on .raw or dcOpInfo.info!
   python <skill>/scripts/psf_inspect.py --raw-dir <raw>                                   # which files and signals exist
   python <skill>/scripts/psf_inspect.py --raw-dir <raw> --file ac.ac --signal VOUT          # min/max summary
   python <skill>/scripts/psf_inspect.py --raw-dir <raw> --file tran.tran.tran --signal VOUT --csv-out vout.csv
   ```
   - Always check `run_spectre.py --show-warnings` for `CMI-275*` SOA overvoltage warnings (`vgs_max` / `vds_max` / `vgd_max` / `vbd_max`): any `CMI-275*` warning means thin-oxide SOA is violated even if `0 errors` is reported.
   - `read_psf_ascii` needs a `pathlib.Path`, not a string. A `dc` sweep of a variable that has the same name as a saved net (`param=VIN`, net `VIN`) confuses name-keyed readers (NaN, shifted columns): `psf_inspect.py` reads such files by position and prints a NOTE.
   - **Gotchas**: always convert DC/Tran PSF vectors via `vb.to_real_list(...)` (`complex` values like `(0.5+0j)` raise `TypeError` on `min()`/`max()`/`<`); bus nets keep backslash escapes (`r"DOUT\<0\>"`).
   - `--csv-out` writes `time,v` for transient and `freq,mag_db,phase_deg` (phase unwrapped) for AC/stb vectors — the formats the analysis tools read ([references/results_handoff.md](results_handoff.md)).
   - Loop stability writes two files: `<stb name>.stb` (signal `loopGain`) and `<stb name>.margin.stb` with Spectre's own `phaseMargin`, `phaseMarginFreq`, `gainMargin`, `gainMarginFreq`. A margin that shows a unit text instead of a number was not found in the sweep.

## Analysis statements

Print a template with `python <skill>/scripts/netlist_tool.py snippet <name>` and adapt node and instance names. Confirm option names on the installed version with `spectre -h <analysis>` on the simulation host: `print(vb.get_client().run_shell_command("spectre -h dcmatch", timeout=60).output)`.

| Purpose | Statement (template) | Needs in the testbench |
|---|---|---|
| DC operating point + device values | `dcOp dc` and `dcOpInfo info what=oppoint where=rawfile`, plus `save M1:oppoint` per device | — |
| DC sweep of a parameter | `dcSweep dc param=VDIFF start=-0.3 stop=0.3 step=5m` | the parameter in `parameters` |
| Temperature sweep | `dcTemp dc param=temp start=-40 stop=125 step=5` | — |
| AC | `ac ac start=10k stop=100G dec=20` | a source with AC magnitude |
| Transient | `tran tran stop=3u errpreset=moderate` | — |
| Loop stability | `stbLoop stb start=1 stop=10G dec=20 probe=IPRB0` | an `iprobe` instance `IPRB0` in the feedback wire |
| Noise | `noiseOut (out 0) noise start=1 stop=10G dec=20 iprobe=V_IN` | output nodes, input source name |
| S-parameters | `spAna sp ports=[PORT0 PORT1] start=10M stop=40G dec=50` | `port` instances |
| Periodic steady state | `pssAna pss fund=1G harms=10 errpreset=conservative tstab=5n` | a periodic stimulus |
| Oscillator steady state | `pssOsc (out 0) pss fund=<estimate> harms=15 errpreset=conservative tstab=3n` plus `ic out=0` (added like an analysis) to start it | the node pair in brackets makes the analysis autonomous; take the estimate from a transient |
| Periodic noise / phase noise | `pnoiseAna (out 0) pnoise start=10k stop=1G dec=10 maxsideband=15 relharmnum=1 sweeptype=relative` | must follow `pss`; save the output node |
| DC mismatch contributors | `dcmm (out 0) dcmatch mth=0.9 method=statistics variations=mismatch where=logfile` | **classic spectre only**; model section with mismatch statistics (see Mismatch) |
| Monte Carlo | `mc1 montecarlo numruns=200 seed=12345 variations=mismatch donominal=yes savefamilyplots=yes { dcOp dc }` (one line with `--add-analysis`; several child analyses separated by `;`) | statistics blocks in the PDK models; **classic spectre for DC mismatch** |

The simulation host's shell may be csh: `spectre -h pnoise | grep noisetype` works, `2>&1` does not ("Ambiguous output redirect").

Instance names in the netlist can differ from the schematic names (hierarchy, escaping): take them from `netlist_tool.py info` / the netlist text, never from memory.

## Corners (PVT) as separate netlists (mandatory ≥17 corners across all voltage sources)

Never use a 3-corner shortcut (`tt_27 / ss_85 / ff_0`). Unless following an existing Maestro corner table (`vb.read_maestro_corners_and_vars`), confirm `(normal_V, low_V, high_V)` for **every distinct voltage source** on the testbench (`VDD`, `VDDA`, `VDDIO`, …) with the user, save that table into the project's `AGENTS.md`, and generate the **≥17-corner** matrix (`tt_vnom_85` + `{ss, ff, sf, fs} × {vlow, vhigh} × {-40°C, 125°C}`; add `--include-tt27` for an 18th `27°C` baseline) via `pvt17`:

```text
python <skill>/scripts/netlist_tool.py pvt17 --rail VDD=1.00,0.90,1.10 --rail VDDA=2.50,2.25,2.75 --sections tt=corner_tt,ss=corner_ss,ff=corner_ff,sf=corner_sf,fs=corner_fs --out corners_17.json
python <skill>/scripts/netlist_tool.py corners run/tb_ac.scs --matrix corners_17.json --out-dir run --only-file <part of the model file name>
```
- `pvt17` prints the exact `conditions` JSON array to paste into `spec.json` so condition names match automatically.
- One netlist per condition is written; `corners` prints what it changed in each. `--only-file` limits the section change to the transistor model include when the netlist has several `include ... section=` lines (resistor, capacitor, mismatch sections stay as they are unless you change them on purpose).
- A `WARNING: no include ... section= line matched` means the corner was **not** applied: stop and read the include lines with `netlist_tool.py info`.
- Section names are PDK-specific. `--sections` maps each corner to the kit's name; the default is plain `tt` … `fs`, the example above shows the `corner_tt` … `corner_fs` style, and other kits split sections per device type (`mos_tt`, `res_tt`, `cap_tt`) or name the mismatch section `mismatch` or `mc`. Read them from the model file or the PDK documentation; ask the user if unsure. List them on the host: `vb.get_client().run_shell_command("grep -n -i '^ *section ' <model file>", timeout=60).output`.
- **Wrapper file with only the typical section.** A model wrapper (e.g. `models.scs`) may define only the typical corner and include the full model file itself; the other corners are then not reachable through it. Pass `--drop-include <wrapper file name>` and repeatable `--include-tpl 'include "<model file>" section={section}'` to `pvt17` (or `{"drop_include": ..., "add_include": ...}` in `corners.json`). Add one `--include-tpl` per device family the circuit uses (transistors, resistors, capacitors); with per-device sections that is e.g. `section=mos_{proc_mos}` and `section=res_{proc_pas}` (`{proc_pas}` keeps passives typical at `sf` / `fs`).
- Run each netlist (step 4), extract the metrics, and store them with the condition name: `scripts/results_to_csv.py ... --condition ss_vlow_125 --append`.

## Mismatch

1. **Model section first.** The typical-corner section normally has no mismatch statistics. Replace the model include by the section that carries local mismatch (`--drop-include` / `--add-include`, names from the model file). Without it both analyses run without error and report a variation of exactly 0: that is `INVALID`, not a result.
2. `dcmatch` (fast): which devices dominate the variation of the chosen output. Unity-gain buffer: output node against ground = input-referred offset. Use `method=statistics variations=mismatch` when the PDK describes mismatch in statistics blocks (the usual form); `method=standard` needs dcmatch parameters in the model cards and otherwise lists no device at all. With `where=logfile` the table is in `spectre.out`:
   ```text
   python <skill>/scripts/results_to_csv.py dcmatch run/tb_dcmm/spectre.out --metric Vos3s --condition tt_27 --out results.csv --append
   ```
   It prints the contribution of each device (largest first = the one to enlarge) and writes the 3-sigma value in mV; a variation of 0 becomes `INVALID`.
3. Then `montecarlo` with `variations=mismatch` (≥ 200 runs) for sigma; `variations=all` for process + mismatch.
4. Both with classic `spectre` (`run_spectre.py` default; it refuses other modes for these analyses): never `+x`, `+preset=ax/cx/mx/lx/vx`, or Maestro Spectre X mode for DC mismatch.
5. Read it: `python <skill>/scripts/results_to_csv.py mc <raw folder> --expr "VOUT-VIN" --metric Vos --unit mV --condition tt_27 --out results.csv --append` → mean (systematic part), sigma, `|mean| + 3 sigma`, seed, count. Its warning "another operating state" (samples far from the main group) is a start-up or latch failure of the design, not spread: open one of the listed iterations.
6. Report mean, sigma, sample count and seed. Zero failures in N samples is not zero failure probability.

## Noise and phase noise results

```text
python <skill>/scripts/results_to_csv.py noise <raw>/noiseOut.noise --f1 1k --f2 100M --spot 1M --metric Vn --condition tt_27 --out results.csv --append
python <skill>/scripts/results_to_csv.py pnoise <raw> --pss pssOsc --pnoise pnoiseAna --node out --spot 1M --f1 1M --f2 1G --csv-out pn.csv
```
- `noise`: integrated output RMS, input-referred RMS (output / gain), density at the spots, and each device's share of the noise power split into thermal and flicker = the device to change. `psf_inspect.py --csv-out` on a `.noise` file writes `freq,vn` for `analog_calc.py noise`.
- `pnoise`: carrier frequency and amplitude from `<pss>.fd.pss`, single-sideband phase noise in dBc/Hz at the spots with the device shares, the 1/f³ corner, RMS jitter in the band, and a `freq,l_dbc` file for `analog_calc.py jitter` and the PLL noise budget (`serdes_calc.py pll --vco-pn`). It serves an oscillator and a driven clock buffer alike.
