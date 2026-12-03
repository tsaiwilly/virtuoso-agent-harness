# Block card: single-ended receiver (DDR / LPDDR / UCIe / HBM) — Vref, S2D, bias, Vref DAC

Devices: pad + ESD + on-die termination (ODT, RTT to VDDQ, VSS or mid-rail); first stage = pseudo-differential amplifier or CTLE with one input on the signal and the other on **Vref** (single-ended-to-differential conversion, S2D), followed by a fully differential stage and slicers; or a slicer with a Vref input directly. Vref generator = DAC (resistor string / R-2R, or current DAC into a resistor) + decoupling + optional buffer. Strobe/forwarded-clock receiver and per-bit deskew delay lines.

## When to use this topology

| Choice | Use it when | Weakness |
|---|---|---|
| Differential pair, one gate = Vref (NMOS pair for CM near VDDQ, PMOS pair for CM near ground) | default first stage | asymmetric drive: outputs unbalanced at high frequency (tail node is not a virtual ground); CM-to-differential conversion |
| CTLE with Vref on the second input | lossy channel (DDR5, UCIe long reach) needing boost | same asymmetry; Vref noise is amplified by the boost |
| Slicer directly on pad vs Vref (+ DFE taps inside the slicer or a small summer) | low loss, lowest power/latency (DDR4/5 DQ, UCIe short reach) | kickback onto Vref and pad; sensitivity limited by slicer noise/offset |
| Self-biased inverter (AC-coupled or with feedback resistor) as S2D | very low power, large swing | poor supply rejection, threshold = inverter trip point (PVT) |
| Resistive Vref DAC (R-string / R-2R) with decap | static trained Vref | static current; output impedance × decap = slow settling when the code changes |
| **Current DAC into a resistor** (`Vref = I_dac·R`) | fast Vref updates (per-burst training, speculative/switching thresholds) | bandwidth, headroom, noise and PSRR issues — see equations |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Vref range | covers the mid-swing level over Ron/RTT settings and corners, e.g. 45–92 % VDDQ (POD) or 10–40 % (ground-terminated) |
| Vref step | 0.4–0.65 % of VDDQ (5–8 mV); monotonic, DNL < 1 LSB, INL < 1–2 LSB |
| Vref noise + ripple | < 1–2 mV rms in the signal band (it is half of the "differential" signal) |
| Vref settling after a code step | within the training step time (µs) for static DACs; < 0.3 UI if switched at data rate |
| RX offset before training (3σ) | 20–40 mV → must be inside the Vref training range per pin |
| Input CM | 0.7·VDDQ (POD) / 0.1–0.25 V (LVSTL-like) |

## Key equations

- Levels: `python <skill>/scripts/serdes_calc.py sevref --vddq <V> --ron <Ω> --rtt <Ω> --term vddq|vss|ct`. POD (to VDDQ): high = VDDQ, low = `VDDQ·Ron/(Ron+RTT)`, `Vref = VDDQ·(2Ron+RTT)/(2(Ron+RTT))`. Ground-terminated: high = `VDDQ·RTT/(Ron+RTT)`, low = 0.
- Vref error → voltage margin loss 1:1, and timing: `Δt = ΔV/slew` on each edge → duty-cycle distortion `2·ΔV/slew`.
- Rail tracking: the signal is referenced to the rail it is terminated to. Decouple Vref to **that same rail** (VDDQ for POD, VSS for ground-terminated) so rail noise is common to signal and Vref.
- S2D asymmetry: the Vref-side transistor gets its signal only through the tail node. Amplitude imbalance between the two outputs ≈ `1/(1+2·gm·Z_tail)`, `Z_tail` = tail-source output resistance ∥ tail-node capacitance → the imbalance grows with frequency (C_tail shorts the tail). Fix with a following fully differential stage with good CMRR, a small tail-node capacitance, and a replica "dummy" network on the Vref side (same impedance as the pad side) to balance kickback and feedthrough.
- Kickback on shared Vref: each clocked slicer injects charge `Q_k`; `ΔVref ≈ N_slicers·Q_k/C_decap`, recovery through the DAC output resistance. Use local RC filtering or a buffer per lane/byte.
- Resistive DAC: `R_out` up to R_total/4 (string mid-code); settling `τ = R_out·C_decap`; thermal noise `kT/C_decap` (e.g. 10 pF → 20 µV rms).
- **Current DAC limits:** (1) bandwidth `f = 1/(2π·R_load·C_node)` — low noise wants large C, fast settling wants small R·C → higher current (`I = Vref/R`); (2) **headroom:** a PMOS source needs `VDD − Vref ≥ Vdsat (+ Vdsat,cascode) + margin`, an NMOS sink needs `Vref ≥ Vdsat + margin` → near the limit the sources enter triode: INL bends, output resistance and PSRR collapse; pick the source type from the Vref range (high Vref → NMOS sinks from a resistor to VDD; low Vref → PMOS sources into a resistor to ground); (3) mismatch `σ(I)/I = (gm/ID)·σVT/√(units)` → unary (thermometer) MSBs for monotonicity, low gm/ID (5–8), long L; (4) noise: source thermal + 1/f noise not filtered unless C_node is large; (5) code-change glitch from switch charge injection.

## Sizing procedure

1. Compute levels and Vref for every Ron/RTT/VDDQ combination and corner (`sevref`) → Vref range and input CM range → choose NMOS or PMOS input pair (or both).
2. Vref DAC: range = level range ± 3σ RX offset ± margin; LSB from the margin budget (≤ ¼ of the allowed Vref error). Choose resistive (static) or current DAC (fast) from the settling requirement.
3. Current DAC (general rules for unit sizing, segmentation and tuning: [references/blocks/current_dac.md](../blocks/current_dac.md)): `R_load` from bandwidth and C_node; `I_FS = V_range/R_load`; check headroom at both ends of the range at the worst corner (low VDD, slow); unit source `W·L` from the DNL target with Pelgrom.
4. Decap: size for kickback (`ΔVref` ≤ ¼ LSB at the sampling instant) and noise; connect to the correct rail.
5. First stage: input pair gm/ID 10–15 (large Vov is not needed for limiting NRZ; raise Vov for linear stages before a DFE), load for bandwidth ≥ 1–1.5 × Nyquist; balance the Vref side with a replica of the pad-side network.
6. Offset: MC σ of the first stage + slicer → confirm per-pin Vref training (or offset DAC) covers ±3σ.
7. Strobe / clock path: matched or trained delay between DQ and DQS paths; duty-cycle correction for the strobe.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Other move | Stop when |
|---|---|---|---|---|
| Input pair (signal side and Vref side must be identical) | gm → gain/noise; offset (trained out per pin); kickback onto pad and Vref | gm ↑, offset ↓, pad C ↑, kickback on Vref ↑ | choose NMOS or PMOS from the input CM (see `sevref`) | offset 3σ inside the Vref training range; pad C within budget |
| Tail source | CMRR → rejection of noise common to signal and Vref; S2D balance | Vdsat ↓ (CM range ↑); tail-node C ↑ → **worse balance at high frequency** | long L and cascode for rout; keep the tail node small | `1/(1+2·gm·Z_tail)` imbalance < 5–10 % up to Nyquist |
| Loads (resistor, or diode/cross-coupled for gain) | bandwidth, gain, output CM for the next stage | — | resistor loads for bandwidth and predictable CM; cross-coupled loads add gain and hysteresis (DCD risk) | bandwidth ≥ Nyquist; no hysteresis unless specified |
| Second (fully differential) stage | removes the S2D imbalance; sets the swing into the slicer | — | needs good CMRR: its own tail with high rout | output duty cycle 50 ± 1–2 % with ideal input |
| Vref-side replica network | matches the pad-side impedance (ESD, termination, wiring) so kickback and feedthrough are equal | — | same devices as the pad side, scaled 1:1 | kickback appears as common mode |
| Vref current-DAC unit sources | LSB accuracy, noise, output C, headroom | (W·L) matching ↑ → DNL ↓; output C ↑ → slower | low gm/ID (5–8); cascode only if headroom allows at both ends of the range | DNL < 0.5 LSB (3σ); sources saturated at range ends, worst corner |
| Vref DAC load resistor | LSB = I_LSB·R, bandwidth with C, noise 4kTR | LSB ↑ for the same current, slower, more noise | — | settling and noise both met |
| Vref decap | kickback ripple, noise filtering, settling | ripple ↓, noise ↓, settling slower | connect to the termination rail | ripple ≤ ¼ LSB at the sampling instant |
| ODT legs | termination value and linearity over the swing | (transistor share) see the TX slice rules | resistor-dominant legs | RTT within ±10 % over the input swing |

**Tuning order**
1. Levels, Vref and input CM (`sevref`) for every Ron/RTT/VDDQ setting → pair type.
2. First-stage gain/bandwidth; replica on the Vref side.
3. Balance and CMRR (tail), then the second stage.
4. Vref DAC: range, LSB, headroom, mismatch, noise, settling.
5. Offset MC vs training range; kickback with all slicers clocking.

**Recipes**
- Supply noise shows up as jitter: check which rail Vref is decoupled to, then raise tail rout.
- Duty-cycle distortion with a perfect Vref: S2D imbalance → smaller tail-node C, add the replica, add a differential second stage.
- Current DAC nonlinear near the top of the range: remove the cascode for the top codes' headroom (worse PSRR), or generate that range with the opposite-type sources.
- Vref moves when slicers start clocking: kickback → per-lane RC filter and replica on the Vref side.

## Testbench and measurements

| Metric | How |
|---|---|
| Gain from input and from Vref | AC on the pad with Vref static, then AC on Vref with the pad static: the two differential-output gains should be equal and opposite; each single-ended output's gain shows the asymmetry |
| Rail noise rejection | AC (or transient tone) on VDDQ and on VSS with the signal source referenced as in the real link → differential output; transient → jitter at the slicer crossing (PSIJ) |
| Vref sensitivity | sweep Vref ±50 mV → output duty cycle / eye center shift |
| Vref DAC static | DC sweep of all codes at corners → range, LSB, DNL/INL, monotonic; headroom: `vds − vdsat` of the sources at the range ends |
| Vref DAC mismatch | MC and/or DC-mismatch analysis (classic spectre only) → σ(DNL), σ(INL) |
| Vref DAC dynamic | transient code step → settling time and glitch; `noise` analysis integrated over the signal band; PSRR (AC on the DAC supply → Vref) |
| Kickback | clocked slicers running, real decap → Vref ripple at the sampling instants |
| Eye and margins | transient with channel + crosstalk aggressors + SSO; shmoo Vref vs sampling time (2-D eye) |
| Offset | MC (classic spectre) of the trip point per pin |

## Sanity ranges (bench bug if outside)

- Output duty cycle far from 50 % with a 50 % input → Vref not at mid-swing (recompute levels) or the signal source is referenced to the wrong rail.
- Vref DAC curve flattens at one end → current sources out of headroom (expected limit: move the range or change source type).
- Gain from Vref much smaller than from the pad → Vref node heavily decoupled at the AC frequency (expected) — measure with the decap removed for the balance check.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Eye center shifts with supply noise | which rail Vref is decoupled to | reference decap to the termination rail | — |
| Duty-cycle distortion | Vref error, S2D asymmetry, P/N strength | Vref trim, balanced second stage, DCC | power |
| Vref ripple at clock rate | kickback, decap, buffer bandwidth | local RC, larger decap, replica dummy | area |
| DAC nonlinear near range end | headroom of current sources | change source type/range, drop cascode, raise DAC supply | PSRR |
| Vref settles too slowly | R_out·C | lower R (more current) or buffer | power / noise |
| Per-pin offsets exceed training range | MC σ | larger input devices, offset DAC | input C |
| Crosstalk-limited eye | aggressor coupling, ground bounce | shielding, DFE/CTLE, lower swing edge rate | — |

## Trade-offs

Vref noise filtering (large C) vs agility (small RC); current-DAC speed vs headroom/PSRR/noise; input-pair type vs CM range; direct slicer (power, latency) vs amplifier first (sensitivity, kickback isolation).

## Worked example

DDR-like POD: VDDQ 1.1 V, Ron 34 Ω, RTT 48 Ω → `sevref` → high 1.10 V, low 0.456 V, swing 644 mV, **Vref = 0.778 V (0.707·VDDQ)** → NMOS input pair; at 5 V/ns edge slew, 10 mV Vref error = 2 ps per edge (4 ps DCD). Ground-terminated low-swing: VDDQ 0.5 V, Ron = RTT = 40 Ω → high 0.25 V, low 0 V, **Vref = 0.125 V** → PMOS input pair; a current DAC for this Vref must be PMOS sources into a resistor to ground (an NMOS sink would have only 125 mV of headroom).
