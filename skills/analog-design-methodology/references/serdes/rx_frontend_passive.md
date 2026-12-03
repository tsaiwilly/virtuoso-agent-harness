# Block card: RX/TX pad front end — termination, ESD, T-coil, AC coupling, passive EQ

Devices: pad + ESD diodes (capacitance C_esd, plus bump/pad/wiring capacitance = C_pad), termination resistors RT (50 Ω per side to a termination voltage, calibrated), bridged T-coil (L1, L2 with coupling k, bridge capacitor CB; ESD at the center tap), optional AC-coupling capacitor C_ac with bias resistor R_b, optional passive equalizer (series R1∥C1, shunt R2 with parasitic C2).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Pad pole `1/(2π·25Ω·C_pad)` < 1.5 × Nyquist, or return-loss spec fails → add a T-coil | C_pad small enough (pole ≥ 2 × Nyquist, RL passes) → plain termination, no inductor area |
| RX common mode must differ from the line common mode → AC coupling | DC-coupled standard (DDR, UCIe) or long run lengths without DC balance → DC couple and set CM by termination |
| Large input swing and enough signal: need linear boost without power → passive EQ | Small signal after a lossy channel → active CTLE (passive EQ only attenuates) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| C_pad (ESD + pad + routing) | 150–500 fF |
| Return loss S11 (differential) | ≤ −10 dB to ~Nyquist/2, ≤ −6 dB to Nyquist (standard-specific mask) |
| Termination accuracy | ±10 % after calibration (poly R is ±15–20 % raw) |
| T-coil inductance per half | 100–400 pH, k 0.3–0.6 |
| AC-coupling corner | ≤ baud/10 000 for 64b/66b-like data; ≤ baud/1000 for 8b/10b |

## Key equations

- No T-coil: pole `f_p = 1/(2π·(Z0∥RT)·C_pad) = 1/(2π·25·C_pad)`; return loss `|S11| = x/√(4+x²)`, `x = 2πf·C_pad·Z0`.
- Bridged T-coil (C at center tap, RT at far end, damping ζ): `L1 = L2 = (C·R²/4)(1 + 1/(4ζ²))`, `k = (4ζ²−1)/(4ζ²+1)`, `CB = C/(16ζ²)`. ζ = 0.866 (flat group delay): L = C·R²/3, k = 0.5, CB = C/12. ζ = 0.707 (max-flat magnitude): L = 0.375·C·R², k = 1/3, CB = C/8.
- With an ideal T-coil the input impedance is R at all frequencies (return loss solved). The ESD node is a 2nd-order low-pass with `ω_n = 4ζ/(R·C)`; the **termination-end node is all-pass**: connect the RX input (CTLE gate) there. The RX input capacitance at that node and coil tolerances set the real bandwidth.
- AC coupling: corner `f_c = 1/(2π·R_b·C_ac)`; droop after N identical bits ≈ `N·UI/(R_b·C_ac)` of the amplitude (baseline wander).
- Passive EQ: `H(s) = R2/(R1+R2) · (1+s·R1·C1)/(1+s·(R1∥R2)·(C1+C2))`; DC gain `R2/(R1+R2)`, high-frequency gain `C1/(C1+C2)`, boost = ratio of the two.

## Sizing procedure

1. Get C_pad from the ESD cell, pad and routing extraction (or the ESD team's number). `python <skill>/scripts/serdes_calc.py tcoil --c <C_pad> --r 50 --f <f_Nyquist>` → pole and return loss without T-coil, and T-coil L, k, CB.
2. Decide: pole ≥ 1.5–2 × Nyquist and RL passes → no T-coil. Otherwise use the T-coil values (ζ = 0.866 default; 0.707 for more bandwidth with slight group-delay ripple).
3. T-coil layout targets: L1 = L2, coupling k by overlapping/stacked turns, center tap to the ESD node; winding-to-winding capacitance counts as CB (often no explicit capacitor). Verify with EM extraction → S-parameter block (`nport`) in the bench. Coil resistance (a few Ω) adds to the termination: include it in the RT calibration.
4. Termination: RT as calibrated parallel legs (e.g. 80 % fixed + switchable legs covering ±20 %); switch Ron ≤ 10–20 % of the leg resistance; termination voltage/CM source must have low impedance to ~Nyquist (decap).
5. AC coupling: pick R_b (10–100 kΩ, or the termination itself), C_ac from the corner rule; on-chip C_ac bottom-plate parasitic adds to C_pad → put it after the T-coil/termination or account for it.
6. Passive EQ (if used): choose DC attenuation from the boost needed, `R1·C1` zero at the frequency where channel loss starts (~Nyquist/3), keep C2 (next-stage input C) small because HF gain is C1/(C1+C2).

## Device-by-device tuning

| Element | Mainly sets | Larger | Smaller | Stop when |
|---|---|---|---|---|
| ESD diodes | ESD level (HBM/CDM) vs C_esd | protection ↑, C_pad ↑ (bandwidth, return loss ↓) | — | ESD target met with the T-coil's series resistance helping CDM; use the foundry low-C cell |
| Termination resistor width (poly) | parasitic C to substrate, current handling (EM), matching | matching ↑, EM margin ↑, parasitic C ↑ | C ↓; EM and ESD current limits approach | meets EM at max DC + ESD current; C contribution ≤ 10 % of C_pad |
| Termination calibration switches (MOS in series with each leg) | Ron share of the leg, off-capacitance | Ron ↓ (R less voltage dependent, better linearity) but drain C ↑ on the pad | C ↓; Ron share ↑ → resistance varies with signal and corner | Ron ≤ 10–20 % of the leg; switch placed on the supply/CM side of the resistor, not on the pad side (hides its C behind the resistor) |
| Calibration range and step | accuracy after calibration | more legs → finer step, more parasitics | — | covers ±20 % with step ≤ 3–5 % |
| T-coil outer diameter / turns | L1, L2 | L ↑, series R ↑, self-resonance ↓, area ↑ | — | L within ±10 % of the target after EM extraction |
| T-coil winding overlap / spacing | coupling k and bridging capacitance CB | k ↑, CB ↑ | k ↓ | k and CB at their targets together: tune overlap for k first, then add explicit CB if still short |
| T-coil metal width | series resistance, capacitance to substrate, current/ESD capability | R ↓, EM/ESD ↑, C ↑ | — | carries the ESD current; series R ≤ 2–3 Ω per half |
| AC-coupling capacitor | corner frequency; bottom-plate parasitic | corner ↓ (less baseline wander), parasitic ↑, area ↑ | — | parasitic on the low-impedance (pad) side |
| Bias resistor R_b | corner; noise at low frequency; leakage-induced CM shift | corner ↓; gate leakage × R_b shifts CM | — | CM shift from leakage < 5–10 mV |

**Tuning order**
1. C_pad budget (ESD + pad + termination + AC cap parasitic + RX gate).
2. Termination value and calibration at DC.
3. T-coil L, then k, then CB (EM loop: geometry → S-parameters → `sp` bench).
4. Return loss and S21 across C_pad ±20 % and R corners.
5. AC-coupling corner with the real pattern statistics.

**Recipes**
- Return loss fails at mid-band but passes near Nyquist: L too large (over-compensated) → fewer turns/smaller diameter.
- S21 peaking: k or CB too small → more winding overlap.
- Good at TT, fails at C-max corner: design the coil for the upper half of the C_pad range (slightly over-compensated at nominal is better than under-compensated at max).
- RX gate capacitance spoils the all-pass node: put a second, small T-coil or series inductor between termination and gate, or shrink the first RX stage.

## Testbench and measurements

1. `sp` analysis, differential ports (100 Ω): S11 (return loss) and S21 from pad to the RX input node, with package model if available. Sweep termination codes and corners (R ±20 %, C_esd ±20 %).
2. AC: transfer from line to RX input node; group-delay flatness to Nyquist.
3. Transient with channel S-parameters + PRBS: eye at the RX input with and without T-coil (same pattern, same sampling point).
4. TDR-style step: reflection amplitude at the pad.
5. AC coupling: long-run-length pattern (e.g. 66 identical bits) → baseline wander at the CTLE input.
6. ESD devices in the bench at their real bias (capacitance is voltage dependent).

## Sanity ranges (bench bug if outside)

- S11 at low frequency worse than −20 dB → termination value or port impedance wrong (differential port must be 100 Ω).
- T-coil makes bandwidth worse → center tap and terminal swapped, wrong coupling sign (dot convention), or CB missing: with k of the wrong sign the network peaks/notches.
- Peaking > 1 dB in S21 → k or CB too small, or C_pad smaller than assumed.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| RL fails near Nyquist | C_pad actual vs assumed; T-coil L and k from EM | adjust L (turns/diameter), k (overlap) | area, re-EM |
| Ripple / peaking in S21 | CB and k; RX input cap at the termination node | CB ↑, reduce next-stage input C | bandwidth |
| RL fails at low frequency | RT calibration, coil series R | termination code; widen coil metal | area |
| Baseline wander | R_b·C_ac vs run length | C_ac ↑ or R_b ↑, or DC restore/BLW correction loop | area, settling at start-up |
| CM noise at RX input | termination CM node impedance | more decap, CM buffer | area/power |

## Trade-offs

ESD robustness (bigger diodes) vs bandwidth and return loss; T-coil area vs bandwidth; termination calibration range vs parasitic capacitance of the switch legs; AC-coupling capacitor area vs baseline wander.

## Worked example

C_pad = 300 fF, 28 Gb/s NRZ (Nyquist 14 GHz): `tcoil --c 300f --f 14G` → no-T-coil pole 21.2 GHz (1.5 × Nyquist, marginal) and **return loss −5.2 dB at 14 GHz (fails a −6 dB mask)** → T-coil: L1 = L2 = 250 pH, k = 0.5, CB = 25 fF; ESD-node bandwidth 28.9 GHz; RX taken at the termination end. Then EM-extract the coil and re-run `sp` at ±20 % C_pad.
