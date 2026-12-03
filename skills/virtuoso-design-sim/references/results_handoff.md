# Results hand-off: from simulation to the design flow

The `analog-design-methodology` skill judges and tunes the design from three kinds of files. Produce exactly these; do not judge pass/fail from raw numbers by eye. `<analog-skill>` = the folder of the `analog-design-methodology` skill (normally the sibling of this skill's folder).

| File | Format | Made with | Consumed by |
|---|---|---|---|
| Results table | CSV `metric,condition,value` | `scripts/results_to_csv.py` | `<analog-skill>/scripts/spec_check.py check` / `sens` / `compare` |
| Waveform or sweep | CSV with a header (`time,v` · `freq,mag_db,phase_deg` · `freq,vn` · `code,value` · `vin,vout`) | `scripts/wave_to_csv.py` or `scripts/psf_inspect.py --csv-out` | `<analog-skill>/scripts/analog_calc.py` (`step`, `pm`, `noise`, `dnl`, `jitter`) and `serdes_calc.py` (`lin`) |
| Operating-point table | printed Markdown table + gate verdict | `scripts/op_table.py` | S4 gate; paste into `design_state.md` |

## 1. Operating-point gate (do this before any other measurement)

1. Write the hand values to `expected_id.csv` in the work folder: `device,id` (optional third column `region`), one row per transistor, taken from `design_state.md`. Currents as `2.5e-05` or `25u`. Region as a word (`sat`, `triode`, `sub`, `off`) or the model's code. `sat` also accepts a device that the model reports as subthreshold when its |VDS| − |VDSAT| passes and |VDS| ≥ 100 mV: a device sized at gm/ID ≥ 17 is in weak inversion on purpose.
2. Get the simulated values:
   - **Maestro path:** add outputs with `vb.op_expr_outputs({"M1": "/I0/M1", ...})`, run the dc analysis with `saveOppoint`, save the text returned by `vb.read_maestro_scalars(...)` to `scalars.txt`.
   - **Standalone path:** add `save M1:oppoint` (per device) and the `dcOp` / `dcOpInfo` statements, run, then `python <skill>/scripts/psf_inspect.py --raw-dir <raw> --file <operating-point file> > op.json`.
3. Check:
   ```text
   python <skill>/scripts/op_table.py --scalars-file scalars.txt --expect expected_id.csv
   python <skill>/scripts/op_table.py --op op.json --expect expected_id.csv
   ```
4. The table lists ID, gm, gm/ID, gds, VGS, VDS, VDSAT per device and flags: current more than 30 % from the hand value, `|VDS| − |VDSAT| < 50 mV`, wrong region, device not found. Exit code 0 = gate passed. Compare `gds` of the devices on the output node to see which one limits the gain.
5. IF any device is flagged → first re-check the bench: floating pin, wrong variable value, mirror ratio, source polarity, stimulus at the pins. A bench error makes the measurement `INVALID`: fix it.
   IF the bench is confirmed (sources, connections and outputs verified) and a device is still flagged → the bench is valid; the DUT or the hand model is wrong. Record it as a design finding and return to the hand design (`analog-design-methodology`, stage S3) for that device.
   Clocked or dynamic circuits (comparator, latch, sampler, switch, divider): the operating point checks only the static bias devices (tail sources, bias mirrors, loads). Prove the rest with the card's transient test.
6. IF a value reads `nil` or the device is "NOT FOUND": the operating-point parameter name or the instance path is different on this PDK (subcircuit devices often need an inner path). Open one result in the Results Browser or run `psf_inspect.py` without `--file` to list the real names, then use those.

## 2. Results table

Maestro scalar readback (one condition per run):
```text
python <skill>/scripts/results_to_csv.py scalars --file scalars.txt --condition tt_27 --out results.csv --append
```
Maestro Detail CSV from `vb.export_maestro_csv(...)` (may contain several corners):
```text
python <skill>/scripts/results_to_csv.py detail mae.csv --show-columns
python <skill>/scripts/results_to_csv.py detail mae.csv --out results.csv --test MAIN_TEST
```
- Run `--show-columns` first. IF the automatic column choice is wrong, name the columns: `--metric-col <name> --value-col <name> --cond-col <name>`, or for one column per corner `--cond-cols C0,C1,C2`.
- Metric names must equal the names in `spec.json` (`--rename OLD=NEW` if they differ). Condition names must equal its `conditions` list.
- A value that is missing, `nil` or `eval err` becomes `INVALID`; the tool lists them. Fix the expression, net name or analysis — do not delete the row.
- `--append` keeps earlier rows and replaces a row with the same metric and condition.
- Combine per-corner files: `python <skill>/scripts/results_to_csv.py merge tt.csv ss.csv ff.csv --out results.csv`.
- Mismatch from a `dcmatch` run: `python <skill>/scripts/results_to_csv.py dcmatch <spectre.out> --metric Vos3s --condition tt_27 --out results.csv --append` ([references/spectre_standalone.md](spectre_standalone.md), Mismatch).
- Stability margins from a standalone run: `python <skill>/scripts/psf_inspect.py --raw-dir <raw> --file <stb name>.margin.stb` prints Spectre's `phaseMargin` and `gainMargin`; add them with `results_to_csv.py scalars --text '(("PM" <value>))'`.

Then:
```text
python <analog-skill>/scripts/spec_check.py check --spec spec.json results.csv
```

## 3. Waveforms and sweeps

From Maestro: `c.maestro.export_waveform(session, 'VT("/VOUT")', "./vout.txt", analysis="tran", history=history)`, then
```text
python <skill>/scripts/wave_to_csv.py vout.txt --header time,v --out vout.csv
```
Loop gain for phase margin (two exports with the same sweep, magnitude in dB and phase in degrees):
```text
python <skill>/scripts/wave_to_csv.py loop_db.txt --merge loop_phase.txt --header freq,mag_db,phase_deg --out loop.csv
```
From a Spectre raw directory: `python <skill>/scripts/psf_inspect.py --raw-dir <raw> --file <file> --signal <name> --csv-out <out.csv>`.

| Goal | Header | Next command |
|---|---|---|
| Slew, settling, overshoot | `time,v` | `python <analog-skill>/scripts/analog_calc.py step vout.csv --t-step <t> --band 0.01` |
| Phase and gain margin (all crossings) | `freq,mag_db,phase_deg` | `python <analog-skill>/scripts/analog_calc.py pm loop.csv` |
| Integrated noise | `freq,vn` | `python <analog-skill>/scripts/analog_calc.py noise noise.csv --f1 <f> --f2 <f>` |
| DNL / INL of a code sweep | `code,value` | `python <analog-skill>/scripts/analog_calc.py dnl sweep.csv` |
| Compression, THD | `vin,vout` | `python <analog-skill>/scripts/serdes_calc.py lin sweep.csv --amp <A>` |
| RMS jitter | `freq,l_dbc` | `python <analog-skill>/scripts/analog_calc.py jitter pn.csv --fc <f0>` |

`wave_to_csv.py` warns when a column is constant: a flat output usually means the stimulus did not reach the node (bench `INVALID`).

### Direct high-resolution waveform & eye-diagram PNG rendering (no ViVA / no VNC needed)

Render lossless PNG plots directly from `.raw` PSF directories or `.csv` files and inspect them with `read`:
```text
python <skill>/scripts/wave_plot.py eye  <raw_or_csv> --signal OUTP-OUTN --out eye.png
python <skill>/scripts/wave_plot.py tran <raw_or_csv> --signals "VCTRL;CK_I,CK_Q" --t-start 200n --out lock.png
python <skill>/scripts/wave_plot.py bode pn.csv --signals l_dbc --out pnoise.png
python <skill>/scripts/wave_plot.py hist mc_samples.csv --col Vos --min -5e-3 --max 5e-3 --out mc_hist.png
```
For schematic and symbol visual verification without hijacking the user's VNC desktop, run `python <skill>/scripts/export_view_image.py --lib <lib> --cell <cell> --view schematic --out sch.png` (`--theme paper` for black-on-white publication figures) and inspect `sch.png` with `read`.

## 4. Sensitivity runs (which transistor to resize)

`scripts/run_variants.py` produces one results CSV per knob ([references/maestro.md](maestro.md)); then
```text
python <analog-skill>/scripts/spec_check.py sens --spec spec.json --base sens/base.csv --pert "W1+20%=sens/W1+20pct.csv" --pert "ITAIL+20%=sens/ITAIL+20pct.csv"
```
`run_variants.py --dry-run` prints this command with the right file names.

## 5. What to report back after every simulation

1. What was run: cell, test, analyses, condition, history name or raw directory.
2. Validity: operating-point gate verdict, `status` / `res.ok`, list of `INVALID` outputs.
3. Files written: results CSV, waveform CSVs.
4. The `spec_check.py` table (not your own judgement of pass/fail).
5. What was not run.

## 6. Other result converters

| Result | Command | Gives |
|---|---|---|
| Monte Carlo of a DC quantity | `results_to_csv.py mc <raw> --expr "VOUT-VIN" --metric Vos ...` | mean, sigma, `|mean| + 3 sigma`; warns when samples sit in another operating state |
| Noise | `results_to_csv.py noise <raw>/<name>.noise --f1 .. --f2 ..` | integrated RMS, device shares (thermal / flicker) |
| Phase noise (pss + pnoise) | `results_to_csv.py pnoise <raw> --pss .. --pnoise .. --node ..` | dBc/Hz, jitter, `freq,l_dbc` file |
| Clock waveform | `psf_inspect.py --csv-out` then `<analog-skill>/scripts/analog_calc.py clock` | frequency, duty cycle, edges |

Operating-point gate with a load-dependent device (LDO pass device, output stage): keep one expected-current file per load condition.
