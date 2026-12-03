# Block card: slicer (sampler) in a SerDes receiver and BER calculation

Devices: clocked regenerative comparator (StrongARM or double-tail latch; CML latch at the highest rates) + SR latch / retiming latch; threshold control (offset DAC or a second input pair driven by a differential Vref); one slicer per function and per clock phase: **data**, **edge** (2× oversampling CDR), **error** (threshold ±dLev for adaptation and baud-rate CDR), and duplicated data slicers for loop-unrolled DFE. Circuit sizing of the latch itself: [references/blocks/comparator_strongarm.md](../blocks/comparator_strongarm.md).

## When to use this topology

| Choice | Use it when | Cost |
|---|---|---|
| StrongARM latch | default up to ~10–16 GBd full-swing clocks; zero static power | kickback to the summer, clock load, offset |
| Double-tail latch | low VDD, need less kickback and separate tuning of integration and regeneration | two clock phases or more clock load |
| CML latch | highest rates with CML clocks | static power, small output swing |
| Threshold by offset DAC inside the slicer (unbalanced branch currents or capacitor banks) | offset cancellation and speculative ±h1 thresholds | DAC parasitics on internal nodes slow the latch |
| Threshold by a second input pair with differential Vref | error slicers (dLev), PAM4 (three thresholds), single-ended links | extra pair adds noise, offset and load |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Input-referred noise σ | 0.5–2 mV rms |
| Offset before calibration (3σ) | 15–40 mV; residual after calibration ≤ 1–2 mV (≤ ½ LSB of the offset DAC) |
| Sensitivity (min half-eye for target BER) | Q·σ + residual offset + hysteresis, e.g. 7·1 mV + 2 mV ≈ 9–10 mV |
| Clk→Q at 10 mV overdrive | ≤ 0.3–0.5 UI (sets the DFE h1 loop) |
| Regeneration τ | ≤ (time available)/28 for metastability BER ≤ 1e-12 including following latches |
| Aperture (sampling) bandwidth | ≥ 1–1.5 × Nyquist |
| Kickback | disturbance at the summer settled before the next sample; ≤ a few mV at the sampling instant |

## Key equations

- Voltage BER: `Q = (eye_height/2 − V_os,residual − V_hyst) / σ_total`, `BER = ½·erfc(Q/√2)` (PAM4: factor 0.75, per sub-eye). `σ_total² = σ_slicer² + σ_summer,VGA,CTLE² + σ_xtalk² (+ σ_Vref²)`.
- Required half-eye for 1e-12: `7.03·σ_total + offsets`; for 1e-15: `7.94·σ_total + offsets`.
- Timing BER (bathtub): sampling offset from the eye center reduces the eye height available; with jitter `TJ = DJ + 2Q·RJ`. Voltage margin and timing margin must both hold at the target BER.
- Metastability: decision time `t_d = t_integ + τ·ln(V_logic/(A_int·V_in))`; probability that the output is still undecided at time T: `P ≈ exp(−(T − t_integ)/τ)` × (small prefactor). Budget T ≥ ~28·τ for 1e-12 (count regeneration in the following latches too).
- Hysteresis: incomplete reset leaves a residue → threshold depends on the previous decision; measure as the trip-point difference after a "1" vs after a "0".
- Kickback: charge injected onto the summer node at the clock edge, `ΔV ≈ Q_kick/C_sum`, decaying with the summer τ.
- Confidence: N error-free bits prove `BER < 3/N` (95 %).
- Offset DAC: range ≥ 3σ of (slicer + upstream) offset referred to the slicer input (+ |h1| if the DAC also sets speculative thresholds); LSB ≤ σ_noise/2.

## Sizing procedure

1. From the link budget: eye height at the slicer and target BER → allowed σ_total and residual offset: `python <skill>/scripts/serdes_calc.py ber --eye-h <V> --sigma <σ> --offset <V> --ber 1e-12`.
2. Split σ_total between front end and slicer (start equal: σ_slicer = σ_total/√2).
3. Size the slicer for noise first (input pair gm/ID 12–18 during integration, internal-node capacitance), then check speed: clk→Q at 10 mV overdrive at the slow corner against the DFE budget ([references/serdes/dfe_summer.md](dfe_summer.md)).
4. Offset: do not size for raw offset (too much capacitance); size for speed/noise and calibrate. Give the DAC the range from step "Offset DAC" above.
5. Count slicers per phase (data/edge/error/speculative) and total their input capacitance and clock load → feed back to the summer τ and clock-buffer power. Remove any slicer not strictly needed.
6. Following latches: SR latch sized for minimum load on the slicer and symmetric loading (asymmetry = offset).
7. Error-slicer threshold (dLev, the eye-height estimate of the SS-LMS loop) and offset trims come from differential P/N current DACs: design them with [references/blocks/current_dac.md](../blocks/current_dac.md); generate dLev in a replica of the summer load so it tracks the signal over PVT.

## Device-by-device tuning

Latch transistor-level tuning (input pair, clocked tail, NMOS/PMOS latch, reset switches): see the tuning table in `references/blocks/comparator_strongarm.md`. SerDes-specific sizing on top of it:

| Element | Mainly sets | Larger | Smaller | Stop when |
|---|---|---|---|---|
| Input pair width | σ_noise and offset vs C on the summer | noise, offset ↓; C_sum ↑ → summer τ ↑ (h1 loop), kickback ↑ | — | σ_slicer ≈ σ_front-end (equal split); beyond that, widening costs more in the summer than it gains |
| Clocked tail width | clk→Q vs noise | faster clk→Q; noise ↑ | noise ↓; clk→Q ↑ | clk→Q at 10 mV overdrive meets the h1 budget at the slow corner — then stop |
| Offset / threshold DAC inside the latch (current or capacitor imbalance on internal nodes) | range and LSB; parasitic C on internal nodes (slows integration, helps noise slightly) | range ↑, speed ↓ | — | range ≥ 3σ offset (+ h1 for speculative slicers); prefer a second input pair fed by a slow Vref DAC when the range is large |
| Second (Vref) input pair | threshold shift = (gm,ref/gm,in)·ΔVref | ratio ↑ → range ↑, noise and offset of this pair count more | — | ratio 1/4–1/2 for offset trim; 1 for error slicers needing ±dLev |
| SR latch / retiming latch | load on the regeneration nodes; hold of the decision | — | minimum, symmetric | adds to metastability resolution: include its τ in the budget |
| Clock buffer driving the slicers | edge rate at the tail gate → aperture and jitter-to-noise | sharper edge: smaller aperture, better noise-to-jitter; power ↑ | — | clock rise ≤ 0.15–0.2 UI at the slicer |
| Number of slicers per phase | C_sum and clock load | — | share the error slicer between phases (time-multiplexed adaptation) | every slicer is justified in design_state.md |

**Tuning order**
1. Slicer count per phase.
2. Noise split with the front end → input pair width.
3. Tail for clk→Q at the slow corner.
4. Threshold/offset control method and range.
5. Per-phase mismatch (MC) and calibration plan.

**Recipes**
- BER floor from noise, no h1 slack: add gain before the slicer (summer/VGA) rather than widening the pair.
- h1 loop fails, noise has margin: narrow the input pair (less C_sum) **and** widen the tail.
- Even/odd BER differ: compare per-phase offset codes and clock duty; fix DCD before retuning sizes.
- Offset DAC slows the latch: move the trim to the second input pair or to the summer's offset DAC.

## Testbench and measurements

| Metric | How |
|---|---|
| Clk→Q vs overdrive | transient, differential DC input from ±1 mV to ±100 mV at the real input CM, real clock edge rate; plot delay vs log(V_in): straight line with slope τ·ln(10) per decade → extract τ |
| Input-referred noise | (a) `pss` + `pnoise` with noise sampled at the decision instant, referred to the input by the PAC gain; or (b) transient noise: fixed input, ≥ 500 decisions at each of 5–7 input levels around the threshold, fit P("1") to a Gaussian CDF → σ |
| Offset | MC (classic spectre) with a slow input ramp over many cycles or per-sample bisection; report mean, σ; repeat with the offset DAC swept to show range and LSB |
| Hysteresis | trip point with previous decision forced 1 vs 0 |
| Aperture / sampling bandwidth | sweep the time of a small input step relative to the clock edge → sensitivity vs time (impulse sensitivity function); width ≈ aperture |
| Kickback | summer/source modelled with its real impedance; measure the disturbance at the input and its value at the next sampling instant |
| Vref / threshold transfer | threshold vs Vref (or DAC code): gain, linearity, range |
| BER | deterministic eye from PRBS transient (noise off, with channel, EQ, DFE) + σ_total from noise analyses → `serdes_calc.py ber`; bathtub: repeat for sampling phases across the UI and thresholds across the eye |
| Phase-to-phase mismatch (half/quarter rate) | MC: offset and clk→Q of each phase's slicer; clock phase spacing → timing offset per eye |

## Sanity ranges (bench bug if outside)

- Noise σ < 0.2 mV or > 5 mV for a normal-size StrongARM → noise analysis set up at the wrong time point or with the wrong reference gain.
- Clk→Q independent of overdrive → measuring the reset edge, or the input is far above the metastable region.
- Offset mean far from 0 with ideal (no-mismatch) devices → asymmetric load, asymmetric DAC default code, or kickback interacting with unequal source impedances.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| BER floor at the right sampling point | Q budget: which term dominates σ_total; residual ISI | lower-noise slicer (bigger input pair, more internal C) or more gain before it | clock power, summer load / linearity |
| BER good at center, narrow bathtub | jitter (CDR dither, PLL RJ), aperture, phase mismatch | CDR Kp ↓, clock-path fixes, per-phase skew calibration | tracking bandwidth |
| h1 loop too slow | clk→Q at small overdrive | stronger latch, less load, earlier tap pick-off | noise/offset |
| Offset calibration runs out of range | MC σ vs DAC range, upstream offsets | DAC range ↑, upstream offset cancel | DAC parasitics |
| Pattern-dependent errors | hysteresis, kickback, incomplete reset at fast clock | larger reset switches, reset internal nodes, isolate input | clock load |
| Even/odd (or 4-phase) eyes unequal | per-slicer offset, clock DCD / phase spacing | calibrate each, DCC, phase correction | calibration |

## Trade-offs

Noise/offset vs speed vs clock power (bigger slicer = more C on summer and clock); more slicers (edge, error, speculative) vs summer bandwidth; calibration complexity vs device area.

## Worked example

Eye at the slicer 40 mV (inner height), σ_summer+front-end = 1.4 mV, σ_slicer = 1.4 mV → σ_total = 2 mV; residual offset + hysteresis 3 mV → `ber --eye-h 40m --sigma 2m --offset 3m --ber 1e-12` → Q = 8.5, BER ≈ 1e-17, needs 34.1 mV → margin 5.9 mV. If crosstalk adds 1.5 mV rms: σ_total = 2.5 mV → Q = 6.8 → BER ≈ 5e-12: **fails 1e-12** → need a bigger eye (more EQ/gain) or lower noise.
