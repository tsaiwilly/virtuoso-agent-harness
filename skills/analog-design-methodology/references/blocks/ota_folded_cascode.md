# Block card: folded-cascode OTA (and common-mode feedback)

Devices (NMOS-input version): M1/M2 NMOS input pair, M0 tail; M3/M4 PMOS top current sources (each carries I1 + Icas); M5/M6 PMOS cascodes (folding); bottom: M7/M8 NMOS cascodes on M9/M10 NMOS current sinks (a cascoded mirror for single-ended output, or current sinks + CMFB for fully differential output).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| A0 60–75 dB in ONE stage, single dominant pole, high GBW with large CL | output swing must be near rail-to-rail → two-stage Miller |
| Load is purely capacitive (switched-capacitor circuits, sample-and-hold, pipelined/SAR residue amps) | resistive load → add an output stage |
| Input CM near one rail (NMOS input can go up to and above VDD) | lowest power is the priority and 35 dB is enough → 5T OTA |

## Typical specs and limits

| Metric | Typical |
|---|---|
| A0 | 60–75 dB (higher with gain boosting) |
| GBW | gm1/(2π·CL) |
| PM | 65–85°, limited by the folding-node pole |
| Power | ~2 × a 5T OTA with the same gm1 (the folding branches also carry current) |
| Output swing (single-ended) | Vdsat9 + Vdsat7 … VDD − Vdsat3 − Vdsat5 |

## Key equations

- `GBW = gm1/(2π·CL)`; `ID1 = gm1/(gm/ID)1`; tail `I0 = 2·ID1`
- Top sources: `ID3 = ID1 + Icas`; start with `Icas = ID1` (so `ID3 = I0`). Keep `Icas ≥ 0.2·ID1` at all corners, else the cascode branch starves during slewing.
- `Rout = [gm5·ro5·(ro1 ∥ ro3)] ∥ [gm7·ro7·ro9]`, `A0 = gm1·Rout`
- Folding-node pole `fp2 ≈ gm5/(2π·C_fold)`, `C_fold = Cgs5 + Cdb1 + Cdb3 + Cgd3 + Cgd1`. Require `fp2 ≥ 3·GBW` for PM ≥ 70°. The PMOS cascode (M5) is the speed bottleneck: keep it short-L with moderate gm/ID.
- `SR = min(I0, ID3)/CL` (single-ended)
- Input noise: `vn² ≈ (8kTγ/gm1)·(1 + gm3/gm1 + gm9/gm1)` → give M3 and M9 low gm/ID (6–8)
- Offset: input + `(gm3/gm1)²σVT3²` + `(gm9/gm1)²σVT9²`

## Sizing procedure

1. With PDK tables: `python <skill>/scripts/analog_calc.py fc --gbw .. --cl .. --lut-n <csv> --lut-p <csv> --l-in .. --l-tail .. --l-src .. --l-cas .. --l-mcas .. --l-mir .. --vdd .. --vcm .. [--input-type p]` → currents, widths, cascode gate voltages, headroom of every stack device, output range, A0 at each device's own |VDS| and which side limits it, folding pole, noise factor. Then steps 2–6 explain its output. Without tables: gm1 from GBW and CL (`analog_calc.py ota5t --gbw .. --cl ..` gives gm1, ID1, Itail; ignore its A0 line).
2. Set Icas = ID1 → top source current ID3 = 2·ID1; cascode branch current Icas.
3. gm/ID: M1 15–20; M3/M4 and M9/M10 6–8 (noise, matching); cascodes M5–M8 12–18 (headroom). L: M1 1.5–2 × Lmin; current sources 2–4 × Lmin; M5/M6 Lmin–1.5 × Lmin (fp2).
4. A0 from LUT gm/gds of each device with the Rout formula. Short of spec: lengthen the current sources (M3, M9) first.
5. Estimate C_fold from LUT `cgg_w` × W; check `fp2 ≥ 3·GBW`.
6. Cascode bias voltages: set each cascode gate so the device below has `|VDS| = Vdsat + 100 mV`. Generate with a low-voltage cascode bias (wide-swing) branch, never with a fixed ideal source in the final design.
7. Fully differential: add CMFB (below).

**Low supply (VDD < ~4 × VT):** the gm/ID values of step 3 leave no output range (the tool prints `EMPTY`). Use gm/ID 14–20 for sources and cascodes and `--src-margin 0.06`–`0.1`; the noise factor (1 + gm3/gm1 + gm9/gm1) then rises to 2.5–3.7. The input CM range and the output range may not overlap: a unity-gain buffer cannot be the bench. Close the loop through a DC source in the feedback wire (testbench recipes of `virtuoso-design-sim`) and sweep that source to plot gain against output voltage (tuning order step 1). Cascode gate bias: add about 0.25 × the cascode's source-to-bulk voltage to the table's VGS, and size the bias diode with `analog_calc.py lut --vgs`.

## CMFB (fully differential output)

| Method | Use when | Cost |
|---|---|---|
| Resistive averaging (two R from outputs to sense node) + error amp | continuous-time, moderate gain | R loads the output (gain ↓); use R ≫ Rout, or add Cs in parallel |
| Source-follower sensing + error amp | continuous-time, need no resistive load | headroom (VGS shift), swing ↓ |
| Switched-capacitor CMFB | switched-capacitor circuits with clocks available | needs clocks, charge injection |

Rules: the CM loop must be stable (PM ≥ 60°) on its own, its bandwidth ≥ the differential loop's bandwidth is a good start, and the controlled device (usually part of M3/M4 or M9/M10 current) should take only a fraction (25–50%) of the branch current so the CM loop has range at all corners. Verify output CM within ±50 mV of target at all corners.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | L ↑ (W/L kept) | Current ↑ | Stop when |
|---|---|---|---|---|---|
| M1/M2 input pair | gm1 → GBW, noise | gm1 ↑; Cdb1/Cgd1 ↑ at the folding node (fp2 ↓ slightly); input C ↑ | offset ↓, input C ↑↑ | gm1 ↑, SR ↑ (if I3 follows) | gm/ID 14–20 |
| M3/M4 top sources (carry I1 + Icas) | largest extra noise and offset source (gm3/gm1); Vdsat3 → top swing; Cdb3 → fp2 | Vdsat3 ↓ (swing ↑) but gm3 ↑ (noise ↑, offset ↑) and Cdb3/Cgd3 ↑ (fp2 ↓) | rout ↑ (small gain help, it is cascoded); area/C ↑ | more Icas → SR, but noise ↑ | gm/ID 6–8; `VDS3 − Vdsat3 ≥ 50 mV` at slow/hot |
| M5/M6 PMOS cascodes | gm5 → fp2 = gm5/(2π·C_fold); gain boost gm5·ro5; Vdsat5 → top swing | gm5 ↑ and Cgs5 ↑ together: fp2 rises only while Cgs5 < other C_fold; then fp2 ≈ fT of M5 | fT ↓↓ → fp2 ↓: keep L ≤ 1.5 × Lmin | fp2 ↑ (gm5 ↑ at same C) | `Cgs5 ≈ 0.5·C_fold`; gm/ID 10–14 |
| M7/M8 NMOS cascodes | bottom output impedance (gm7·ro7·ro9); Vdsat7 → bottom swing | Vdsat7 ↓ (swing ↑); output C ↑ (GBW ↓ slightly) | gain ↑ slightly | — | saturated at min output |
| M9/M10 bottom sources / mirror | gds9 (× cascode gain) → A0; gm9 → noise; mirror pole (single-ended) | Vdsat9 ↓ (swing ↑), gm9 ↑ (noise ↑) | **A0 ↑, matching ↑, no effect on fp2** → first choice for more gain | — | gm/ID 6–8 |
| M0 tail | I0 → gm1, SR | scale with its diode | CMRR ↑ | GBW ↑, SR ↑ | keep `I3 ≥ I0/2 + 0.2·I0` |
| Cascode gate biases (Vcasn, Vcasp) | which device runs out of headroom first | — | — | — | each source device has `VDS = Vdsat + 50…100 mV` |

**Tuning order**
1. Currents, then cascode biases: sweep the output DC voltage and plot the small-signal gain vs output voltage. The gain must be flat over the specified swing; a roll-off at the top means M3/M5 leave saturation (raise Vcasp headroom or widen them), at the bottom M7/M9.
2. GBW: gm1.
3. PM: fp2 — shorten/narrow M5, reduce W of M3 (Cdb3), keep M1 drains compact.
4. Gain: L of M9/M10, then L of M3/M4, then gain boosting.
5. Noise: gm3, gm9 down (narrower at the same current → Vdsat ↑ → re-check swing).
6. SR: Icas ≥ 0.2·I1 during slewing at every corner.
7. CMFB loop PM (fully differential).

**Recipes**
- More swing at the same gain: widen all four stack devices on the limiting side by the same factor (Vdsat ↓ ∝ 1/√k); re-check fp2 (top side) and noise.
- More gain without losing speed: lengthen M9/M10 only (they are not on the folding node).
- PM low and M5 already minimum L: lower gm1 (narrower M1, less GBW) or add current in the cascode branch (gm5 ↑ at the same C_fold).
- Noise down at fixed swing: raise gm1 (more input current) instead of starving M3/M9 of headroom.
- Slewing rings or sticks: Icas too small → raise I3 (not I0).

## Testbench and measurements

- Differential `stb`: analogLib `diffstbprobe` in the feedback paths lets stb measure the differential-mode and common-mode loops separately (see `spectre -h stb` for the cm/dm option names on the installed version). Single-ended: `iprobe` in the unity-gain feedback wire.
- AC open loop with DC feedback trick (5T card) → A0, GBW; differential drive `±vin/2`.
- Tran step in the intended feedback configuration → SR, settling; for SC circuits use the actual capacitive feedback network.
- MC offset (classic spectre), noise, CMRR, PSRR.

## Sanity ranges (bench bug if outside)

- A0 < 45 dB → a cascode or source is in triode: read `vds − vdsat` of M3, M5, M7, M9.
- Output CM drifts to a rail (fully differential) → CMFB missing, wrong polarity (positive feedback), or out of range.
- PM worse than the fp2 estimate by > 15° → large extra capacitance at the folding node (check Cdb3 with wide M3).

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| A0 low | which device in triode at the output DC; gm/gds of M3, M9 | L of current sources ↑; fix cascode bias | fp2 ↓ (if M3 gets wider) |
| PM low | fp2 = gm5/C_fold; non-dominant poles at cascode nodes | M5 gm/ID ↓ or L5 ↓; reduce W of M3 (lower Cdb3) | headroom, gain |
| Slow settling, one direction | Icas starving (ID3 < I0 during slew) | ID3 ↑ (Icas ↑) | power ↑ |
| Swing too small | sum of Vdsat in each stack | cascode gm/ID ↑ (lower Vdsat) | area, speed |
| Noise high | gm3/gm1, gm9/gm1 | M3, M9 gm/ID ↓ | headroom ↑ |
| CM loop rings | CM loop PM | CMFB amp bandwidth ↓ or add compensation cap on the CM control node | CM settling slower |

## Trade-offs

Gain vs swing (each cascode costs a Vdsat); PM vs power (fp2 needs small C_fold → narrow folding devices → higher Vdsat); noise vs headroom (low gm/ID current sources). Compared with the two-stage Miller: better speed/stability, worse swing, ~same power.

## Worked example (procedure only)

CL = 2 pF, GBW 100 MHz → gm1 = 2π·120 MHz·2 pF = 1.51 mS; gm/ID1 = 16 → ID1 = 94 µA, I0 = 188 µA, ID3 = 188 µA (Icas = 94 µA). Require fp2 ≥ 360 MHz: with gm5 = 94 µA × 14 = 1.32 mS → C_fold ≤ 1.32 mS/(2π·360 MHz) = 0.58 pF; read Cgs5 + Cdb1 + Cdb3 from the LUT; if larger, reduce W3 (lower gm/ID3 means smaller W) or shorten L5.
