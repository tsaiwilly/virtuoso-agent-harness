# Block card: two-stage Miller-compensated op-amp

Devices (NMOS-input version): M1/M2 input pair, M3/M4 PMOS mirror load, M5 tail, M6 PMOS common-source second stage, M7 NMOS current-sink load of M6, Cc Miller capacitor from first-stage output (gate of M6) to the output, optional Rz (nulling resistor, or a triode MOS) in series with Cc. Bias mirror M8 feeds M5 and M7.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| A0 50–80 dB with a single-ended output | very high GBW with large CL (> ~100 MHz): two-stage PM costs too much power → folded cascode |
| Large output swing (rail-to-rail minus 2 Vdsat) | load is resistive and small → add an output buffer stage |
| Moderate power, CL from ~1 pF to tens of pF | fully differential → two-stage with CMFB on each stage (harder) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| A0 | 55–80 dB = A1·A2 |
| GBW | gm1/(2π·Cc), up to ~1/3 of p2 |
| PM | 60–75° with Cc ≈ 0.22–0.5·CL and Rz |
| SR | min(I5/Cc, (I7 − I5)/CL) |
| Output swing | Vdsat7 … VDD − Vdsat6 |

## Key equations

- `GBW = gm1/(2π·Cc)`
- `p2 ≈ gm6/(2π·CL)` (with Cc ≫ C1); RHP zero `z = gm6/(2π·Cc)` (without Rz)
- With Rz = 1/gm6 the zero moves to infinity; with `Rz = (1/gm6)·(1 + CL/Cc)` it lands on p2 (cancels it, sensitive to corners)
- Rule set for PM ≈ 60°: `Cc ≥ 0.22·CL`, `p2 ≥ 2.2·GBW`, `z ≥ 10·GBW` ⇒ `gm6 ≥ 10·gm1`
- `PM ≈ 90° − atan(GBW/p2) − atan(GBW/z)`; the mirror pole of M3/M4 subtracts a few more degrees
- `A1 = gm1/(gds2+gds4)`, `A2 = gm6/(gds6+gds7)`
- `SR_internal = I5/Cc`, output `SR_out = (I7 − I5)/CL` (negative-going edge)
- Systematic-offset rule: `(W/L)6 / (W/L)4 = 2·I6/I5` (same L for M4 and M6), and `(W/L)7/(W/L)5 = I7/I5`
- Input noise ≈ that of the first stage: `vn² ≈ (8kTγ/gm1)(1 + gm3/gm1)`

## Sizing procedure

1. `python <skill>/scripts/analog_calc.py miller --gbw <GBW> --cl <CL> --sr <SR> --vdd <VDD>` → Cc, I5, I6, gm6, Rz, predicted PM.
   With PDK tables add `--lut-in <csv>:<L> --lut-load <csv>:<L> --lut-2nd <csv>:<L> --lut-tail <csv>:<L> --gmid-tail <g> --vcm <V> [--vout <V>] [--input-type p]` → widths, balance ratio (M6 = N × M4), A0 at each device's own |VDS|, p2 with Cgg6, headroom of every device and the input CM range. Run it at the minimum VDD too. The default gm/ID values suit VDD ≥ 4 × VT; at a low supply use gm/ID 14–22 everywhere and the input type with the wider CM window.
2. Choose L: M1/M2 and M3/M4 2–4 × Lmin (gain, matching); M6 1–2 × Lmin (speed: Cgs6 loads the first stage); M5/M7 2–4 × Lmin.
3. Add gm/gds from the LUT (`--gmgds-in --gmgds-load --gmgds-2nd --gmgds-2nd-load`) → predicted A0. Short of spec: lengthen L of the stage with the lower gain first; recheck PM in simulation (longer L6 adds Cgs6 at node 1).
4. Widths from the LUT at each device's gm/ID and L. Enforce the systematic-offset rule for M6 vs M4 and M7 vs M5 using identical unit devices.
5. Rz: start with Rz = 1/gm6 (a resistor, or a triode PMOS/NMOS biased to track gm6 across corners).
6. Offset (first stage dominates): Pelgrom as in the 5T card.
7. Headroom: first-stage output DC = VDD − |VGS6| must keep M2/M4 saturated; output swing Vdsat7 … VDD − Vdsat6.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | L ↑ (W/L kept) | Current ↑ | Stop when |
|---|---|---|---|---|---|
| M1/M2 input pair | gm1 → GBW = gm1/(2π·Cc), noise, offset | gm1 ↑ → GBW ↑ → **PM ↓** (GBW moves toward p2); input C ↑ | A1 ↑, offset ↓ | (I5) gm1 ↑, SR ↑ | PM target still met |
| M3/M4 mirror load | gds4 → A1; DC level of node 1 (= VDD − VSG3) which is M6's VGS; mirror pole | VSG3 ↓ → **M6's VGS ↓ → I6 wants to drop** → systematic offset unless M6 is re-ratioed | A1 ↑; mirror pole ↓ | — | `(W/L)6/(W/L)4 = 2·I6/I5` still holds |
| M5 tail | I5 → gm1, internal SR = I5/Cc | scale with M8 | CMRR ↑ | GBW ↑ (∝ √ or ∝ I at fixed gm/ID), SR ↑, PM ↓ | — |
| M6 second-stage driver (**voltage-defined**: VGS = first-stage output) | gm6 → p2 = gm6/(2π·CL) and RHP zero; A2; top output swing (Vdsat6) | must come **with M7 current ↑ by the same ratio** (constant current density). Then gm6 ↑ → PM ↑; Cgs6 ↑ loads node 1 (first-stage pole ↓ — fine, it is the dominant pole) but Cgd6 adds to Cc feedforward | A2 ↑; Cgs6 ↑↑ → p2 falls when Cgs6 approaches Cc (p2 ≈ gm6·Cc/(C1·CL + Cc·(C1+CL))) | gm6 ↑ | Cgs6 ≤ ~0.5·Cc |
| M7 output current sink (voltage-defined by M8) | I6; bottom output swing (Vdsat7); gds7 → A2; output SR− = (I7 − I5)/CL | I6 ↑ (re-ratio M6) | A2 ↑ | — | I7 ≥ I5 + SR·CL |
| Cc | GBW ↓, PM ↑, SR ↓ (I5/Cc) | — | — | — | Cc ≥ 0.22·CL; Cc ≥ 2·Cgs6 |
| Rz | zero position | Rz = 1/gm6 removes the RHP zero; Rz > 1/gm6 gives an LHP zero at `1/(2π·Cc·(Rz − 1/gm6))` (phase lead) | implement as a triode MOS whose gate bias tracks M6 so Rz·gm6 stays constant over corners | — | LHP zero ≥ 1.2 × GBW at every corner |

**Tuning order**
1. Balance: with inputs shorted (unity-gain DC), node 1 must sit at `VDD − VSG3` and the output mid-range. If the output is offset, adjust **W6** (or M7 count) until `ID6 = I7` with `VSG6 = VSG3`: this nulls systematic offset.
2. GBW: gm1 and Cc.
3. PM: check `p2/GBW = (gm6/gm1)·(Cc/CL)`; need ≥ 2.2 (60°) → raise gm6 (M6 and M7 together) or Cc; then set Rz.
4. Gain: lengthen the stage with the lower gain (read A1, A2 from OP: gm/gds sums).
5. SR: I5/Cc and (I7 − I5)/CL, both directions.
6. Swing: Vdsat6, Vdsat7.
7. Noise/offset: first stage only (M1 area, M3 gm/ID).
8. Trim: lower I6 until PM = target + 5° at the worst corner and max CL.

**Recipes**
- PM low, power fixed: add Rz = 1/gm6 (+5–6°), then Rz ≈ 1.2–1.5/gm6 for extra lead; or raise Cc and accept lower GBW.
- GBW × k at the same PM: either scale I5 and I6 (gm1, gm6) by k with Cc fixed (power × k), or cut Cc by k and raise gm6 by k (I5 unchanged, SR improves).
- PM fails only at max CL: p2 = gm6/CL → gm6 (I6) is the only real knob; Rz tuned for nominal CL becomes wrong, so prefer more gm6.
- SR × k at the same GBW: I5 × k and narrow M1/M2 (gm1 unchanged); check I7 ≥ I5 + SR·CL.
- Less power: raise gm/ID of M6 to 12–15 (wider, less current) until Cgs6 reaches ~0.5·Cc.
- Ringing only at the fast corner: gm6 and gm1 both rise but Rz (poly) does not track → use the MOS Rz.

## Testbench and measurements

Bench A — `stb` in unity-gain feedback with an `iprobe` in the feedback wire, CL at the output, input at VCM → loop gain, PM, GM, unity-gain frequency.
Bench B — open-loop AC with the large-R / large-C DC feedback trick (see 5T card) → A0, GBW.
Bench C — unity-gain buffer transient, step of the specified size, both directions → SR+, SR−, settling, overshoot (`analog_calc.py step`).
Bench D — PSRR/CMRR (AC on supply / on both inputs), noise analysis, MC offset (classic spectre).
Run benches A and C at min and max CL if CL varies.

## Sanity ranges (bench bug if outside)

- A0 < 40 dB → one stage is not in saturation; check the first-stage output DC (systematic offset rule violated?).
- Output DC at a rail in the open-loop bench without DC feedback → expected; use bench B's DC feedback.
- PM > 85° with Cc = 0.22·CL → GBW is far lower than predicted (gm1 low?) or CL missing.
- Measured GBW > 1.5 × predicted → Cc not connected or the probe breaks the loop.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| PM low | p2 location vs GBW, RHP zero, mirror pole; gm6 in OP | gm6 ↑ (I6 ↑), or Cc ↑, or set Rz = 1/gm6 | power ↑ / GBW ↓, SR ↓ |
| Ringing only at one corner | gm6 and Rz tracking at that corner | Rz implemented as triode MOS tracking gm6 | complexity |
| A0 low | gain of each stage separately (A1, A2 from OP) | L of the low-gain stage ↑ | PM ↓ (parasitics) |
| GBW low | gm1 in OP, Cc value | gm1 ↑ (gm/ID1 or I5) | PM ↓ |
| SR low (one direction) | I5/Cc vs (I7−I5)/CL | I5 ↑ for internal; I7 ↑ for output | power ↑ |
| Output offset large (no mismatch) | M6/M4 and M7/M5 ratios vs rule | fix ratios | none |
| PSRR poor at mid frequency | Cc couples VDD through M6 gate-source | cascode-compensation (Ahuja) or better bias | complexity |
| Noise above the first-stage estimate | device shares (`results_to_csv.py noise`, `virtuoso-design-sim`): bias diode or second stage near the top (mirror ratio × low A1) | bypass capacitor on the bias node; raise A1 | area |
| stb unity-gain frequency below gm1/(2π·Cc) | p2 at 2.2 × GBW puts the crossing at 0.92 × GBW; a tail mirror with less VDS than its diode lowers gm1 | expected: compare with the tool's "unity-gain frequency with p2" | — |
| GBW fails only hot | weak-inversion gm ∝ 1/T at constant current (−25 % at 125 °C) | margin × 1.33 at 27 °C, or PTAT / constant-gm bias | power |

## Trade-offs

PM vs power: raising PM costs gm6 (current) or Cc (GBW, SR). Gain vs PM: longer L adds parasitic poles. Swing vs gain: this topology keeps swing; to raise gain further use cascoded first stage (swing at node 1 is not critical).

## Worked example (hypothetical LUT values; shows the procedure)

Spec: VDD 1.8 V, CL 5 pF, GBW ≥ 10 MHz, A0 ≥ 60 dB, PM ≥ 60°, SR ≥ 10 V/µs.
1. `miller --gbw 10M --cl 5p --sr 10M --vdd 1.8` → Cc = 1.1 pF, I5 = 11.1 µA (GBW- and SR-limited equally), gm6 ≥ 829 µS, I6 = 82.9 µA (gm-limited; SR needs only 61 µA), Rz = 1.2 kΩ, PM ≈ 60° without Rz, 66° with Rz. Power ≈ 169 µW + bias.
2. LUT gm/gds (invented): M1 70, M4 55 (L = 0.72 µm); M6 35 (L = 0.36 µm), M7 60 → A0 = 41.7 × 23.9 = **60.0 dB: zero margin → THIN**.
3. Lengthen M6 to L = 0.72 µm (gm/gds 60): A2 = 33.3 → **A0 = 62.9 dB** ✓. Cost: W6 doubles at the same current → Cgs6 ×4 on node 1 → check PM in simulation; if PM < 60°, use Rz = 1/gm6 (predicted 66°).
4. Simulate S4–S7, then S8: if PM > 80° at all corners, reduce Cc toward 0.22·CL and lower I5.
