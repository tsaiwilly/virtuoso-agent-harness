# Block card: current reference and bias distribution (IREF, mirrors, DC mismatch)

Devices: reference generator — (a) `I = V_bg/R` (op-amp forces the bandgap voltage across a resistor), (b) PTAT `I = UT·ln(N)/R` (from the bandgap core), (c) constant-gm (beta-multiplier: two mirrors + resistor, `gm = 2(1−1/√K)/R`); master mirror with unit current sources; distribution of **currents** to each block; local mirrors (diode + cascoded outputs) inside each block; trim/programmable DAC on the reference; RC filters on mirror gates; power-down switches.

## When to use this topology

| Reference type | Use it for | Why |
|---|---|---|
| `V_bg/R` with the same resistor type as the loads | CML stages, CTLE, VGA, summer, driver swing, current DAC for Vref/taps | `I·R_load` (swing, common mode, tap voltage) becomes independent of resistor process and temperature |
| Constant-gm | stages whose bandwidth/gain depends on gm (gm-C, some amplifiers) | gm tracks 1/R; needs start-up; sensitive to mismatch and body effect |
| PTAT | compensating mobility loss in gm, bandgap core | current rises with temperature |
| Trimmed/absolute (external resistor or calibrated) | termination calibration, absolute swing specs | pin or calibration loop |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Reference accuracy (untrimmed) | ±15–25 % (resistor process) for V/R; ±5 % after trim |
| Mirror output mismatch (1σ) | 0.5–2 % per output |
| Supply sensitivity | < 1–2 %/V with cascodes |
| Output compliance | Vdsat (+ Vdsat,cascode) + 50–100 mV margin |
| Noise | low enough that bias noise is not the block's dominant noise (check each block's noise summary) |

## Key equations

- Mirror current mismatch: `σ(ΔI/I)² = (gm/ID)²·σVT² + σβ²`, `σVT = AVT/√(W·L)`, `σβ = Aβ/√(W·L)` → low gm/ID (5–8) and large W·L.
- Systematic error from VDS mismatch: `ΔI/I ≈ ΔVDS·gds/ID = ΔVDS/(V_A)` → cascode or equalize VDS.
- Ground/supply IR drop between master and slave of a distributed gate **voltage**: `ΔI/I = (gm/ID)·ΔV_gnd` (10 mV at gm/ID = 10 → 10 %). Therefore distribute currents and mirror locally.
- N outputs sharing one diode: the gate line noise is common to all outputs; filtering RC at the gate: corner `1/(2π·R_f·C_gate)`; start-up time ≈ 5·R_f·C_gate.
- Thermal noise of a current source: `i_n² = 4kTγ·gm` → for a given current, lower gm/ID gives lower noise current.
- Constant-gm: `gm = 2·(1 − 1/√K)/R` (square-law, K = device ratio).
- V/R reference into a resistive load: `V_swing = I·R_L = V_bg·(R_L/R_ref)` — a ratio of same-type resistors.

## Sizing procedure

1. List every consumer: required current, accuracy, noise sensitivity, compliance voltage, on/off control → reference type per consumer.
2. Unit current (e.g. 10–20 µA) and unit device: choose gm/ID 5–8 and L 4–10 × Lmin; `W·L` from the mismatch target with `python <skill>/scripts/analog_calc.py pelgrom --avt <AVT> --sigma-mv <σVT target>` where `σVT target = σ(ΔI/I)/(gm/ID)`.
3. Ratios by integer counts of the unit device, same orientation, interdigitated with the diode device; dummies at the ends.
4. Cascode every output that sees a varying voltage (CML tails, DAC outputs); wide-swing cascode bias generated from the same reference.
5. Distribution: one current per block (PMOS source → routed → NMOS diode locally, or the opposite); never route a gate voltage across more than a local cell.
6. Add gate RC filters where the consumer is noise-sensitive (VCO, CTLE, slicer references); add a fast start-up path if the settling is too slow.
7. Power-down: switch that pulls the mirror gate to its rail; check leakage and that no node floats.
8. Programmability: reference current DAC (binary + thermometer) for PVT tuning of swings and bandwidths.

## Device-by-device tuning

| Device | Mainly sets | W ↑ (alone) | L ↑ with W ↑ (W/L kept) | Stop when |
|---|---|---|---|---|
| Mirror unit source (bottom device; voltage-defined by the diode) | current value, matching, noise current, rout | **current ↑ ∝ W** — never resize one unit: change the count | matching ↑ ∝ 1/√(WL), rout ↑, same Vdsat; gate C ↑ ∝ k² (slower start-up, more filtering) | σ(ΔI/I) target met; Vdsat fits the compliance budget |
| Diode-connected reference device | VGS for all slaves | VGS ↓ → all slave currents ↓ | must be the same unit device as the slaves | same L, same finger width, same orientation as slaves |
| Cascode device (current-defined) | rout ↑, shields the source device from the output voltage | Vdsat ↓ → compliance ↑; drain C ↑ at the output | not needed: its matching does not matter (the bottom device sets the current) → keep L short (1–2 × Lmin) | `VDS,source = Vdsat + 50…100 mV` set by the cascode gate bias |
| Cascode bias generator (wide-swing) | VDS of every source device | its diode device is sized W/L ≈ 1/4–1/5 of the cascode ratio to give VGS = VGS,cas + Vdsat | — | source devices saturated at fast/hot (largest Vdsat) and slow/cold (largest VGS) |
| Reference resistor (V/R, constant-gm) | absolute current, its TC | — | wider resistor: matching ↑, parasitic C ↑ | same resistor type and unit as the loads it must track |
| Gate RC filter | bias noise bandwidth, start-up time | — | — | corner frequency ≥ 10 × below the consumer's sensitive band |

**Tuning order**
1. Unit current and Vdsat from the compliance budget of the tightest consumer.
2. Unit W·L from the matching target (`dcmatch` then MC).
3. Cascode devices and their bias from the headroom ladder at fast/hot and slow/cold.
4. Supply sensitivity and noise.
5. Start-up and enable timing with the filters.

**Recipes**
- Better matching but no headroom for lower gm/ID: keep gm/ID, increase W and L together (area × 4 halves σ).
- Current changes with output voltage: the source device is in triode at that corner → raise the cascode gate bias margin or widen the source device (lower Vdsat).
- One consumer needs lower noise: local RC filter on its own mirror gate, not a larger shared device.
- Current drops at the far end of the chip: a gate voltage is being routed → send the current instead and mirror locally.

## Testbench and measurements

| Metric | How |
|---|---|
| Current vs corner, temperature, supply | DC sweeps at every corner: each output current; `ΔI/I` vs VDD (line sensitivity) |
| Compliance | sweep each output voltage → current vs V_out; mark where it drops 1–2 % (`vds − vdsat` readback) |
| **DC mismatch contributors** | Spectre `dcmatch` analysis (classic `spectre` only, never Spectre X): lists each device's contribution to the output variation → shows which device to enlarge |
| Mismatch distribution | Monte Carlo (classic spectre), mismatch only and process+mismatch, ≥ 200 samples: mean, σ of each output and of ratios between outputs |
| Noise | `noise` analysis on the output current (into the real load); integrated over the consumer's band |
| PSRR of the current | AC on the supply → output current |
| Start-up and power-down | transient: supply ramp (fast/slow), enable toggling; settling time with the gate RC filters |
| IR-drop sensitivity | insert a small DC source in the ground of a slave mirror (±10 mV) → ΔI |

Workflow for mismatch: run `dcmatch` first (fast, tells where the variation comes from), resize the top contributors, then confirm with Monte Carlo. Report σ and the sample count; spec usually applies at ±3σ.

## Sanity ranges (bench bug if outside)

- All outputs zero → start-up missing/not triggered (constant-gm and self-biased loops have a zero-current state).
- Output current off by exactly a ratio (2×, 0.5×) → multiplier/finger count wrong.
- MC σ far below the Pelgrom estimate → mismatch models not enabled (wrong model section or `mismatch` variation off).

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| σ(ΔI/I) too large | `dcmatch` top contributors | W·L ↑ of those devices; gm/ID ↓ | area, compliance |
| Current varies with output voltage | rout, cascode in saturation | add/repair cascode, longer L | headroom |
| Current differs between blocks | routed gate voltage, IR drop | distribute current, local mirror | wiring |
| Swing/CM of CML stages varies with process | reference type | use V_bg/R with the load resistor type | — |
| Bias noise visible in block output | gate-line noise | RC filter, lower gm/ID | start-up time, area |
| Slow enable | filter RC | bypass switch during start-up | logic |
| Constant-gm oscillates or mis-starts | loop gain, start-up | compensation cap, robust start-up | area |

## Trade-offs

Matching and noise (low gm/ID, large area) vs compliance voltage (high Vdsat); filtering vs start-up time; number of distributed currents (wiring, static power in diode branches) vs local accuracy.

## Worked example

Unit-source DAC unit current 20 µA, target σ(ΔI/I) = 1 %, gm/ID = 6 → σVT target = 0.01/6 = 1.67 mV. With an invented AVT = 5 mV·µm: `pelgrom --avt 5 --sigma-mv 1.67 --l 1` → W·L = 8.96 µm² → W = 9.0 µm at L = 1 µm. Compliance: Vdsat ≈ 2/6 = 0.33 V + cascode 0.15 V + margin 0.1 V = 0.58 V → check against the summer output common mode; if short, raise gm/ID to 8 (Vdsat 0.25 V) and enlarge W·L by (8/6)² = 1.8× to keep the same matching.
