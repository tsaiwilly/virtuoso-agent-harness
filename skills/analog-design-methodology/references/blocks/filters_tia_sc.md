# Filters and current-input stages: TIA, Active-RC, Gm-C and Switched-Capacitor

Devices: **TIA** (input capacitance `C_in` from photodiode/sensor/pad, core amplifier `OTA`, feedback resistor `R_f` and phase-lead capacitor `C_f`); **Active-RC Biquad** (Tow-Thomas / Rauch op-amps, matched `R` and `C` arrays); **Gm-C Filter** (linearized transconductors `G_m` + integrating caps `C` + master-slave `f_0` tuning loop); **Switched-Capacitor (`SC`) Integrator** (two-phase non-overlapping clocks `phi1, phi2` with early bottom-plate phases `phi1e, phi2e`, sampling cap `C_s`, integrating cap `C_i`, `OTA`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Photodiode, ToF/LiDAR, MEMS capacitive/current sensor, or current-output DAC/mixer needing low input impedance and low current noise → **Shunt-feedback TIA** | High-impedance voltage sensor → instrumentation / low-noise voltage OTA |
| High linearity (`IIP3 > +20 dBm`, `THD < -70 dB`), rail-to-rail swing, moderate cutoff `f_0 <= 50 MHz` (`GBW_oa >= 10..20 * Q * f_0`) → **Active-RC filter** (Tow-Thomas for orthogonal `f_0`/`Q` tuning; Rauch for 1-op-amp power saving) | Cutoff `f_0 >= 50 MHz – 2 GHz` where op-amp loop gain collapses → **Gm-C filter** |
| High-frequency continuous-time filtering / equalization (`50 MHz – multi-GHz`), electronically tunable via bias current / cap bank → **Gm-C filter** | Large blockers / strict `THD < -60 dB` at low supply → Active-RC |
| Exact corner-invariant frequency ratios set purely by `f_clk * (C_s / C_i)` (`+-0.1 %` without RC trim), discrete-time anti-aliasing / ΔΣ / SC PGA → **Switched-Capacitor (`SC`)** | Unfiltered out-of-band blockers above `f_s / 2` (causes aliasing) or `kT/C` switching spikes intolerable → Continuous-time Active-RC |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| TIA transimpedance `Z_T(0)` & `-3 dB` BW | `1 kOhm – 1 MOhm`, `1 MHz – 10 GHz` | Bandwidth scales as `sqrt(GBW_oa / (2*pi*R_f*C_in))` (transimpedance limit) |
| TIA input-referred current noise | `0.5 – 20 pA/sqrt(Hz)` | Low freq: `sqrt(4kT/R_f)`; high freq: **`v_n,oa * 2*pi*f * (C_in + C_f)` (`f^2` noise power)** |
| Active-RC `THD` / `IM3` | `-65 to -90 dBc` | Requires `LG(f_0) = GBW_oa / (Q_filt * f_0) >= 10..20`. Finite `GBW_oa` causes **Q-enhancement** (peaking ↑) unless phase-lead compensated. |
| RC absolute spread across PVT | `+-20 to +-35 %` (`R_min*C_min` to `R_max*C_max`) | Every CT Active-RC filter with `< +-5 %` cutoff spec **must** include a `4–6 bit` binary/thermometer `C`-bank (and RC calibration). |
| SC integrator accuracy | Gain error `< 1 / A_0`, settling `< 0.05 %` | Requires `GBW_oa * beta >= (5..8) * f_s / pi` during `phi2` charge transfer (`beta = C_i / (C_s + C_i + C_p)`) |

## Key equations

- **TIA closed-loop poles, bandwidth & Butterworth `C_f` (`C_in` = photodiode + pad + `C_gs1`):**
  Without `C_f`, `C_in` and `R_f` create a feedback pole `1/(2*pi*R_f*C_in)` right inside the loop → `PM -> 0` (severe ringing). Adding `C_f` places a loop-gain lead zero:
  - Optimal maximally flat (`zeta = 0.707`, `0.00 dB` peaking) feedback cap: `C_f,opt = sqrt(C_in / (pi * R_f * GBW_oa))`.
  - Resulting `-3 dB` TIA bandwidth: `f_-3dB ~= sqrt(GBW_oa / (4*pi * R_f * C_in))`.
  - Input-referred current noise PSD: `i_n,in^2(f) = 4kT / R_f + i_n,gate^2 + v_n,oa^2 * (1/R_f^2 + (2*pi*f*(C_in + C_f))^2)`. **Match `C_gs1` of the TIA input FET (`~ 0.3..0.5 * C_pd`, capacitive noise matching): making `W_1` wider than `C_pd` raises `(C_in + C_f)` faster than `v_n,oa` drops (`1/sqrt(W_1)`), making high-frequency noise WORSE.**
- **Tow-Thomas 2nd-order Active-RC biquad (lossy integrator `R_Q || C_1` + lossless integrator `C_2` + inverter):**
  `w_0 = 1 / sqrt(R_1 * R_2 * C_1 * C_2)`, `Q = R_Q / R_1` (when `R_1 = R_2 = R` and `C_1 = C_2 = C`: **`R_Q` tunes `Q` independently of `w_0`, and `R_in` tunes DC gain `R / R_in` independently of both.**).
  Finite op-amp `GBW_oa = w_u` shifts effective `Q_actual ~= Q / (1 - 2 * Q * w_0 / w_u)` (**Q-enhancement → oscillation if `w_u < 2 * Q * w_0`!**; cancel phase lag with a small phase-lead cap across the coupling resistor).
- **Gm-C biquad:** `w_0 = sqrt(Gm1 * Gm2 / (C_1 * C_2))`, `Q = sqrt(Gm1*Gm2*C_1/C_2) / Gm_damping`. Linear input range of an undegenerated pair is `~ V_ov = 2/(gm/ID)`; source degeneration `R_deg` extends linear range to `~ I_tail * R_deg`.
- **Switched-Capacitor parasitic-insensitive stray-free integrator (`bottom-plate sampling`):**
  `H(z) = -(C_s / C_i) * z^-1 / (1 - z^-1)` (inverting) or `+(C_s / C_i) * z^(-1/2) / (1 - z^-1)` (non-inverting).
  **Clock phasing rule (NON-NEGOTIABLE):** the ground/Vcm reference switch at the OTA summing-side ("bottom" / virtual-ground) plate **`phi1e` MUST open `50–200 ps` BEFORE** the input-side switch `phi1` opens. Because `phi1e` sits at constant `V_cm`, its channel charge injection `Q_inj(V_cm)` is **signal-independent** (constant offset, canceled differentially), and once `phi1e` is open, opening `phi1` has an open circuit on the other side of `C_s` so no signal-dependent charge enters `C_s`.

## Sizing procedure

1. **For TIA — solve exact loop & noise corner first (`analog_calc.py nodal --mode tia`):**
   ```text
   python <skill>/scripts/analog_calc.py nodal --mode tia --cin 1p --rf 20k --gbw 400e6 --a0-db 60 --vn-oa 3n
   ```
   - Pick `R_f` as large as headroom (`I_pd,max * R_f < V_swing_max`) and `GBW_oa` allow (larger `R_f` lowers `4kT/R_f` thermal noise. Never use a small `R_f` followed by a noisy post-amp if `GBW_oa` can support a larger `R_f`).
   - Size the OTA input FET so `C_gs1 ~= 0.3..0.5 * (C_pd + C_pad)` (`gm/ID = 14–18`, `L = 1–2 * Lmin`). Check self-resonance & peaking (`<= 0.5 dB` for clean pulse/NRZ eye without ISI).
2. **For Active-RC Biquad:**
   - Pick unit `C` (`0.5–5 pF`) from `kT/C` / thermal noise budget (`v_n,filt^2 ~ Q * kT / C`); solve `R = 1 / (2*pi*f_0*C)`.
   - Split `C` into fixed `C_min` (`~ 60 %`) + `5-bit` binary switched `C`-bank covering `+-35 %` `RC` PVT spread (`switch` placed on the **op-amp virtual-ground side**, never the high-swing output side, so switch `R_on` nonlinearity and `C_db` are suppressed).
   - Size op-amps with `GBW_oa >= max(15 * f_0, 4 * Q * f_0)` and output stage able to source `I_peak = V_pk * (1/R + 1/R_Q + 2*pi*f_0*C)` without slewing.
3. **For SC Integrator:**
   - Pick `C_s` from `2 * kT / C_s` (sampling phase `phi1` + transfer phase `phi2` both contribute `kT/C` noise), then `C_i = C_s / gain_step`.
   - Compute feedback factor during `phi2`: `beta = C_i / (C_i + C_s + C_in,ota)`. Size OTA `gm1` so closed-loop `tau = 1 / (2*pi * beta * GBW_oa)` settles `(B + 2)*ln(2)` time constants inside `0.4 / f_s`, and `I_tail / C_load,eff` avoids slewing.

## Device-by-device tuning

| Element / Device | Bias / Type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `R_f` (TIA feedback) | passive | `Z_T(0)`, low-freq thermal noise `4kT/R_f` | `Z_T ↑`, thermal noise ↓ | `f_-3dB ↓` (`1/sqrt(R_f)`), DC overload at high `I_pd`. Add overload clamp/AGC | `I_pd,max * R_f` hits swing limit |
| `C_f` (TIA lead cap) | passive | TIA damping `zeta`, overshoot/ISI | `peaking ↓`, `PM ↑` | `f_-3dB ↓` (`<= 1/(2*pi*R_f*C_f)`) | peaking `<= 0.3 dB` (`zeta ~ 0.707`) |
| `M1` (`TIA` input FET) | current-defined | `v_n,oa` & input `C_gs1` | `v_n,oa ↓` until `C_gs1 ~ C_pd`, **then total `v_n*w*C_in` noise RISES.** | `C_in ↑` → `f_-3dB ↓` | `C_gs1 ~= 0.4 * (C_pd + C_pad)` |
| `OTA` `GBW_oa` in Active-RC | closed-loop | `Q` accuracy (prevents Q-enhancement), `IM3` at `f_0` | `Q` error ↓, `THD/IM3` improves `~20 dB/dec` of loop gain | static power ↑ | `GBW_oa >= 15 * Q * f_0` (or add phase-lead `C_c`) |
| `C_bank` switches (Active-RC) | CMOS / NMOS at `V_cm` | cutoff trim range & filter `Q` loss | `R_on ↓` → parasitic series zero/loss ↓ (`Q` preserved) | `C_off` parasitic ↑ → limits max `f_0` (`C_on/C_off` trade-off) | `2*pi*f_0*C_unit*R_on < 1 / (10 * Q)` |
| `phi1e / phi2e` non-overlap & early edge (SC) | clock generator | `THD`, charge-injection cancellation, prevents shoot-through charge loss | cleaner switching, zero charge sharing between `phi1` and `phi2` | eats `2 * t_nonoverlap` out of OTA settling window `T_s/2`. | `t_nonoverlap = 3..5 %` of `T_s/2` |

**Tuning order**
1. DC operating point & output common mode (`CMFB` stable, virtual ground within `+-5 mV` of `V_cm`).
2. Loop stability (`stb` with feedback closed, or `analog_calc.py nodal` for TIA: zero RHP poles, peaking within spec).
3. Cutoff `f_0` / `-3 dB` bandwidth and `C`-bank coverage across `(SS + R_max*C_max)` and `(FF + R_min*C_min)`.
4. Two-tone `IM3` / full-swing `THD` (verify op-amp output current `I_out_pk < 0.7 * I_bias_out`).
5. Integrated input-referred noise (`noise` for CT; `pss` + `pnoise` `sampled`/`timedomain` for SC — **never use plain AC `.noise` on a switched-capacitor circuit because `kT/C` folds `f_s` Nyquist zones.**).

**Recipes**
- **TIA pulses show `25 %` overshoot / ringing:** `C_f` is below `sqrt(C_in / (pi*R_f*GBW_oa))` (or parasitic bondwire inductance `L_bw` resonates with `C_pd`). Increase `C_f` by `1.4x`, and damp bondwire with `5–15 Ohm` series or T-coil.
- **Active-RC biquad peaks `+4 dB` higher than designed `Q` at `SS_hot`:** finite `GBW_oa` phase lag causes Q-enhancement. Either raise `OTA` `gm1`, or place a small phase-lead capacitor `C_lead ~= 2 / (2*pi * GBW_oa * R)` in parallel with the inter-integrator resistor.
- **SC integrator shows `-45 dB` `HD3` even with huge OTA gain:** check `phi1e` vs `phi1`. Either `phi1` is opening *before* `phi1e` (dumping signal-dependent `Q_ch(V_in)` onto `C_s`), or `phi1` and `phi2` overlap for `20 ps` discharging `C_i`.

## Testbench and measurements

Bench A — **TIA (`isource` + `C_pd` at input) / Active-RC (`vsin` two-tone + AC + `noise`) / SC (`pss` + `pac` + `pnoise`):**
| Metric | How |
|---|---|
| TIA `Z_T(f)`, `-3 dB` BW, peaking, `i_n,rms` | AC `1 A` current source in parallel with `C_pd` → `20*log10(abs(V(out)))`; `.noise` referred to `I_in` → `analog_calc.py noise tia_in.csv` |
| Active-RC `f_0`, `Q`, `IM3` / `IIP3`, `RC` bank range | AC at `code = 0, mid, max` across `R/C` corners; two-tone tran near `f_0` (`f_1, f_2` inside passband, or out-of-band blocker test) |
| SC frequency response & folded noise | Spectre **`pss` (`fund = f_s`) + `pac` + `pnoise`**. Plain `.ac` sees open switches; plain `.noise` misses `1/(f_s*C_s)` noise folding. |

## Sanity ranges

- TIA input-referred current noise rises `20 dB/decade` at high frequency → **physically normal** (`v_n,oa * 2*pi*f * C_in` term), NOT a simulator bug; check whether the `f^2` corner sits safely near `f_-3dB`.
- SC `.ac` gain equals `-80 dB` → switches cannot clock in `.ac`. Use `pss` + `pac` (or transient sine + FFT).
- Active-RC `f_0` shifts `30 %` between corners with fixed `R, C` → normal process spread; proves why the tunable `C`-bank is mandatory.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| TIA oscillates when photodiode `C_pd` is connected | `stb` phase margin with `C_pd` present (`C_f` missing or too small) | Set `C_f = sqrt(C_in / (pi*R_f*GBW_oa))` | `-3 dB` BW settles cleanly to flat response |
| TIA clips on strong optical input (`I_pd,DC` saturates `R_f`) | DC output voltage `V_cm - I_pd,DC * R_f` | Add DC-cancellation servo loop or automatic shunt FET clamp across `R_f` | Low-freq cutoff `f_low` added |
| Active-RC `THD` degrades sharply at full swing | Op-amp output-stage current `I_pk = V_pk / (R || Z_C)` exceeding `I_bias`. | Raise output-stage bias current (or use Class-AB output stage) | Power ↑ (Class-A) |
| Gm-C `f_0` drifts `25 %` over temperature | `gm` tracks temperature (`1/T` in weak inv.) | Lock `G_m` bias to a master-slave Gm-C PLL/DLL or constant-`R_ext` reference | Tuning-loop area/power |

## Trade-offs

In a TIA, larger `R_f` gives better low-frequency sensitivity (`sqrt(4kT/R_f)`) **at the cost of lower bandwidth (`1/sqrt(R_f)`) and smaller dynamic overload current (`V_swing/R_f`)**. In Active-RC, lower `R` (larger `C`) lowers resistor and op-amp thermal noise **at direct cost in op-amp output current (`V/R`) and capacitor area**. In SC, faster `f_s` relaxes anti-aliasing **at linear cost in OTA `GBW` and switch clock power**.

## Worked example

**Target:** Photodiode TIA with `C_in = 1.0 pF` (`0.8 pF` PD + `0.2 pF` input/pad), `R_f = 20 kOhm` (`86 dBOhm`), core op-amp `GBW = 400 MHz`, `A0 = 60 dB`, `v_n,oa = 3 nV/sqrt(Hz)`, maximally flat response (`peaking < 0.2 dB`).
1. Run `python <skill>/scripts/analog_calc.py nodal --mode tia --cin 1p --rf 20k --gbw 400e6 --a0-db 60 --vn-oa 3n`:
   - Optimal Butterworth `C_f = 199.5 fF`.
   - `Z_T(0) = 19.98 kOhm` (`86.0 dBOhm`), `-3 dB` bandwidth `= 50.8 MHz`, peaking `= 0.00 dB` (`zeta = 0.71`).
   - `R_f` thermal noise `= 910.4 fA/sqrt(Hz)`; `v_n,oa * 2*pi*f*(C_in + C_f)` overtakes `R_f` thermal noise at `40.3 MHz` — right near the upper passband edge.
