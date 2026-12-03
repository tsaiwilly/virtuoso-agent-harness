# Block card: LDO regulator

Devices: PMOS pass device MP (source at VIN, drain at VOUT), error amplifier EA (5T OTA or two-stage), resistor divider R1 (VOUT→FB) and R2 (FB→GND), reference VREF into EA, output capacitor COUT with ESR (external-cap LDO) or only on-chip C (cap-less LDO). Feedback: FB to the EA input such that the loop is negative (EA output drives the PMOS gate: FB on the EA **non-inverting** input when the EA output directly drives the PMOS gate).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| VIN − VOUT small (≥ dropout, ~100–300 mV) and load current up to the pass device's capability | large VIN − VOUT at high current → efficiency is poor; use a switching converter |
| Clean supply for analog/RF blocks (PSRR) | VOUT < ~0.6 V with an NMOS-friendly headroom → NMOS-pass LDO (needs VGATE > VOUT + VGS) |
| External µF capacitor available | no external cap → cap-less LDO (gate pole dominant, Miller or buffered gate) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Dropout | 100–300 mV at Imax |
| Load regulation | 0.1–1 mV/mA |
| Line regulation | 1–10 mV/V |
| Load-step undershoot | 20–100 mV (depends on COUT, edge rate) |
| PSRR | 40–60 dB at 1 kHz, decreasing with frequency |
| Quiescent current | 10–100 µA (EA + divider + bias) |
| PM | ≥ 45–60° across the whole load range |

## Key equations

- `VOUT = VREF·(1 + R1/R2)`, feedback factor `β = R2/(R1+R2)`
- Loop gain `T(0) = A_EA · gm_P · Rout · β`, `Rout = ro_P ∥ (R1+R2) ∥ RL`
- Load regulation at one load `ΔVOUT/ΔIL ≈ 1/(β·A_EA·gm_P)`; over the whole range `ΔVOUT ≈ (|VGS,P| at IL,max − |VGS,P| at IL,min)/(β·A_EA)` (gm_P changes 50 × with the load, so use this one)
- Poles: output `p_out = 1/(2π·Rout·COUT)` (moves with load: gm_P and ro_P change with IL); gate `p_gate = 1/(2π·Ro_EA·C_gate)`, `C_gate ≈ Cgs_P + (1 + gm_P·Rout)·Cgd_P` (large); ESR zero `z_esr = 1/(2π·ESR·COUT)`.
- External-cap LDO: p_out is dominant; need p_gate ≥ ~3 × UGF (or the ESR zero placed near UGF). Worst case is usually **light load** for p_out and **heavy load** for UGF vs p_gate: check both.
- Cap-less LDO: p_gate is dominant; p_out must stay above UGF; use Miller compensation from VOUT to an internal EA node or a gate buffer.
- Load step: `ΔV ≈ ΔIL·(t_response)/COUT`, `t_response ≈ 1/(2π·UGF) + C_gate·ΔVgate/I_slew,EA`
- Pass device sizing at dropout: at IL,max and |VDS| = Vdropout the pass device must still deliver IL,max with the EA output at its lowest level (gate ≈ VSS + Vdsat). Use gm/ID such that `2/(gm/ID) ≲ 0.8·Vdropout` (e.g. Vdo = 200 mV → gm/ID ≥ 12 at IL,max), L = Lmin–2 × Lmin.

## Sizing procedure

0. `python <skill>/scripts/analog_calc.py ldo --vin .. --vin-min .. --vout .. --il-max .. --il-min .. --cout .. --esr .. --lut-pass <csv>:<L> --gmid-pass .. --a-ea-db .. --gm-ea ..` → pass width, the gate range the EA must drive, whole-range load regulation, loop gain / UGF / PM at IL,max and IL,min. Steps 1–5 explain its output.
1. Pass device: W from the LUT at IL,max, chosen gm/ID, L. Check |VGS| needed at VIN,min ≤ VIN,min − VEA,min.
2. Divider: R1 + R2 from VOUT/I_div; I_div 1–5 % of quiescent budget but large enough that leakage and EA input current do not shift VOUT.
3. EA gain: from load regulation, `A_EA ≥ 1/(β·gm_P·(ΔV/ΔI)_spec)` at the lightest-gm (light-load) and heaviest corners.
4. EA output stage: must swing from ~VSS + Vdsat (full-load) to near VIN (zero-load, MP off), and drive C_gate fast enough (I_slew).
   **EA input range:** β·VOUT must lie inside the EA's input common-mode range at VIN,min. Run the EA's calculator with `--vdd <VIN,min> --vcm <β·VOUT>` (also when you reuse an existing amplifier). An EA outside its range still regulates at nominal VIN, but line regulation and PSRR are poor (PSRR can be tens of dB worse than the loop gain suggests) and the loop gain collapses at VIN,min.
5. Compensation: external cap → check p_gate vs UGF over load; cap-less → Miller cap from VOUT to EA internal node, size for PM ≥ 45–60° at min and max load.
6. Predict PSRR at DC ≈ T(0) related; at high frequency ≈ COUT vs pass-device Cgs path.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | L ↑ | Current ↑ | Stop when |
|---|---|---|---|---|---|
| MP pass device (voltage-defined by the EA output) | dropout; gm_P (loop gain, load regulation); C_gate (gate pole, transient); leakage at zero load | dropout ↓, gate swing needed ↓; C_gate ↑ ∝ W → gate pole ↓, EA slew time ↑; subthreshold leakage ↑ (at IL = 0 the loop may lose control: VOUT drifts up) | leakage ↓, ro ↑ (line regulation, PSRR ↑); needs more W for the same dropout → C_gate ↑↑ | — (load) | at slow/hot/VIN,min and IL,max: `VSG,P ≤ VIN − V_EA,min` with 50 mV margin |
| EA input pair | gm_EA → UGF (cap-less: gm_EA/Cc); offset and noise × (1 + R1/R2) at VOUT | gm ↑, offset ↓, input C ↑ (pole with divider resistance) | offset ↓ | UGF ↑, slew into C_gate ↑ | — |
| EA load / second stage | A_EA → load and line regulation; output swing down to V_EA,min | lower Vdsat → EA output can go lower → smaller MP possible | A_EA ↑ | — | EA output range covers MP's VSG from IL = 0 to IL,max |
| Gate buffer (source follower or class-AB stage, if used) | Ro at the gate → p_gate; slew of the gate | Ro ↓ (p_gate ↑) | — | p_gate ↑, gate slew ↑; Iq ↑ | p_gate ≥ 3 × UGF at IL,max |
| R1, R2 divider | Iq; noise; pole at FB with EA input C | — | — | lower R → pole ↑, noise ↓, Iq ↑ | add Cff across R1 for phase lead: zero `1/(2π·R1·Cff)` placed near UGF |
| Cc / compensation (cap-less) | dominant pole at EA internal node | UGF ↓, PM ↑, PSRR bandwidth ↓ | — | — | PM ≥ 45–60° at IL,min and IL,max |
| Bleed current / minimum load | keeps MP out of deep subthreshold at IL = 0 | — | — | stability and overshoot recovery ↑; Iq ↑ | 0.1–1 % of IL,max |

**Tuning order**
1. MP width for dropout at slow/hot/VIN,min/IL,max, with the EA output at its lowest reachable level.
2. DC accuracy: A_EA from the load-regulation spec; EA offset from the VOUT accuracy spec.
3. Stability at IL,min, IL,mid, IL,max and COUT/ESR extremes: place p_out, p_gate, zero (ESR or Cff).
4. Load transient: EA bias/slew into C_gate; undershoot and overshoot (overshoot recovers only through the divider/bleed current → bleed sets it).
5. PSRR and noise.
6. Iq trim.

**Recipes**
- Undershoot too large at the same Iq: adaptive bias (EA tail current ∝ load current through a sense replica of MP) rather than a fixed larger tail.
- Stable at heavy load but not at zero load: add bleed current or a dynamic zero; do not reduce loop gain globally.
- Dropout OK but gate pole too low: shorter L for MP (less C_gate per mA) before adding a buffer.
- PSRR at 1–100 MHz: this is not a loop problem — add output decap, cascode the pass device, or use an NMOS follower pass device with a charge-pumped or higher-supply gate.
- Overshoot after load release: only the bleed/divider discharges COUT → add a small class-AB pull-down or raise the bleed.

## Testbench and measurements

1. DC: sweep VIN at fixed IL → line regulation and dropout (VIN where VOUT drops by the spec criterion, e.g. 1 % or 100 mV, below nominal). Sweep IL at fixed VIN → load regulation.
2. Stability: `stb` with an `iprobe` between the divider FB node and the EA input; run at IL = min, mid, max and at COUT/ESR min and max. Report the worst PM.
3. Load step: IL from min to max with the specified edge (e.g. 1 µs), and back → undershoot, overshoot, settling (`analog_calc.py step`).
4. Line step and startup: VIN ramp (fast and slow) → overshoot at VOUT, startup time.
5. PSRR: AC source on VIN, `dB20(VF("/vout"))`, at min and max load.
6. Quiescent current at IL = 0.
   Load type: an ideal current source has no RL, so T(0) reads higher than with a resistor of VOUT/IL; use the load the spec defines. Operating-point gate: one expected-current file per load (the pass device current is the load).
7. Mismatch: Spectre `dcmatch` on VOUT (classic `spectre` only) → contributors (EA input pair, divider, reference); then Monte Carlo (classic spectre) → VOUT σ; spec at ±3σ including the reference error.
8. Output noise: `noise` analysis integrated over the load's sensitive band (for a VCO/clock supply: the PLL's out-of-band region, e.g. 1 MHz–1 GHz).

## Sanity ranges (bench bug if outside)

- VOUT ≈ VIN − small at light load → not regulating: EA saturated or feedback polarity inverted.
- VOUT ≠ VREF·(1+R1/R2) by > 2 % in DC → divider or reference mis-connected, or EA offset large.
- Loop gain at DC < 20 dB → EA not biased or pass device in triode (dropout region).

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Oscillation at light load | p_out very low; PM at IL,min | minimum load current (bleeder) ↑, or Miller compensation | Iq ↑ |
| Oscillation at heavy load | p_gate vs UGF; C_gate size | EA output buffer (lower Ro_EA), smaller pass device L | Iq ↑, area |
| Large undershoot | UGF, EA slew into C_gate | EA bias ↑ / adaptive biasing; COUT ↑ | Iq ↑ / area |
| Dropout too high | pass device in triode at IL,max; gate drive range | W_P ↑, EA output swing ↓ toward VSS | C_gate ↑ → stability |
| Poor load regulation | A_EA, gm_P | EA gain ↑ (cascode, two-stage) | stability |
| PSRR poor mid-frequency | loop gain roll-off, gate coupling | larger UGF, gate-to-source coupling tracking VIN | power |

## Trade-offs

Iq vs transient response vs stability across load; pass-device size vs dropout vs gate capacitance; COUT size vs undershoot vs area/cost.

Typical LDO needs by load type (clocking and SerDes loads):

| Load | Critical LDO spec | Reason |
|---|---|---|
| VCO / PLL | output noise and PSRR from 100 kHz to ~100 MHz | supply pushing converts noise to jitter ([references/serdes/pll.md](../serdes/pll.md)) |
| Clock distribution (CMOS buffers) | PSRR and load-transient at the clock and pattern frequencies, local decap | supply-induced jitter ∝ insertion delay ([references/serdes/clocking_datapath_timing.md](../serdes/clocking_datapath_timing.md)) |
| TX driver (SST) | accurate, programmable VOUT (sets the swing); fast response to data-dependent current; low output impedance to ~Nyquist via decap | swing accuracy, data-dependent jitter ([references/serdes/tx_ffe_driver.md](../serdes/tx_ffe_driver.md)) |
| Analog RX (CTLE, VGA, summer) | PSRR at mid frequencies, moderate noise | differential stages reject most of it |
| Slicers / digital | load-transient (clocked current spikes) | kickback of supply ripple into thresholds |

High-frequency PSRR is set by the output capacitor and the pass-device parasitics, not by the loop: an NMOS-pass (source-follower) or a cascoded/replica pass stage gives better high-frequency PSRR than a PMOS pass device.

## Worked example (procedure only)

VIN 1.8 V, VOUT 1.5 V, IL 0–20 mA, Vdo ≤ 200 mV, COUT 1 µF, ESR 10–100 mΩ, VREF 0.6 V → R1/R2 = 1.5, β = 0.4. With gm/ID = 12 at 20 mA → gm_P = 0.24 S. Load-reg spec 0.5 mV/mA = 0.5 Ω → `A_EA ≥ 1/(0.4·0.24·0.5) ≈ 21 V/V (26 dB)` → a 5T EA with ~30 dB is borderline: plan a two-stage or cascoded EA. Light load (IL = 0, only divider ~10 µA): gm_P tiny → p_out very low, loop gain small → check PM and transient from 0 mA explicitly.
