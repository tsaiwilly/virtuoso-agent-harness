# Topology invention & closed-loop self-optimization

A human expert remembers known schematics; an **expert-level design agent** understands *why* a circuit hits a physical conservation wall, applies **orthogonal structural operators** to invent or hybridize a better topology, proves every invariant with deterministic calculators before running SPICE, and updates its own physical priors from every simulation discrepancy.

Read [references/foundations/circuit_reasoning_engine.md](circuit_reasoning_engine.md) first; use this protocol whenever standard textbook topologies fail simultaneously tight power, noise, speed, swing, or channel-loss targets.

## 1. Diagnose the exact physical conservation wall first

Never invent complexity for its own sake. Write down which fundamental trade-off blocks the baseline circuit:

| Physical wall | Symptom in baseline topology | Why tuning W/L/I alone cannot beat it |
|---|---|---|
| **Wall A — Transconductance efficiency (`gm / I_dd <= q / (n·kT)`)** | Thermal noise or `GBW / Power` misses by `2–4x` even at `gm/ID = 22` | A single-sided MOS wastes half the supply current path (load FET burns `I_D` without contributing signal `gm`, or `C_x` discharges fully every cycle) |
| **Wall B — Gain × Swing (`Σ V_dsat <= V_DD - V_swing`)** | Cascode gives gain but crushes swing at a low supply; 2/3-stage gives swing but forms an RHP / resonant pole pair | Stacking adds `r_o` vertically (`eats V_DD`); cascading adds stages horizontally (`multiplies phase lag`) |
| **Wall C — Bandwidth × Capacitance (`f_-3dB = 1 / (2π·R·C_par)`)** | a high-baud-rate pad/ESD node (a few hundred fF) or mux node (`self-loaded C_self/C_tot > 0.6`) hits an `f_T` wall | Widening transistors scales `gm` and `C_self` together — pole stops moving. |
| **Wall D — Feedback Latency (`t_clk→Q + t_settle <= 1 UI`)** | `h_1` DFE or SAR bit loop fails at a UI of a few ps (very-high-rate PAM4) | Causality forbids shrinking `1 UI`; transistor `f_T` bounds regeneration `tau_reg` |
| **Wall E — Linear Boost == Noise Enhancement (`||w_FFE||^2`)** | `30–40 dB` Nyquist channel loss: linear CTLE/FFE opens the eye slightly while amplifying noise by well over `10 dB` (`BER > 1e-3`) | Inverting a deep spectral notch linearly amplifies high-frequency noise 1:1 |
| **Wall F — Frequency-Multiplication Noise (`N^2` in PLLs)** | a high multiplication ratio (`N ~ 100–200`) from a low-MHz reference: CP/PFD noise multiplied by `20*log10(N)` (`RJ > 200 fs`) | Dividing VCO phase by `N` before comparison divides phase-detector gain by `N` |

## 2. The 12 Orthogonal Structural Operators (generalizing one fix to many walls)

Most major circuit advances are a clean composition of one or more of these **structural operators**. Match the operator directly to the wall above:

1. **Operator O1 — Complementary Current Reuse (`2x Gm/Idd`)** → *breaks Wall A*:
   - Stack NMOS + PMOS driven by the same AC input (inverter-based gain stages in a CTLE or TIA, current-reuse CG/CS LNA, CMOS LC VCO, floating inverter amplifier `FIA`).
   - *Mandatory companion:* raw `PSRR` drops toward `0 dB` → pair with a **replica-biased LDO** (`Cost: ~100 mV` headroom) or **floating reservoir capacitor (`FIA`)**.
2. **Operator O2 — Idle-Branch Signal Recycling (`(1+K)/2` boost)** → *breaks Wall A & Slew*:
   - Find high-current bias sinks/sources that carry **zero AC signal** (`M3/M4` in a Folded Cascode), split the input pair in half, and turn the idle sink into a `1:K` cross-coupled signal mirror (recycling folded cascode: `(1+K)/2` more `G_m` and about `K`× the slew rate at the same power, `analog_calc.py rfc`).
   - *Mandatory companion:* check mirror pole `f_T,mir / (1 + K) >= 3 * UGF` (`analog_calc.py rfc`) and insert cascode `V_DS`-equalizer FETs.
3. **Operator O3 — Reactive Capacitance Absorption (`T-Coil / Series-Shunt Peaking / Artificial T-Line`)** → *breaks Wall C*:
   - Turn lumped `C_pad` / `C_mux` from an RC low-pass pole into a constant-resistance **bridged T-coil (up to `~2.8x` BW)** or a multi-section LC transmission line: split a lumped pad or driver capacitance with a distributed or T-coil network, or resonate a long clock-distribution wire with a shunt inductor.
   - *Mandatory companion:* check group-delay ripple (`zeta ~= 0.866` Bessel target for PAM4, `serdes_calc.py tcoil`) so peaking doesn't create un-cancellable pre-cursor ringing.
4. **Operator O4 — Speculative Loop Unrolling & Merging** → *breaks Wall D & Wall C*:
   - Replace `1-UI` analog feedback settling with parallel pre-computed thresholds + digital mux (loop-unrolled first DFE tap, loop-unrolled asynchronous SAR with one comparator per bit), or merge the last serializer stage into the driver so no full-rate pre-driver node remains.
   - *Mandatory companion:* calibrate the `2^k` parallel comparator/path offsets so speculation mismatch doesn't eat the eye.
5. **Operator O5 — Partial-Response Spectral Shaping (`1 + α·D` + reduced-state `MLSD`)** → *breaks Wall E*:
   - Stop fighting a deep Nyquist channel notch with brute-force high-frequency boost. Place an intentional equalizer target zero `(1 + alpha * z^-1)` matching the channel roll-off, then let a reduced-state sequence detector (`MLSD`) decode the sequence energy (`serdes_calc.py mmse --cursors <h> --alpha 0.75`).
6. **Operator O6 — Sub-Sampling & Harmonic Waveform Shaping (`ISF` minimization)** → *breaks Wall F & Phase Noise*:
   - Compare undivided VCO zero-crossings directly (`SSPLL` / reference-sampling PLL, `serdes_calc.py sspll`), and shape `2*f_0` tail / `3*f_0` class-F tank harmonics to flatten crossings when noise is injected.
   - *Mandatory companion:* add a **dead-zone FLL** so sub-sampling never locks to `(N +- 1) * f_ref`.
7. **Operator O7 — Floating-Capacitor / Dead-Zone Dynamic Domain** → *breaks Wall A & Wall B*:
   - Power an inverter core from a precharged floating capacitor (`FIA`: high dynamic `gm/ID`, zero CMFB, `V_icm`-invariant) or split a ring oscillator with a PVT-tracking dead-zone (ring amplifier: rail-to-rail swing + high subthreshold settled `r_o`).
8. **Operator O8 — Auxiliary Feedforward Noise/Distortion/Crosstalk Cancellation** → *breaks Wall A & Linearity*:
   - Exploit opposite-sign noise vs same-sign signal at two nodes (`noise-canceling CG-CS LNA` with `A_CS = 1 + R_L/Z_0`, `analog_calc.py lna --mode nc-cg`; active-feedforward LDO zero canceling `p_out`; a capacitive (derivative) crosstalk canceller between parallel single-ended lanes; a feed-forward path from a supply sensor to a clock-delay trim that cancels supply-induced jitter).
9. **Operator O9 — Constant-Slope Pedestal Separation (Time-Domain Linearization)** → *breaks `DTC` & `PI` Nonlinearity Wall*:
   - Never slice a waveform whose `dV/dt` varies with digital code. Split ramp generation into a **code-linear voltage-pedestal window** followed by a **strictly code-invariant constant-slope crossing window** (a constant-slope DTC in a fractional-N PLL, `serdes_calc.py fracpll`; an integrating phase interpolator that ramps a capacitor from square-wave clock phases, `serdes_calc.py cdrpi --pi-mode integrating4`).
   - *Mandatory companion:* make the supply charge drawn per cycle independent of the code (so the spur does not move with code) and restore the duty cycle after the interpolator.
10. **Operator O10 — Common-mode `2f₀` resonance & supply-pushing null** → *breaks Oscillator `1/f³` & `FoM` Wall*:
   - Add a **common-mode tank resonance at `f_CM == 2 * f_0`** to a class-F (`3 * f_0` differential peak) tank (`analog_calc.py vco --class-mode f23`): no tail current source is needed, Groszkowski reactive pushing and the ISF DC term `c_0` fall (lower `1/f³` corner), and a calibration or background servo that drives `df_0 / dV -> 0` holds the null across PVT. When the single-core `L_tank` gets too small for a good `Q`, couple several cores (`-10*log10(N_core)` dB PN) and add mode-rejection resistors so only the in-phase mode can start.
11. **Operator O11 — Periodic Edge Reset (`MDLL` / injection locking) + offset-free frequency tracking** → *breaks the Gardner `f_ref / 10` Bandwidth Wall*:
   - Replace or pulse-align every `N`-th oscillator edge directly with a clean crystal reference, so a ring VCO's accumulated jitter is reset each reference cycle (`serdes_calc.py ilcm`).
   - *Mandatory companion:* in LC tanks inject so the oscillation amplitude never collapses, and keep the free-running frequency error small with an offset-free (chopped or auto-zeroed) frequency-tracking loop, so the `f_ref` spur stays inside its budget (`serdes_calc.py ilcm`).
12. **Operator O12 — Low-Latency Proportional Path & Feedforward Jitter Subtraction** → *breaks `CDR` `JTOL`–`JTRAN`–`Dither` Wall*:
   - Route `CDR` proportional votes directly to a `1–2 UI` analog/varactor/local-delay path (bypassing the long deserializer latency of the digital path restores phase margin and cuts dither) while keeping `Ki` in the digital PI; in a retimer, optionally subtract the recovered low-frequency phase on the TX side to attenuate transferred jitter (`serdes_calc.py cdrpi --baud 25e9 --prop-latency-ui 2 --retimer-atten-db 6`).

### How to beat a target metric

When given a target metric or a baseline circuit to beat, run this **4-step synthesis audit**:
1. **Deconstruct its residual bottleneck** using `analog_calc` / `serdes_calc` (`tiadc`, `sspll`, `fracpll`, `ilcm`, `cdrpi`, `vco`): identify which single term contributes `> 40 %` of total noise, spur, power, or area (e.g., *an SSPLL limited by reference-buffer thermal noise, or a class-F VCO whose `1/f³` degrades at band extremes because `C_CM` is fixed*).
2. **Compose an orthogonal operator from `O1–O12` that targets ONLY that dominant term** (e.g., sample the reference on both edges in the phase detector to lower the reference-path noise, co-switch `C_CM` with the band word or a `df_0/dV_DD == 0` dither loop, or shrink the `DTC` range by choosing among several VCO phases).
3. **Add the operator's mandatory companion guard** (e.g., a reference duty-cycle corrector for a both-edge detector, `R_mode` for multi-core VCO, dummy charge equalizer for `DTC`) so secondary spurs/modes cannot appear.
4. **Prove Pareto dominance in Spectre (`spec_check.py compare`)**: the upgraded circuit must beat the baseline simultaneously on its bottleneck metric (`>= 2–3 dB` FoM / jitter / spur) **without** violating any hard stability, startup, oxide-stress (`V_max`), or `MC` yield gate.

## 3. Safe Topology Synthesis Protocol (How to invent & verify a hybrid without hallucinating)

When synthesizing a custom or hybrid topology (e.g., *an inverter-based gain stage with an active-inductor PMOS load*, or *an FIA pre-amp + dynamic comparator inside a time-interleaved SAR*):

1. **Every new signal boost brings a companion failure mode** (listed under *Mandatory companion* above). Never apply an operator without adding its companion guard.
2. **Prove all 7 First-Principles Gates BEFORE drawing a transistor** ([references/foundations/circuit_reasoning_engine.md](circuit_reasoning_engine.md)):
   - KCL branch table + zero unservoed `[HIGH-Z]` nodes (`netlist_anatomy.py roles`),
   - Well/bulk legality (`standard NMOS bulk == VSS` unless deep-N-well explicitly available),
   - `analog_calc.py dcpath` at `V_DD,min` + `SS_cold`,
   - `analog_calc.py nodal` / `serdes_calc.py mmse` / `tiadc` / `sspll` quantitative superiority over the simpler baseline (`must beat baseline by >= 20 % power/area or >= 2 dB margin — else keep the simpler topology!`).
3. **Verify baseline vs hybrid on the IDENTICAL testbench** (`spec_check.py compare`): same stimulus, same `.s4p` channel, same `CL`, same PVT + `mc` mismatch conditions.

## 4. Autonomous Closed-Loop Self-Optimization Cycle

During any multi-turn design session, continuously sharpen your own accuracy in `design_state.md`:

1. **Predict → Simulate → Compute Signed Error (`spec_check.py pred`):** never discard a wrong prediction. Record *why* SPICE differed (e.g., *"assumed drain C_dd = 0.5 × C_gg at L = Lmin; the simulation implies about 0.7 × C_gg, so the output pole sits about 15 % lower"*).
2. **Update Local Process Calibration Constants in `design_state.md`:** feed the simulated `C_dd/C_gg`, `gamma_noise`, `A_VT`, `gm_gds@low_VDS`, and routing `C_wire` back into the next calculator call so iteration #2 lands within **`< 5–10 %`** of Spectre.
3. **Screen Nonlinear Couplings (`spec_check.py morris`):** when `sigma / mu* > 0.8` reveals two knobs strongly interact (e.g. `AFE peaking` and `DSP FFE alpha`, or `RNMC gm2` and `Cc2`), co-tune them as a coupled pair rather than oscillating one knob at a time.
4. **Pareto Trim (`S8`):** once all hard specs pass across worst-case PVT and `mc` (`spec_check.py yield`), harvest `OVER`-designed margins into lower power and area until every remaining degree of freedom sits cleanly on the Pareto frontier.
