# Maestro output expressions (copy, then replace net/instance names)

Use with `vb.setup_maestro(..., expr_outputs={...})` from `virtuoso-design-sim`. Net names are schematic paths such as `"/out"`; instance terminals such as `"/V_VDD/PLUS"`. Replace them with the names in your testbench.

**Reliability order:** (1) primitives `value`, `cross`, `ymax`, `ymin`, `average`, `dB20`, `mag`, `phase`, `VDC`, `VF`, `VT`, `IDC`, `OP` — available in every ADE version; (2) convenience functions (`bandwidth`, `gainBwProd`, `phaseMargin`, `gainMargin`); (3) if Maestro rejects an expression, export the waveform to CSV and compute with `analog_calc.py` (`pm`, `step`, `noise`). Never invent a function name; if unsure, use level (1) or (3).

## DC / operating point

| Metric | Expression |
|---|---|
| Node voltage | `VDC("/out")` |
| Supply current (positive number) | `abs(IDC("/V_VDD/PLUS"))` |
| Power | `abs(IDC("/V_VDD/PLUS")) * 1.2` (use the supply value or its design variable) |
| Device OP value | `OP("/I0/M1" "gm")`, `"gds"`, `"id"`, `"vdsat"`, `"vth"`, `"vds"`, `"region"`. For PDK subcircuit devices the inner instance path may be needed; check names in the Results Browser once. |
| Saturation margin | `abs(OP("/I0/M1" "vds")) - abs(OP("/I0/M1" "vdsat"))` |
| Buffer offset (MC) | `VDC("/out") - VDC("/in")` |

Enable `saveOppoint` in the dc analysis (`"saveOppoint": True` in setup_maestro) to get OP values.

## AC

| Metric | Expression |
|---|---|
| Gain curve (dB) | `dB20(VF("/out"))` |
| Low-frequency gain (dB) at 1 Hz | `value(dB20(VF("/out")) 1)` |
| Differential gain (dB) | `value(dB20(VF("/outp") - VF("/outn")) 1)` (drive ±0.5 AC on the inputs) |
| Unity-gain frequency | `cross(dB20(VF("/out")) 0 1 "falling")` |
| −3 dB bandwidth | `bandwidth(mag(VF("/out")) 3 "low")` |
| GBW | `gainBwProd(VF("/out"))` (or A0 × f−3dB from the two rows above) |
| Phase at unity gain (open-loop AC bench) | `value(phase(VF("/out")) cross(dB20(VF("/out")) 0 1 "falling"))` — if the phase at 1 Hz is ≈ 0°, PM = 180 + this value. Prefer the stb bench. |
| PSRR (AC source on supply, 1 V) | `value(dB20(VF("/out")) 1k)` (= supply feedthrough; PSRR = −this, normalize by gain if input-referred) |
| CMRR | `value(dB20(VF("/out")) 1)` on the diff bench minus the same on the CM bench (same OP) |

## STB (loop stability; needs an `iprobe` / `diffstbprobe` in the loop and the stb analysis pointing to it)

| Metric | Expression |
|---|---|
| Phase margin | `getData("phaseMargin" ?result "stb_margin")` (the value Spectre itself computes) |
| Frequency of that margin | `getData("phaseMarginFreq" ?result "stb_margin")` |
| Gain margin (dB) | `getData("gainMargin" ?result "stb_margin")`; `nil` when the phase never reaches the −180° point in the sweep = no gain-margin crossing, not an error |
| Loop gain (dB) at the first sweep point | `value(dB20(getData("loopGain" ?result "stb")) 1k)` (use a frequency inside the sweep) |
| Unity loop-gain frequency | `cross(dB20(getData("loopGain" ?result "stb")) 0 1 "falling")` |

**Do not use `phaseMargin(getData("loopGain" ?result "stb"))`.** Spectre's loop gain starts at +180° (it is −T); on that data the function returns the true margin minus 180° (on the tested release; see `virtuoso-design-sim`). `phaseMargin(-getData("loopGain" ?result "stb"))` and `value(phase(getData("loopGain" ?result "stb")) <unity frequency>)` give the right value. A negative PM on an amplifier that settles in transient is this convention error.

Cross-check once per design: export `loopGain` magnitude/phase vs frequency to CSV (`freq,mag_db,phase_deg`) and run `analog_calc.py pm loop.csv`. It reports **all** unity crossings and warns if there are several. Standalone Spectre writes the same margins to the `<stb name>.margin.stb` result file.

## Transient

| Metric | Expression |
|---|---|
| Value at a time | `value(VT("/out") 2u)` |
| Max / min | `ymax(VT("/out"))`, `ymin(VT("/out"))` |
| Time of first crossing | `cross(VT("/out") 0.6 1 "rising")` |
| Delay CLK→out (50 %) | `cross(VT("/out") 0.6 1 "falling") - cross(VT("/clk") 0.6 1 "rising")` (0.6 = VDD/2 for 1.2 V) |
| Maximum slope (V/s) in a window | `ymax(abs(deriv(clip(VT("/out") <t1> <t2>))))`. It is the slew rate only if it stays the same when the step doubles; a linear loop gives at most 2π·GBW·step |
| Average slope 20–80 % (V/s), step from V0 to V1 | `(0.6*(V1-V0)) / (cross(VT("/out") V0+0.8*(V1-V0) 1 "rising") - cross(VT("/out") V0+0.2*(V1-V0) 1 "rising"))` (write V0, V1 as numbers) |
| Overshoot (V) | `ymax(VT("/out")) - value(VT("/out") <t_end>)` |
| Average supply current | `average(abs(IT("/V_VDD/PLUS")))` |

Settling time and overshoot % are easiest and safest from an exported waveform: `analog_calc.py step out.csv --t-step 1u --band 0.001`.

## Noise

| Metric | Expression |
|---|---|
| Output noise density | `getData("out" ?result "noise")` (V/√Hz) |
| Integrated output noise f1…f2 | `sqrt(integ(pow(getData("out" ?result "noise") 2) 1 10M))` |

Square the density before integrating. Cross-check with `analog_calc.py noise noise.csv --f1 1 --f2 10M`. The noise analysis itself in Maestro: keys in the Maestro reference of `virtuoso-design-sim` (the input source needs the `iprobe` key).

## SerDes / differential measurements

| Metric | Expression |
|---|---|
| Differential gain at a frequency (dB) | `value(dB20(VF("/outp") - VF("/outn")) 10G)` (source: ±0.5 AC on the two inputs) |
| Boost vs low frequency (dB) | `value(dB20(VF("/outp") - VF("/outn")) 10G) - value(dB20(VF("/outp") - VF("/outn")) 100M)` |
| Output common mode | `(VDC("/outp") + VDC("/outn")) / 2` |
| Differential waveform | `VT("/outp") - VT("/outn")` (export → `serdes_calc.py lin` for a DC sweep; fold at the UI for an eye) |
| Sampled value at the decision instant | `value(VT("/outp") - VT("/outn") <t_sample>)` |
| Clk→Q delay | `cross(VT("/q") <VDD/2> 1 "rising") - cross(VT("/clk") <VDD/2> 1 "rising")` |
| Duty cycle of a clock | `(cross(VT("/clk") <VDD/2> 1 "falling") - cross(VT("/clk") <VDD/2> 1 "rising")) * <f_clk>` (use edges after start-up) |
| Return loss from `sp` analysis | S11 in dB from the sp result (calculator function `sp` / Direct Plot → S-parameter); if the expression is rejected, write the S-parameter file (`file=` option of the sp analysis) and read it offline |

Code sweeps (CTLE/VGA/tap/DAC codes): make the code a design variable and sweep it in Maestro; each code is one `condition` in the results CSV.

## Exporting a waveform for analog_calc.py

`c.maestro.export_waveform(session, 'VT("/out")', "./out.txt", analysis="tran", history=history)` (see `virtuoso-design-sim`), then convert it with that skill's `wave_to_csv.py` tool to a CSV with header `time,v` (or `freq,mag_db,phase_deg` / `freq,vn`). From a Spectre raw directory use its `psf_inspect.py --csv-out`.

## Results CSV for spec_check.py

One row per metric and condition: `metric,condition,value`. Use the metric names from spec.json; condition names from its `conditions` list (e.g. `tt_27`). Write `INVALID` or `NOT RUN` instead of a number when appropriate. The `results_to_csv.py` tool of `virtuoso-design-sim` builds this file from the Maestro scalar readback or the Detail CSV; its `op_table.py` tool performs the operating-point check of stage S4.
