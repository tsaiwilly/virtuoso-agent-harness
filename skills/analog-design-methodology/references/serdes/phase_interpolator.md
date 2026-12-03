# Block card: phase interpolator (PI) — uniform phase steps over codes and corners

Devices: multi-phase input clocks (4 phases at 90° or 8 phases at 45°) → **phase-select muxes** (pick two adjacent phases A, B) → **slew-control buffers** (set the edge time at the mixer) → **mixer**: N identical unit cells whose outputs are tied together, k of them driven by B and N−k by A (thermometer code). CML form: unit tail current sources steered between two differential pairs sharing resistor loads RD. CMOS form: unit tri-state inverters sharing one output node. → **output buffer / CML-to-CMOS** → duty-cycle correction → sampler clocks.

## When to use this topology

| Choice | Use it when | Weakness |
|---|---|---|
| CML current-steering PI | ≥ ~10 GHz clocks, noisy supplies, when steps must be stable over PVT (R, C and waveform shape set the linearity) | static power; needs CML-to-CMOS conversion (adds duty-cycle error) |
| CMOS tri-state inverter PI | lowest power, ≤ ~10–14 GHz in advanced nodes | linearity depends on inverter strength vs node capacitance → strongly process/voltage dependent: needs edge-rate tracking or calibration |
| 8 input phases (45°) instead of 4 (90°) | INL target ≤ 1 LSB without calibration; lower-frequency clocks (`QDLL` / injection-locked multi-phase ring, [references/serdes/mdll_ilcm_dll_clocking.md](mdll_ilcm_dll_clocking.md)) | more clock routing and phase generation |
| Integrating (slope-based) PI | only 4 quadrature square-wave clocks available, no slew-control buffers wanted, and better INL needed than a current-mode PI gives | slope and swing depend on PVT and clock rate: scale `C_int` or `I_unit` per rate so the ramp stays within the current sources' headroom |
| Sine-weighted (non-uniform) units or code look-up table | 4-phase PI with near-sinusoidal clocks | weights are right for one waveform shape only |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Resolution | 64–128 steps per UI (5–6 bit per quadrant or octant) |
| DNL | ≤ 0.5 LSB, monotonic |
| INL | ≤ 1–2 LSB (≤ 0.02 UI) across all corners |
| Output amplitude variation over codes | ≤ 10–15 % |
| Added random jitter | ≤ 100–200 fs rms |
| Supply sensitivity | CML: < 0.1 ps/mV; CMOS: must be regulated |
| Code update | glitch-free (no runt pulse) at any code transition |

## Key equations

- Sinusoidal inputs, linear weights α (0…1), spacing θ_s: `phase = atan2(α·sin θ_s, (1−α) + α·cos θ_s)`, amplitude `= √((1−α)² + α² + 2α(1−α)·cos θ_s)`.

| Input spacing | Max INL | Step size range (÷ average) | Minimum amplitude |
|---|---|---|---|
| 90° (4 phases) | ±4.07° (= ±1.45 LSB at 32 steps/quadrant) | 0.65 … 1.27 (largest steps at mid-quadrant) | 0.707 |
| 45° (8 phases) | ±0.46° (= ±0.16 LSB at 16 steps/octant) | 0.90 … 1.05 | 0.924 |

- Edge-based mixing (trapezoid edges): the output crossing moves linearly with α **only while the two input edges overlap**: need edge time `t_edge (10–90 %) ≥ 1–1.5 × Δt` (Δt = time spacing of the two phases). If `t_edge < Δt` the sum becomes a two-step waveform and the crossing **jumps at mid-code** (one huge step, compressed steps elsewhere).
- Edge too slow: amplitude falls, and jitter rises as `σ_t = v_noise/slew`.
- Therefore the PI is linear in every corner only if **edge time / phase spacing stays constant**: edge time must track the clock period, not the transistor speed.
- Mixer-node pole `f_p = 1/(2π·R·C_mix)`: it shapes the edges. `f_p ≈ 0.7–1.2 × f_clk` gives near-sinusoidal waveforms (predictable sinusoidal mixing).
- Unit mismatch → DNL: `σ(DNL) ≈ σ(ΔI/I)_unit` LSB for thermometer units.
- Input phase error ε between A and B (I/Q error): the whole segment stretches by ε → DNL step of `ε/LSB` at each segment boundary.
- LSB in time = `T_clk/(segments × steps per segment)`.
- **Integrating (slope-based) PI:** in current-mode and inverter PIs, either the harmonics of non-sinusoidal inputs distort `atan2()` or code-dependent edge slopes add a slope-dependent comparator delay. An integrating PI works on square-wave inputs instead: weighted currents from two adjacent phases (`k` of the `N` units of `I_unit` follow one phase, `N − k` the other) charge a shared capacitor `C_int`. While the two phases differ, the two groups push in opposite directions, so the code sets the level from which the final ramp starts; once both phases agree, all `N` units charge together, so the final ramp slope `N·I_unit/C_int` is code-independent. Result: no slew buffers, the comparator sees the same slope at every code, and using both clock edges keeps the duty cycle. Expect better INL than a current-mode PI, at the cost of a slope (and swing) that varies with PVT and clock rate; verify the INL over corners with a code sweep, and estimate it with `serdes_calc.py cdrpi --pi-mode integrating4`.
- **Rotation spurs under a frequency offset, and slow baseline wander:**
  When the CDR tracks a frequency offset `Delta_f_ppm`, the PI code rotates continuously at `f_rot = Delta_f_ppm * 10^-6 * f_baud`, turning the periodic quadrant `INL` into discrete rotation spurs at `4 * f_rot` (`Spur_rot ~= 20*log10(pi/180 * INL_pk * f_baud / (2*f_clk))`; run `serdes_calc.py cdrpi`). In an integrating PI, a push/pull current mismatch also adds a slow baseline wander at `f_rot` that shifts the output duty cycle: remove slow baseline wander with a high-pass stage (corner well above `f_rot`, well below `f_clk`) or a DCC loop faster than the rotation rate.

## Sizing procedure

1. Specs: f_clk range, number of input phases, steps per UI, INL/DNL, jitter, power.
2. Choose CML or CMOS, 4 or 8 phases, from the tables above (8 phases if INL ≤ 1 LSB is needed without a look-up table).
3. Edge time at the mixer inputs: `t_edge = 1.2 × Δt` at the **fast corner**; check amplitude and jitter at the slow corner. Make the edge time track the period: current-starved slew buffers biased from the PLL/DLL control voltage or a replica delay, or a capacitor bank calibrated per rate.
4. Mixer units: N thermometer units per segment. CML: total current from the output swing `I_tot·RD = 0.3–0.4 V`, RD from `f_p` and C_mix. CMOS: unit inverter size from C_mix and the edge time wanted at the output.
5. Unit matching: W·L of the unit current source (or unit inverter) for `σ(DNL) ≤ 0.1–0.15 LSB` (`python <skill>/scripts/analog_calc.py pelgrom --avt <AVT> --sigma-mv <sigma>`).
6. Phase-select mux: identical paths; **every input phase is always loaded by the same capacitance whether selected or not** (dummy muxes), otherwise the phase generator's spacing changes with the code.
7. Output buffer with enough gain to square the signal at the minimum amplitude code; duty-cycle correction after it.
8. Code sequencing: at a segment boundary the weight of the outgoing phase is zero → switch that mux only then (glitch-free); synchronize code updates to the PI output clock so weights change away from the edges.

## Device-by-device tuning

| Device | Mainly sets | Larger / stronger | Side effect | Stop when |
|---|---|---|---|---|
| Slew-control buffer before the mixer | edge time at the mixer → linearity vs jitter | stronger (faster edge): jitter ↓, amplitude ↑, **linearity ↓** (mid-code jump) | weaker: linear but noisy, amplitude loss at the slow corner | `t_edge/Δt` = 1–1.5 at fast corner **and** amplitude ≥ 70 % at slow corner; if both cannot hold, the edge time does not track the period → add tracking bias or go to 8 phases |
| Slew-control capacitor bank / starving current | the same ratio, per corner or per data rate | more C or less current → slower edge | — | one setting per rate keeps INL within spec over PVT |
| Mixer differential pairs (CML) | hard-switching vs linear mixing | wider (lower Vov): pairs switch harder → output edges set by RD·C_mix only; narrower: linear (sinusoidal) mixing | wider adds C on the tail and mixing nodes | choose one regime on purpose: for near-sine clocks keep `input amplitude ≤ √2·Vov` (linear), for square clocks make them switch fully and control edges with `RD·C_mix` |
| Unit tail current sources (CML) / unit inverters (CMOS) | step matching (DNL); total drive | (W·L ↑) DNL ↓ | tail-node or mixing-node C ↑ → bandwidth ↓ | σ(DNL) target from MC |
| Load RD and C_mix | mixer bandwidth f_p, swing, edge shape | RD ↑: swing ↑, bandwidth ↓ | RC varies ±20–30 % with process → trim or accept (it shifts INL only slightly in the sinusoidal regime) | `f_p ≈ f_clk` |
| Phase-select muxes | delay equality of all phase paths; loading of the phase source | — | unequal loading or unequal mux delay = phase-spacing error → DNL spikes at boundaries | all phases see equal load in every code; boundary DNL ≤ 0.5 LSB |
| Output buffer / limiter | converts amplitude variation into phase error (AM-to-PM) | more gain: squares up small amplitudes | bandwidth-limited buffer adds code-dependent delay | delay vs input amplitude flat (check at min-amplitude code) |
| Duty-cycle corrector | duty after the PI and converter | — | its loop must be slower than code changes | duty 50 ± 1 % at every code |
| Quadrature generator / QEC trims (upstream) | I/Q spacing at the mixer inputs | — | error appears as a 2- or 4-segment periodic INL | phase spacing error ≤ 1 % UI at the mixer inputs, measured with PI loading |

**Tuning order (uniform steps in every corner)**
1. Measure the **input phase spacing at the mixer inputs**, with the PI connected, at all corners. Fix spacing first: no mixer tuning can repair a 3° I/Q error.
2. Set the edge-time ratio at the fast corner; check amplitude and jitter at the slow corner.
3. Sweep all codes at TT, FF, SS, FS, SF, VDD ±10 %, temperature extremes → `analog_calc.py dnl ... --wrap <T_clk> --full-circle --increasing --unit s` for each → table of max DNL/INL per corner.
4. Look at the INL shape (see recipes), fix the cause, repeat.
5. Monte Carlo for unit mismatch and boundary DNL.
6. Jitter, supply sensitivity, glitch-free code stepping.
7. Remaining systematic INL (same shape in all corners): correct with sine-weighted units or a code look-up table.

**Recipes: read the INL shape**

| INL / step pattern | Cause | Fix |
|---|---|---|
| One large step at the middle of each segment, small steps elsewhere; worse at FF / high VDD | edges faster than the phase spacing (not overlapping) | slow the mixer inputs (starve or add C), raise C_mix, or use 8 phases |
| Smooth bow, largest steps at mid-segment (max/min ≈ 2), same in all corners | sinusoidal mixing with linear weights (theory: ±4.07° for 90° spacing) | sine-weighted units, look-up table, or 8 phases (±0.46°) |
| Good at TT, mid-code jump at FF, noisy/small amplitude at SS | edge time follows process instead of the period | bias the slew buffers from the PLL/DLL control voltage or a replica; calibrate the capacitor bank per corner |
| Step discontinuity exactly at segment boundaries | input phase-spacing error, mux path or load mismatch | quadrature correction, equal dummy loading, symmetric routing |
| Pattern repeats every other segment | duty-cycle error of the input clocks (0°/180° not exactly opposite) | duty-cycle correction before the PI |
| Random DNL, different per sample (MC) | unit mismatch | larger unit W·L; thermometer units |
| Phase moves with supply | CMOS PI delay sensitivity | regulated supply, CML PI |
| Runt pulse when the code changes | weights or mux switched during an output edge, or more than one unit toggling out of order | synchronize updates, thermometer coding, switch muxes only at zero weight |

## Testbench and measurements

| Metric | How |
|---|---|
| Phase vs code | transient, one run per code (or step the code slowly): `cross(VT("/pi_out") <VDD/2> <n> "rising") - cross(VT("/ref") <VDD/2> <n> "rising")` after settling → CSV `code,value` → `analog_calc.py dnl` |
| Amplitude and duty cycle vs code | at the mixer node and after the buffer |
| Input phase spacing | cross-time differences between the phases at the mixer inputs, PI connected |
| Edge time at the mixer inputs | 10–90 % time vs Δt, each corner |
| Jitter | `pss` + `pnoise` (jitter) at codes 0, mid-segment, boundary |
| Supply sensitivity | phase shift for ±10 mV supply; and a supply tone → output phase modulation |
| Code-step behaviour | step the code by ±1 and across a boundary while running: period of each output cycle (no cycle shorter than T − 2·LSB) |
| Mismatch | MC (classic spectre) of the full code sweep (reduced: a few codes per segment + boundaries) |
| Frequency range | repeat at min and max clock rate (Δt changes) |

## Sanity ranges (bench bug if outside)

- Total phase range over all codes ≠ one clock period (±1 LSB) → segment mapping wrong or a phase input mis-wired.
- INL far better than the theoretical sinusoidal value with sine inputs and linear weights → reading the mux-selected phase, not the mixed output.
- Phase decreases with code in one segment → that segment's weight polarity or mux order is reversed.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| INL fails at FF only | t_edge/Δt | slower edge, tracking bias | jitter at SS |
| INL fails at low clock rate | Δt grew, edges no longer overlap | per-rate slew setting, 8 phases | calibration |
| Jitter too high | slew at the mixer and buffer inputs, bias noise | faster edge (trade INL), more current | power, INL |
| CDR sees periodic DJ | boundary DNL, I/Q error | QEC, loading symmetry | — |
| Amplitude dips at mid-code → duty or delay shift | buffer AM-to-PM | more limiter gain/bandwidth; 8 phases | power |
| Steps OK statically, glitch dynamically | update timing | synchronized, thermometer updates | logic |

## Trade-offs

Linearity vs jitter (edge time); power vs process-independence (CML vs CMOS); number of phases vs clock distribution cost; raw linearity vs calibration (look-up table).

## Worked example (half-rate clock 12.5 GHz for 25 GBd, T = 80 ps, 128 steps per period)

LSB = 80 ps/128 = 0.63 ps (= UI/64). Four phases → Δt = 20 ps, 32 steps per quadrant → sinusoidal-mixing INL ±4.07° = ±0.90 ps = **±1.45 LSB: fails a 1 LSB target** → use 8 phases (Δt = 10 ps, INL ±0.46° = ±0.10 ps = ±0.16 LSB) or sine-weighted units. Edge time target at the mixer = 1.2 × 10 ps = 12 ps (10–90 %) at FF. A 1° phase-spacing error (0.22 ps) adds a 0.36 LSB boundary step.
