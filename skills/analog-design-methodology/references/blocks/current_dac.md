# Block card: current DAC with differential (P/N) outputs — DFE tap weights, dLev / eye-height threshold (SS-LMS), offset cancellation, Vref

Devices: array of **unit current sources** (NMOS sinks or PMOS sources; long L, low gm/ID), optional **cascodes**, **switches** that route each unit; thermometer-coded MSB units + binary-weighted LSB units; bias mirror from the reference current. Output styles:

- **Steered (bipolar) DAC:** every unit is always on and is steered to OUTP or OUTN: `I_P − I_N = (2k − N)·I_u`, `I_P + I_N = N·I_u` (constant).
- **Magnitude + sign DAC:** k units on, a sign switch (or the data polarity) chooses the side: `|I_P − I_N| = k·I_u`, total current varies with code.
- **Tail DAC under a data-switched pair (DFE tap):** the DAC is the tail of the tap pair; the previous decision steers the whole tap current to P or N; sign by inverting the data.
- **Threshold (dLev) DAC:** differential reference `Vrefp − Vrefn = dLev` for the error slicers, produced by DAC currents in a **replica of the summer load** (same RD, same common mode).
- **Single-ended Vref DAC:** one output into a resistor (DDR/UCIe) — the same rules with one side only.

## When to use this topology

| Use | Preferred style | Reason |
|---|---|---|
| DFE tap weight h2…hN in the summer | tail DAC under the tap pair; constant-total-current variant if the output CM must not move | the tap must switch at data rate; the DAC itself is static |
| DFE h1 as a static ±h1 threshold (loop-unrolled) | steered bipolar DAC into the summer copy or the slicer's second input pair | static, bipolar, CM-neutral |
| **dLev (eye-height) threshold for SS-LMS adaptation and baud-rate CDR** | DAC into a replica load → differential Vref for the error slicer | dLev then tracks RD, bias and CM of the real summer over PVT |
| Offset cancellation at VGA / summer / slicer | steered bipolar DAC (small range, fine LSB) | bipolar with constant CM |
| Fast single-ended Vref | current into a resistor; see `references/serdes/single_ended_rx.md` | agility |
| Static reference with no speed need | resistor-string DAC instead | no headroom or matching issue, inherently monotonic |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Resolution | taps 4–8 bit; level (dLev) and offset DACs 4–8 bit: set by range / LSB from the link budget |
| LSB (at the summer output) | ≤ 1–2 % of h0, and ≤ σ_noise at the slicer (SS-LMS dithers by ±1 LSB around its target) |
| Range | tap: max expected h_k + 30 %; dLev: 0.3–1.2 × nominal h0; offset: ±3σ of the offset it cancels |
| DNL / INL | **monotonic is mandatory** for SS-LMS and any search loop; DNL < 0.5 LSB, INL < 1 LSB (3σ) |
| P/N balance | common-mode shift over codes ≤ 10–30 mV, or zero by construction (steered DAC) |
| Output compliance | sources saturated at the lowest (NMOS sink) or highest (PMOS source) output voltage incl. signal swing |
| Noise | DAC noise current × RD below the load-resistor noise |
| Settling after a code change | within the adaptation update period; no glitch larger than a few LSB on the signal path |

## Key equations

- Matching: `σ_u = σ(I)/I` of one LSB unit `= (gm/ID)·AVT/√(2·W·L)`; `σ(INL) ≈ ½·√(2^B)·σ_u` LSB; worst `σ(DNL) = √(2^(b+1) − 1)·σ_u` at a thermometer step over b binary bits (`√(2^B − 1)·σ_u` for a fully binary DAC). `python <skill>/scripts/analog_calc.py dac --bits <B> --thermo <t> --gmid <g> --avt <AVT> --ilsb <I> --r <RD> [--steered]`.
- Differential output into loads RD: steered `V_diff = (2k − N)·I_u·RD` (LSB = 2·I_u·RD); magnitude `V_diff = ±k·I_u·RD`.
- Common mode: steered → `ΔV_CM = N·I_u·RD/2`, constant. Magnitude or tail DAC → `ΔV_CM = k·I_u·RD/2`, moves with code. Fix: add a complementary "fill" current `(N − k)·I_u/2` on each side, or use the steered style.
- Finite output resistance: the two outputs sit at different voltages, so a source with output resistance r_o delivers a code-dependent error → INL. Need `r_o·(unit) ≫ 2^B·RD`; cascode when the headroom allows.
- Compliance: `V_out,min = V_CM − swing/2 − tap drops ≥ Vdsat,source (+ Vdsat,cascode) + V_switch + margin`.
- Noise: `i_n² = 4kTγ·gm_total` with `gm_total = (gm/ID)·I_total`. Under a fully switched pair (tap, steered unit) **all of it goes to one side → it is differential noise**, not common mode. Voltage noise vs the load resistor: ratio ≈ `γ·(gm/ID)·I_total·RD` → low gm/ID and no more static current than the range needs.
- SS-LMS: `dLev ← dLev + µ·sign(e)` on the bits where d = +1, with `e = sign(y − dLev)`: it settles where half of the "1" samples lie above the threshold (the mean eye level) and dithers ±1 LSB. Taps: `h_k ← h_k + µ·sign(e)·d[n−k]`. A non-monotonic code step can trap the loop; a too-large LSB shows up directly as residual ISI or eye-height error.
- Kickback on a threshold node from the clocked slicer: `ΔV ≈ Q_kick/C_node`, recovering with `τ = RD_replica·C_node`.

## Sizing procedure

1. Range and LSB from the link budget (h0, taps from `serdes_calc.py eye`, offsets from MC) → bits.
2. Style from the table above; decide whether the common mode may move with the code.
3. Polarity of the sources from the output node voltage: summer outputs near VDD → **NMOS sinks** (most headroom); nodes near ground → PMOS sources.
4. `I_LSB = LSB/(RD)` (magnitude) or `LSB/(2·RD)` (steered); total current = (2^B − 1)·I_LSB.
5. Segmentation: thermometer for the top few bits (typically 2–5; monotonic steps where the loop works), binary below. Run `analog_calc.py dac` → σ_u, unit W·L, worst DNL, monotonic check.
6. Unit source: gm/ID 5–8, L 4–10 × Lmin, W·L from step 5; realize binary weights with **multiples of the same unit** (and series-stacked units for sub-LSB), never with scaled W.
7. Cascode if `r_o` is short and headroom allows; switch devices sized small, driven with reduced swing so they stay saturated (act as cascodes) for static DACs.
8. Compliance check at the worst corner (fast/hot for Vdsat, lowest output voltage with all taps on).
9. Threshold DAC: replica load with the same RD type and the same CM current as the summer; decap between Vrefp and Vrefn and from each to the summer's supply rail; add a slow RC to filter DAC noise (adaptation is slow).
10. Layout plan: common-centroid or randomized-walk placement of thermometer units; dummy units at the edges; P and N output routing symmetric.

## Device-by-device tuning

| Device | Mainly sets | Larger | Side effect | Stop when |
|---|---|---|---|---|
| Unit current source (voltage-defined by the bias diode) | matching (DNL/INL), noise, compliance (Vdsat), output C | W·L ↑ (W/L kept): σ_u ↓ ∝ 1/√(WL) | drain C ↑ on the source/cascode node (slower settling, lower HF output impedance); area × 2^B | σ(DNL), σ(INL) from `dcmatch`/MC meet spec |
| Unit source gm/ID | noise current, matching of current (σ_I/I ∝ gm/ID), Vdsat | lower gm/ID (longer or narrower): matching ↑, noise ↓ | Vdsat ↑ → compliance ↓ | Vdsat fits the headroom ladder at fast/hot |
| Cascode device | output resistance → INL from the P/N voltage difference; shields the source from the output swing | wider: Vdsat,cas ↓ (compliance ↑) | output C ↑ | INL no longer changes when the output CM is swept ±100 mV |
| Steering / enable switches | routing of each unit; charge injection and feedthrough on code change | Ron ↓ | glitch ↑, C ↑ | switch drop ≤ 20–30 mV; for static DACs keep them minimum size |
| Sign switch (magnitude DAC) | polarity | — | zero-crossing discontinuity: +1 LSB and −1 LSB codes use different paths → offset between halves | step across zero within 1 LSB (check) |
| Bias diode and its filter | absolute LSB, noise on all units (correlated → gain noise, not DNL) | filter RC ↑: noise ↓ | start-up/settling slower | — |
| Replica load of a threshold DAC | tracking of dLev with the real summer | must equal the summer's RD type/value ratio and CM | static current of the replica | dLev code that matches a given summer amplitude is constant (±1 LSB) over corners |
| Decap on threshold nodes | kickback ripple, noise filtering | ripple ↓ | slower response to code changes (fine: adaptation is slow) | ripple ≤ ¼ LSB at the sampling instant |
| Fill / dummy currents | constant CM in magnitude-style DACs | CM constant | static power | CM shift over codes within budget |

**Tuning order**
1. Range, LSB, style, polarity (headroom).
2. Unit gm/ID from the compliance budget; unit W·L from matching.
3. Segmentation until the worst-code DNL is monotonic at 3σ.
4. Output resistance (INL vs output CM) → cascode or longer L.
5. CM behaviour over codes; P/N symmetry (differential INL should be odd-symmetric around mid-code).
6. Noise against the load noise; filter the bias.
7. Dynamic: code-step glitch and settling; kickback for threshold nodes.

**Recipes**
- Non-monotonic step at a binary major carry: move one more bit into the thermometer section rather than enlarging every unit (area × 4 for half the σ).
- INL bows with code and changes sign when P and N are swapped: finite output resistance with unequal output voltages → cascode, or lengthen L.
- INL bows the same way on both sides: IR drop along the unit-source ground/supply line or a gradient → wider source rail, common-centroid placement.
- Summer CM moves when the taps adapt: tail/magnitude DAC → add fill currents or use PMOS and NMOS complementary DACs so the net CM current is constant.
- DAC adds visible noise at the slicer: lower gm/ID, reduce the full-scale range to what is needed (noise ∝ total current), split a wide-range DAC into coarse (rarely used, can be switched off) + fine.
- SS-LMS dLev hunts by several LSB: LSB too small compared with noise is fine; hunting usually means kickback ripple or a slow threshold node being updated too fast → more decap or lower µ.
- Glitch on the data path when a tap code changes: change by ±1 thermometer unit per update and synchronize the update to the data clock away from the sampling instant.
- Discontinuity at zero in a sign-magnitude DAC: add a half-LSB offset unit or switch to the steered style.

## Testbench and measurements

| Metric | How |
|---|---|
| Static transfer | DC sweep of all codes into the real load (or replica): `VDC("/outp") - VDC("/outn")` and the CM `(VDC("/outp") + VDC("/outn"))/2` vs code → CSV → `analog_calc.py dnl dac.csv --unit V` |
| Corners | TT, FF/hot (Vdsat, compliance), SS/cold, resistor min/max; supply ±10 % |
| Mismatch | Spectre `dcmatch` at a few codes (mid-scale, major carries) → dominant units; Monte Carlo (classic spectre) of the code sweep → σ(DNL), σ(INL), monotonic yield |
| Compliance / output resistance | sweep the output CM ±100–200 mV at min, mid and max code → change of the differential output |
| P/N symmetry | compare code k and its mirror code: `V_diff(k) + V_diff(N−k)` ≈ 0 |
| Noise | `noise` analysis at the summer output with the DAC at zero, mid and full code; integrated to ~baud |
| PSRR | AC on the DAC bias supply → differential output and CM |
| Dynamic | transient ±1 LSB steps and a major-carry step: glitch area on V_diff and on CM; settling time |
| Threshold node | clocked error slicer connected: ripple on `Vrefp − Vrefn` at the sampling instants |
| Loop check | behavioural SS-LMS model using the simulated code→voltage table (with its DNL) and noise → convergence and dither |

## Sanity ranges (bench bug if outside)

- Differential output not zero at mid-code of a steered DAC (beyond mismatch) → unequal loads or an always-on unit wired to one side.
- LSB differs from `I_u·RD` (or `2·I_u·RD`) by > 15 % → sources in triode (compliance) or the load is not the assumed RD.
- MC σ(DNL) far below the `dac` estimate → mismatch statistics not enabled.
- CM constant over codes in a magnitude-style DAC → the "off" units are not really off (leakage path) or the bench has an ideal CM clamp.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| DNL/INL too large (random) | `dcmatch` contributors | unit W·L ↑, gm/ID ↓, more thermometer bits | area, headroom |
| INL systematic | output resistance, IR drop, gradient | cascode, wider rails, placement | headroom, area |
| Range short at one corner | compliance of the sources | lower Vdsat (wider), remove cascode, opposite polarity | PSRR, matching |
| Adaptation stalls at a code | non-monotonic step | segmentation | decoder size |
| Eye-height estimate differs between lanes/corners | dLev DAC does not track the summer | replica load and bias | static power |
| Tap effective value depends on data pattern | tail-node settling of the tap pair | smaller tail-node C, cascode close to the pair | — |

## Trade-offs

Matching and noise (large, low-gm/ID units) vs compliance voltage and area; constant common mode (steered or fill currents) vs static power; cascodes (output resistance, PSRR) vs headroom; resolution vs decoder/area — put resolution only where the loop dithers.

## Worked example (hypothetical: tap DAC, 8 bit, summer load RD = 200 Ω)

Steered bipolar, 3 thermometer + 5 binary bits, I_LSB = 2.5 µA, invented AVT = 2 mV·µm: `dac --bits 8 --thermo 3 --inl 0.5 --gmid 6 --avt 2 --l 1 --ilsb 2.5u --r 200 --steered` → σ_u ≤ 2.08 %, worst σ(DNL) 0.165 LSB (3σ = 0.50 LSB, monotonic), unit W·L = 0.166 µm² (tiny: matching is easy at this resolution — headroom and noise will set the size), LSB 1 mV, range ±127.5 mV, constant CM drop 63.75 mV, static 637.5 µA. Fully binary magnitude version (`--thermo 0 --ilsb 5u`, no `--steered`): 3σ DNL = 1.00 LSB (borderline monotonic) and the CM moves 0–127.5 mV with code → not acceptable for SS-LMS without more thermometer bits and fill currents.
