# Block card: 5-transistor OTA (differential pair + current-mirror load)

Devices: M1/M2 input pair, M3/M4 mirror load (M3 diode-connected), M5 tail source, plus a bias mirror M6 (diode) feeding M5. NMOS-input version shown; for a PMOS-input version swap types.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| A0 ≤ ~35 dB is enough (unity-gain buffer, low-accuracy comparator pre-amp, bias loops) | A0 > 40 dB → folded cascode or two-stage Miller |
| Single-ended output into a capacitive load | Fully differential output needed → differential pair with CMFB (see folded-cascode card) |
| Lowest power and simplest compensation (single dominant pole) | Large output swing needed (swing is limited to ~VDD − 2 Vdsat − Vgs) |

## Typical specs and limits

| Metric | Typical range | Comment |
|---|---|---|
| A0 | 20–35 dB | = gm1/(gds2+gds4); grows with L |
| GBW | up to ~fT/10 of the input device | |
| PM | 70–90° | only the mirror pole/zero doublet erodes it |
| SR | Itail/CL | |
| Input CM range | VSS + VGS1 + Vdsat5  …  VDD − |VGS3| + VTH1 | |
| Output swing | Vdsat5 + Vdsat1 + margin  …  VDD − |Vdsat4| | |

## Key equations

- `gm1 = 2π·GBW·CL`, `ID1 = Itail/2 = gm1/(gm/ID)1`
- `A0 = gm1/(gds2+gds4) = (gm/ID)1 / ((gm/ID)1/(gm/gds)1 + (gm/ID)4/(gm/gds)4)`
- Output pole `p1 = (gds2+gds4)/(2π·CL)`; GBW = A0·p1
- Mirror pole `fp ≈ gm3/(2π·(Cgs3+Cgs4+Cdb1+Cdb3)) ≈ fT,3/2`, with a zero at `2·fp` → `PM ≈ 90° − atan(GBW/fp) + atan(GBW/2fp)`
- `SR = Itail/CL`
- Input-referred thermal noise `vn² ≈ (8kTγ/gm1)·(1 + gm3/gm1)` per Hz
- Random offset `σVos² = σVT1² + (gm3/gm1)²·σVT3²` → [references/foundations/matching_layout.md](../foundations/matching_layout.md)

## Sizing procedure

1. From spec: GBW, CL → `python <skill>/scripts/analog_calc.py ota5t --gbw <GBW> --cl <CL> --gmid-in 15 --gmid-load 8 --vdd <VDD>`. Design GBW is 1.2 × target (default `--gbw-margin 1.2`).
   With PDK tables ([references/foundations/gmid_cheatsheet.md](../foundations/gmid_cheatsheet.md), Path A) one command does steps 2–4 and 7: add `--lut-in <nmos_lut.csv>:<L> --lut-load <pmos_lut.csv>:<L> --lut-tail <nmos_lut.csv>:<L> --gmid-tail <g> --vcm <VCM>` (`--input-type p` for a PMOS pair). It prints W, gm/gds, |VGS|, Vdsat and fT of every device, A0, the mirror pole, and a headroom table. Any `SHORT` line or an input CM range narrower than 100 mV: change gm/ID or the input type first; do not simulate that sizing.
2. Choose L for M1/M2 and M3/M4 (start 2 × Lmin). Look up `gm/gds` for both at their gm/ID, re-run with `--gmgds-in` and `--gmgds-load`. If predicted A0 < spec + 2 dB: increase L of the device with the lower gm/gds and repeat. If A0 is still short at 4 × Lmin: change topology.
3. Look up `ft` of M3 at its gm/ID and L, pass `--ft-load`. Require mirror pole ≥ 3 × GBW. If not: shorten L3/L4 or lower their gm/ID.
4. Widths from the LUT: `analog_calc.py lut --table <pmos/nmos>.csv --l <L> --gm-id <g> --gm <gm>` (or EKV path in the gm/ID cheat sheet).
5. Tail M5: ID5 = Itail, gm/ID 6–10, L 2–4 × Lmin. Bias mirror M6 = M5 unit device, ratio by finger count.
6. Offset: compute σVos with `analog_calc.py pelgrom`; if 3σ > 0.9 × limit, increase input-pair W·L first (it dominates), then lower gm/ID of the load.
7. Check headroom at both ends of the input CM range and output swing (gm/ID cheat sheet, checks).
8. Write the device table and predicted metrics into design_state.md.

## Device-by-device tuning

W ↑ means wider at the same current and L unless noted (see `references/foundations/sizing_tuning_rules.md`, Rule 0).

| Device | Mainly sets | W ↑ | L ↑ (W/L kept) | Current ↑ | Stop when |
|---|---|---|---|---|---|
| M1/M2 input pair (current-defined) | gm1 → GBW, noise, offset; gds2 → A0 | gm ↑ (GBW ↑, noise ↓), VGS1 ↓ (input CM can go lower), Cgs ↑ (input C); no more gm beyond gm/ID ≈ 20–22 | gds2 ↓ → A0 ↑; offset ↓; input C ↑↑; mirror pole unaffected | via M5: gm ↑, GBW ↑ | gm/ID 12–20; `VDS1 − Vdsat1 ≥ 50 mV` at max input CM |
| M3/M4 mirror load (current-defined) | gds4 → A0; mirror pole; noise and offset through gm3/gm1; top of output swing (Vdsat4); upper input CM limit (VGS3) | Vdsat4 ↓ (swing ↑), VGS3 ↓ (input CM max ↑); but gm3 ↑ → noise ↑, offset ↑; mirror-node C ↑ → mirror pole ↓ | gds4 ↓ → A0 ↑; matching ↑; mirror-node C ↑↑ → mirror pole ↓↓ → PM ↓ | — (set by M5) | gm/ID 6–10; mirror pole ≥ 3 × GBW |
| M5 tail (voltage-defined by M6) | Itail → gm1, SR, power; rout5 → CMRR, PSRR; Vdsat5 → lower input CM limit | **Itail ↑ ∝ W** unless M6 scales too. Scale M5 and M6 together to lower Vdsat5 at the same current: input CM min ↓, tail-node C ↑ (CMRR at HF ↓) | rout ↑ → CMRR, PSRR ↑; needs more W for the same Vdsat | GBW ↑ (∝ gm1), SR ↑ ∝ I, power ↑ | M5 saturated at min input CM: `VCM,min − VGS1 ≥ Vdsat5 + 50 mV` |
| M6 bias diode | reference for M5 | same unit device as M5; ratio by count | same L as M5 | — | — |

**Tuning order**
1. Operating point: all five devices saturated at min and max input CM and over the output swing.
2. GBW: Itail and W1 (gm1).
3. A0: compare `gds2` and `gds4` in the OP printout; lengthen the device with the larger gds (M1/M2 first — their extra C is at the input, not on the mirror node).
4. PM: mirror pole (shorter/narrower M3/M4) if PM < 70°.
5. SR: Itail.
6. Offset and noise: M1/M2 area up, M3/M4 gm/ID down.
7. Trim power with `spec_check.py sens`.

**Recipes**
- More SR at the same GBW: `SR/(2π·GBW) = Itail/gm1 = 2/(gm/ID)1` → raise Itail and narrow M1/M2 by the same factor (lower gm/ID).
- Less power at the same GBW: widen M1/M2 toward gm/ID ≈ 20 and reduce Itail; SR falls in proportion, input C rises.
- More gain, PM unchanged: lengthen M1/M2 (W/L kept); lengthen M3/M4 only while the mirror pole stays ≥ 3 × GBW.
- More output swing: widen M4 (and M3) → Vdsat4 ↓; accept more noise/offset (gm3/gm1 ↑) or compensate with larger M1 area.
- Lower offset at the same speed: double M1/M2 fingers **and** Itail stays → gm/ID ↑, GBW ↑ slightly; then reduce Itail to return to the GBW target (saves power too).

## Testbench and measurements

Bench A — open-loop AC (gain, GBW, PM): DUT with inputs at VCM; set the output DC point with a large-L / large-C feedback (e.g. 1 GΩ from out to inn, 1 F from inn to ground with AC on inp only) or use a unity-gain buffer + `stb` with an `iprobe` in the feedback wire (preferred for PM). Load = CL.
Bench B — unity-gain buffer transient: input step of the specified amplitude around VCM → SR, settling.
Bench C — unity-gain buffer DC + Monte Carlo (classic spectre) → offset `Vos = VDC(out) − VDC(in)`.

Outputs (expressions in [references/verification/maestro_expressions.md](../verification/maestro_expressions.md)):

| Metric | How |
|---|---|
| A0 | `value(dB20(VF("/out")) 1)` on bench A, or stb loop gain at low frequency |
| GBW / unity-gain f | `cross(dB20(VF("/out")) 0 1 "falling")` or `gainBwProd(VF("/out"))` |
| PM | `getData("phaseMargin" ?result "stb_margin")` on stb bench; cross-check with `analog_calc.py pm` |
| SR, settling | export VT("/out") → `analog_calc.py step` |
| Idd | `abs(IDC("/VDD_SRC/PLUS"))` |
| Offset | `dcmatch` on the buffer output (3σ and the contribution of each device), then MC on bench C: mean and σ of `VDC("/out") - VDC("/in")` |

Measurement notes (common ways to read a wrong number):
- Slew: a step below about `2/(gm/ID)1` (110 mV at gm/ID 18) never slews. `analog_calc.py step out.csv --t-step <edge> --t-end <before the next edge> --gbw <unity-gain frequency>` prints "linear settling" or "slew-limited". Both step levels must stay inside the input CM range of the buffer; otherwise the edge shows headroom recovery.
- Noise: the thermal formula gives the floor only; with short L the 1/f corner is in the MHz range. `results_to_csv.py noise` (`virtuoso-design-sim`) gives the integrated value and each device's share.
- Offset: `dcmatch` is the random part. This topology also has a systematic offset of a few mV (VDS of M3 ≠ VDS of M4, low A0) = the Monte Carlo mean. Spec on `|mean| + 3σ`.

## Sanity ranges (bench bug if outside)

- A0 > 45 dB from a simple 5T OTA → output is not loaded as intended or the DC point is wrong (devices in weak inversion with huge ro, or output stuck at a rail).
- GBW differs from `gm1/(2π·CL)` by > 2× → CL missing/wrong, or gm1 not as designed (read OP).
- ID of M1 ≠ Itail/2 by > 10 % → systematic imbalance: output not at the mirror voltage (check output DC).
- Output DC at a rail in open-loop bench → expected (high gain); use the feedback bench instead.
- PM negative, or PM = (expected value − 180°) → the expression, not the circuit: read `stb_margin` (see the Maestro expressions file).
- Offset 3σ exactly 0 from `dcmatch` or Monte Carlo → the model section has no mismatch statistics: `INVALID`, not a perfect amplifier.
- Unity-gain buffer output differs from the input by more than (VDD/2)/A0 → M1/M2 or M3/M4 see different VDS (systematic offset); expected for a 5T OTA at low supply, add it to the offset budget.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| A0 low | gm/gds of M2 and M4 in OP; is M2/M4 in saturation at the output DC level? | L of the lower-gm/gds device ↑ | mirror pole ↓, area ↑ |
| GBW low | gm1 in OP vs hand; actual load C (+ parasitics) | Itail ↑ or gm/ID1 ↑ | power ↑ / input cap ↑ |
| PM low (< 70°) | mirror pole location: read gm3 and node cap | L3/L4 ↓, gm/ID3 ↓ | gain ↓ / offset ↑ |
| SR low | Itail vs SR·CL | Itail ↑ | power ↑ |
| Offset high | which device leads the `dcmatch` contribution list | that device: W·L ↑ with W/L kept (the load when it leads, else the input pair); load gm/ID ↓ | input cap ↑ / mirror pole ↓ / headroom ↓ |
| Input CM range too small | VGS1, Vdsat5, VGS3 | gm/ID1 ↑ (lower VGS), Vdsat5 ↓ (scale M5 and M6 together) | area ↑ |
| Passes at typical, A0 and GBW collapse at slow/hot/low-VDD | M1 or M5 leaves saturation: input CM window (headroom table) narrower than about 100 mV | other input type, or lower-VT devices, or a higher supply: sizing cannot fix it | topology change |

## Trade-offs

Gain vs speed through L; offset vs input capacitance through area; GBW/SR vs power through Itail. Gain is set almost only by L and gm/ID — current does not raise A0.

## Worked example (hypothetical LUT values; shows the procedure, not a PDK result)

Spec: VDD 1.8 V, CL 1 pF, GBW ≥ 50 MHz, A0 ≥ 30 dB, PM ≥ 60°, 3σ offset ≤ 5 mV, Idd ≤ 80 µA.
LUT (invented): NMOS gm/ID 15 → L 0.36 µm: id_w 3.0 µA/µm, gm/gds 40; L 0.72 µm: id_w 1.4, gm/gds 70. PMOS gm/ID 8 → L 0.36: gm/gds 30, fT 1.2 GHz; L 0.72: id_w 1.5, gm/gds 55, fT 0.35 GHz. AVT = 5 mV·µm.

1. `ota5t --gbw 50M --cl 1p --gmid-in 15 --gmid-load 8 --gmgds-in 40 --gmgds-load 30 --vdd 1.8` → gm1 = 377 µS, ID = 25.1 µA/side, Itail = 50.3 µA, SR = 50 V/µs, **A0 = 27.4 dB < 30** → step 2 says lengthen L.
2. L = 0.72 µm for both: `--gmgds-in 70 --gmgds-load 55` → **A0 = 32.4 dB** (2.4 dB margin, target 2 dB ✓).
3. `--ft-load 0.35G` → mirror pole 175 MHz = 3.5 × GBW ✓ → PM ≈ 90 − atan(1/3.5) + atan(1/7) ≈ 82°.
4. Widths: M1/M2 = 25.1/1.4 = 18 µm; M3/M4 = 25.1/1.5 = 16.8 µm; M5 (NMOS, gm/ID 8, assumed 4 µA/µm) = 12.6 µm.
5. Offset: σVT1 = 5/√(18·0.72) = 1.39 mV, σVT3 = 1.44 mV → 3σVos = 3·√(1.39² + (8/15)²·1.44²) = **4.8 mV: passes but THIN** (target margin 0.5 mV). Fix: double input-pair fingers (W 36 µm); gm/ID1 rises to ≈ 18 at the same current → 3σVos ≈ 3.5 mV ✓. GBW rises ≈ 18/15 → check OVER after simulation; if GBW margin > 3 × 10 %, lower Itail.
6. Idd ≈ 50.3 µA tail + bias branch (e.g. 10 µA) = 60 µA ≤ 80 µA ✓.
7. Simulate (S4–S7). Compare: OP ID1 ≈ 25 µA (±30 %), A0 ≈ 32 dB, GBW ≈ 60 MHz. Then corners, MC, `spec_check.py`.
