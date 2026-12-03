# Transistor-level oscillators: LC VCO and Ring VCO

Devices: **LC VCO** (`MN1/MN2` cross-coupled NMOS pair, optional `MP1/MP2` complementary cross-coupled PMOS pair, tank inductor `L_tank` with `Q_L`, binary/thermometer switched-capacitor bank `C_bank` with bottom-plate/differential NMOS switches and high-R bias resistors, accumulation-mode MOS varactor `C_var`, tail/head current source `M_bias` + `2*f_0` tail noise filter `L_tail/C_tail`, replica amplitude detector + output buffer); **Ring VCO** (`N` delay stages — odd `N = 3, 5` single-ended CMOS/current-starved, or `N = 2, 3, 4` differential Maneatis/symmetrical-load stages with cross-coupled latch — driven by regulated supply `V_reg` or bias `I_ctrl` + rail-to-rail S2D/CMOS buffer).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Wireline SerDes (`>= 10 Gb/s`), RF LO, high-resolution ADC clock needing `RJ_rms < 300 fs` (`FoM = -182 to -193 dBc/Hz`) → **LC VCO** | Area must be `< 0.01 mm^2` (no spiral inductor allowed) or tuning range `> 2:1` (`0.5–5 GHz`) with relaxed jitter (`> 1–3 ps rms`) → **Ring VCO** |
| Low supply (`0.8–1.0 V`) where current reuse (`2x` `-gm` per `mA`) and symmetrical rise/fall (`lower 1/f^3 upconversion!`) matter → **Complementary CMOS LC VCO** | Highest tank swing (`> VDD`, up to `~1.6 * VDD` diff pk) at a given supply with top-connected center-tap inductor → **NMOS-only LC VCO** |
| Quadrature (`0/90/180/270 deg`) phases needed at moderate jitter & tiny area → **4-stage differential Ring VCO** | Ultra-low phase noise quadrature (`< 150 fs`) → LC VCO at `2 * f_0` + CML divide-by-2 (avoids IQ-VCO pulling/bimodality) |
| **Very low jitter (a few dB more `FoM` than class-B), a `1/f³` corner far below `1 MHz`, or Dual/Quad-Core scaling** → **Class-C / class-F / `2*f_0` CM-Resonant / Multi-Core VCO** ([references/blocks/vco_harmonic_multicore_classf.md](vco_harmonic_multicore_classf.md)) | Standard `150–300 fs` clock where single-inductor Class-B already meets margin → **this card** |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Tuning range `(f_max - f_min)/f_0` | LC: `15–35 %` (`4–6 bit` bank + small varactor); Ring: `50–200 %` | Keep LC `|K_vco|` small (`100–400 MHz/V`) via discrete bank. **Spec trap:** never apply a `TT` PVT-reserve surrogate (`f_max >= 1.2*f_0`) to `SS_hot` (double-counts corner shift); require `f_min(FF_cold) <= f_target,min` and `f_max(SS_hot) >= f_target,max`. |
| Adjacent-band overlap | `>= 1.5 – 2.0 x` continuous `V_ctrl` span vs discrete band step | Must hold across `SS_hot` to `FF_cold` + `C_min/C_max` without frequency dead zones. |
| Startup loop gain `g_neg * R_p,diff` | `>= 2.5 – 3.0 x` at worst corner (`SS_hot`, lowest `Q_tank`, highest cap code) | Maximum band code (`all caps ON`) has highest `C`, lowest `Z_0 = sqrt(L/C)` and lowest `Q_C` → **always check startup at max band code.** |
| Phase noise `@ 1 MHz` (10 GHz carrier) | LC: `-108 to -122 dBc/Hz`; Ring: `-82 to -96 dBc/Hz` | Check `FoM = L(df) - 20*log10(f0/df) + 10*log10(P_mW)`: LC `-180..-194`, Ring `-150..-166 dBc/Hz` |
| Supply pushing `K_vdd` | LC: `20–150 MHz/V`; Ring: `0.5–5 GHz/V`. | Ring VCO **must** sit under a dedicated high-PSRR LDO / supply-regulated control loop (`supply-regulated ring VCO`) |

## Key equations

- **LC tank impedance & startup (`R_p,diff` across differential tank nodes, `1/Q_tank = 1/Q_L + 1/Q_C`):**
  `f_0 = 1 / (2*pi*sqrt(L * C_tot))`, `R_p,diff = 2*pi*f_0 * L * Q_tank = Q_tank * sqrt(L / C_tot)`.
  Differential negative conductance: NMOS-only pair gives `g_neg = gm_n / 2`; complementary CMOS pair (`gm_n ~= gm_p = gm`) gives `g_neg = (gm_n + gm_p) / 2 ~= gm` (twice the `-gm` for the same tail current). Startup requires `g_neg * R_p,diff >= 2.5..3.0` at worst corner (`max band code`, `SS_hot`).
- **Current-limited vs voltage-limited swing & Leeson / Hajimiri-Lee phase noise:**
  - Differential peak tank amplitude: `V_diff,pk ~= (4/pi) * I_bias * R_p,diff` (CMOS) or `(2/pi) * I_bias * R_p,diff` (NMOS-only), clamped at the **voltage-limited boundary** (`~ V_DD` for CMOS; `~ 1.6 * V_DD` for center-tapped NMOS) where cross-coupled FETs enter deep triode at peaks and **load the tank `Q` while upconverting bias noise.** Optimal `FoM` sits right at the **knee between current-limited and voltage-limited regimes**.
  - `L(df) = 10*log10( (2*kT*F / P_sig) * (f_0 / (2*Q_tank*df))^2 * (1 + f_1/f3 / df) )`, `P_sig = V_diff,pk^2 / (2*R_p,diff)`.
  - **Hajimiri-Lee ISF `1/f^3` rule:** `1/f` flicker noise of the tail source and cross-coupled FETs upconverts into `1/f^3` phase noise through the **DC value `c_0` of the Impulse Sensitivity Function (waveform asymmetry)** and **Groszkowski harmonic current modulation**. Symmetrical rise/fall (`PMOS/NMOS gm` matched in CMOS LC VCO), large-`L` low-`gm/ID` tail mirror + heavy RC gate filter on the bias line + a **`2*f_0` tail capacitor** (`C_tail` at the common source node, filtering `2*f_0` thermal noise without killing output impedance if sized with tail inductor/resistor) cut `f_1/f3` by `5–10x`.
- **Switched-capacitor unit cell (`C_u` per side + differential switch `M_sw` between inner bottom plates):**
  - ON state (`V_sw_gate = VDD`): `Q_on = 1 / (2*pi*f_0 * (C_u/2) * R_on,diff)`.
  - OFF state (`V_sw_gate = 0`, inner nodes biased to `VDD` via large `R_bias >> 1/(w_0*C_par)` so `V_GS,off <= 0` even during negative tank peaks): residual capacitance is series `C_u` with switch `C_off` (`C_max / C_min` vs `Q_on` obeys constant `R_on * C_off = tau_sw` technology figure of merit).
- **Ring VCO (`N` stages, swing `V_sw`, load `C_L` per stage):** `f_0 = I_bias / (2 * N * C_L * V_sw)`. Minimum thermal phase-noise floor degrades linearly with `N` for single-ended rings (`L(df) ~ (8/(3*eta)) * (kT / P_dc) * (V_DD / V_sw) * (f_0 / df)^2`): use **fewest stages (`N = 3` or `4`)** and **maximum rail-to-rail swing**.

## Sizing procedure

1. **Run `analog_calc.py vco` to size tank/stages, startup `gm`, swing knee, `FoM` and bank overlap:**
   ```text
   python <skill>/scripts/analog_calc.py vco --mode lc --topology cmos --l 400p --f0 10e9 --ql 14 --qc 35 --ibias 2m --gmid 12 --vdd 1.0 --offset 1e6 --bank-bits 4 --f-range 0.25
   ```
   ```text
   python <skill>/scripts/analog_calc.py vco --mode ring --stages 4 --ibias 250u --cl 15f --vswing 0.7 --vdd 1.0 --offset 1e6
   ```
2. **LC VCO transistor & bank sizing:**
   - Pick lowest-loss symmetric center-tapped `L_tank` from EM/PDK (`Z_0 = w_0*L` around `20–45 Ohm` at `10–30 GHz` balances `R_p` vs tuning parasitic `C_fixed`).
   - Size `MN1/MN2` (and `MP1/MP2`) at `L = Lmin` (minimum `C_parasitic` → wider tuning range), narrow RF fingers (`w_f = 0.4–1 um` for low gate resistance), `gm/ID = 10–14` so `g_neg * R_p,diff >= 3.0` at **max band code, `SS_hot`** (including buffer + first-divider input load).
   - Size switched-cap bank (`4–6` binary bits, or `2` thermo MSBs + `3–4` binary LSBs) with **differential center switch**: one NMOS bridging the two inner nodes + two small pull-down/bias resistors biasing the inner nodes to `VDD` when OFF (halves switch `R_on` loss vs two ground switches).
   - Size varactor small enough that `|K_vco| * V_ctrl,usable ~= 1.6..2.0 * f_band_step`: **check the sign of `K_vco`** in open-loop sweep before closing the PLL ([references/serdes/pll.md](../serdes/pll.md)).
3. **Output buffer & isolation:** never drive a long clock tree or switching CML divider directly from the high-Q LC tank. Place an AC-coupled self-biased inverter or small high-`fT` CML buffer (`C_buf_in <= 5–10 %` of `C_tot`) right at the VCO output to prevent frequency pulling (`load pulling`).

## Device-by-device tuning

| Device / Element | Bias type | Mainly sets | W ↑ (or value ↑) | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `MN1/MN2, MP1/MP2` (cross-coupled core) | current-defined (`I_tail`) | startup `-gm`, `C_fixed` (`f_max`), `1/f^3` symmetry | `gm ↑` → safer startup; `C_fixed ↑` → **`f_max ↓` & tuning range shrinks.** | match `W_P / W_N` so tank DC sits at `VDD/2` (minimizes ISF `c_0` → lowest `1/f^3`) | `g_neg * R_p ~= 3.0` at worst corner |
| `I_tail` (`M_bias`) | current source | `V_diff,pk` swing, thermal `L(df)` | in current-limited region: `V_sw ↑` → **`L(df) ↓` (`6 dB` per `2x` until knee)** | past knee (`voltage-limited`): FETs enter triode → **`L(df)` degrades & power wasted.** | `V_diff,pk` reaches `0.85–0.95 * V_limit` |
| `M_bias` `L` & gate RC filter | mirror source | tail thermal & `1/f` AM-to-PM noise | longer `L` (`4–8 * Lmin`), lower `gm/ID` (`6–8`) + `R_filt*C_filt` on bias gate → **`L(100 kHz..1 MHz)` drops `5–12 dB`.** | tail `V_dsat` ↑ (watch headroom) | `M_bias` `< 10 %` of pnoise contributor table |
| `M_sw` (cap-bank switch) | digital gate (`0 / VDD`) | `Q_on` vs `C_off` (`tuning ratio`) | `W_sw ↑` → `R_on ↓` (`Q_on ↑`, better phase noise at high codes) | `C_off ↑` → **`f_max ↓`**, tuning range shrinks. | `Q_C,min >= 2.5 * Q_L` |
| `C_var` (MOS varactor) | `V_ctrl` vs `V_bias` | continuous `K_vco`, AM-to-PM conversion | larger `C_var` → wider band overlap | **`|K_vco| ↑`** → amplifies loop-filter/CP ripple & AM noise into FM spurs/jitter. | overlap `= 1.6..2.0x` worst-case band step |
| Ring delay-cell `W/L` & `N` | current/supply controlled | `f_0`, `K_vco`, `1/f^3` corner | larger `W*L` lowers `1/f^3` corner (`∝ 1/(W*L)`) at fixed `f_0` if `I` scales with `C`. | power ↑ linearly with `C_L` | `RJ_rms` inside PLL integrated budget (`serdes_calc.py pll`) |

**Tuning order**
1. Verify startup and steady-state swing (`tran` with `1–5 mV` initial kick or supply ramp, **no artificial steady AC drive.**) at `band = max_code`, `SS_hot`, `VDD_min`, with actual buffer/divider load attached.
2. Sweep all band codes (or `0, quarter, mid, 3/4, max` + adjacent boundary pairs) and `V_ctrl` across `[0.15*VDD, 0.85*VDD]` to verify `f_min .. f_max` coverage, **monotonicity**, **overlap >= 1.5x**, and **exact sign of `K_vco`**.
3. Sweep `I_bias` (3–5 points) in autonomous `pss` + `pnoise` to locate the current-to-voltage-limited **FoM knee**.
4. Read Spectre `pnoise` noise-summary table: suppress `M_bias` / varactor / amplitude-detector noise until cross-coupled pair + tank `R_p` dominate (`> 70 %`), and match `W_P / W_N` rise-fall symmetry to push down the `1/f^3` corner.

**Recipes**
- **Phase noise is `10 dB` worse at `band = 31` than `band = 0`:** bank switch `R_on` is degrading `Q_tank` (or OFF-state switch turns partially ON during negative tank swings). Widen `M_sw` by `1.5x` and verify OFF inner nodes are biased to `VDD` through high `R_bias` (`>= 20 kOhm`).
- **Tail / header bias mirror `> 80 %` of `pnoise` (& `R_filt * C_filt^2` trap):** a `1 : M` bias mirror multiplies diode/mirror noise power by `M^2` (`+12..16 dB` for `M = 4..6`). Lengthen mirror `L` (`8–16 * Lmin`), keep `M <= 2.5`, and add an `R_filt + C_filt` low-pass filter to the source rail (`VDD` for PMOS, `VSS` for NMOS). **Watch `R_filt` thermal noise:** above `f_p = 1/(2*pi*R_filt*C_filt)`, `S_v(f) ~= 4*k*T / ((2*pi*f)^2 * R_filt * C_filt^2)` — small `C_filt` (`1–2 pF` with `20 kOhm`) cuts MOS `1/f` noise (`1/f^3` drops `> 100x`) yet leaves `R_filt` at `80–90 %` of `L(1–10 MHz)`. Size `f_p <= 200–300 kHz` (`R_filt >= 60–90 kOhm`, `C_filt >= 8–10 pF`) until `R_filt < 15 %` in `results_to_csv.py pnoise` (`+10..12 dB` `FoM` gain at zero extra power).
- **Regulated-supply ring duty (`> 4 %`) & quadrature (`3–7°`) skew traps:** (1) Never drive a `VDD`-powered inverter (trip point `VDD/2`) directly from a ring that swings `0..V_SUP < VDD`: slicing at `VDD/2 != V_SUP/2` hard-limits pulse-width error before any AC coupling. Slice the ring output at the ring's own mid-level (power the isolation tap from `V_SUP`), then AC-couple into the `VDD`-referenced stage (`< 1.2 %` duty error). (2) In 4-stage quadrature rings, balance the `OUTP`/`OUTN` loads across the crossed link and add a matched dummy buffer on the Q tap whenever the I tap also drives a divider (`2x` vs `1x` fanout adds `~3°` I/Q skew).
- **PLL rails `V_ctrl` on lock attempt despite healthy VCO:** `K_vco` is negative (accumulation varactor control terminal on gate vs channel/source) while PFD/CP assumes positive `K_vco` (or parent schematic crossed PFD inputs) — verify open-loop `df / dV_ctrl` sign.

## Testbench and measurements

Bench A — **Autonomous `tran` + `pss` (oscillator mode) + `pnoise` (`pm` / `sources` phase noise):**
| Metric | How |
|---|---|
| Startup time, steady `f_0`, swing, duty | `tran` from small initial imbalance → `analog_calc.py clock vco_diff.csv --t-start <settled>` |
| Tuning curves, `K_vco` (with sign), overlap | Parametric sweep of `band_code` and `V_ctrl` → check `f(code, V_ctrl_max/min)` overlaps next code (`analog_calc.py dnl` on band centers) |
| SSB phase noise `L(df)`, `f_1/f3`, `RJ_rms`, `FoM` | Autonomous `pss` (`oscillator` node pair `outp, outn`, estimated `f_0`) + `pnoise` (`1 kHz .. 100 MHz`) → `results_to_csv.py pnoise` + `analog_calc.py jitter` + `analog_calc.py fom vco` |
| Supply pushing `K_vdd` & PSIJ | Sweep `VDD +- 5 %` in `pss` (`df_0 / dVDD`), and AC `xf`/`pxf` from `VDD` to phase |

## Sanity ranges

- `FoM` more negative than `-196 dBc/Hz` (LC) or `-170 dBc/Hz` (Ring) → **simulation setup bug** (reading voltage noise instead of phase noise in dBc/Hz, missing `2x` sideband factor, or noiseless ideal tank).
- Autonomous `pss` fails to converge ("oscillator amplitude too small" or subharmonic non-periodicity) → (1) **Never leave an active `/N` feedback divider connected during VCO `pss` at `fund = f_0`** (its `/N` state makes the true period `N / f_0`; replace the divider by its input capacitance `C_div,in` on the divider-input net for VCO `pss + pnoise`); (2) verify `tran` startup first and set `tstab` past envelope settling.
- Capacitively loaded regulated-`V_SUP` ring shows tighter header `|V_DS| - |V_DSAT|` in static `dcOp` than in transient → at `t = 0` (`dcOp`), stage MOM capacitors draw zero DC current (`I_dyn = 0`), so `V_SUP` sits `80–150 mV` higher than during steady oscillation (`I_ring ~= 1.15 * 2*N * C_node * V_SUP * f_0`). Verify header saturation at oscillating `V_SUP_avg` as well as `op_table.py`.
- Frequency jumps non-monotonically between code `15 -> 16` → MSB unit weight `< sum(LSB 0..14)` due to layout parasitic or missing dummy/unit scaling.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Fails to start at `SS_hot`, max band code | `tran` envelope & `R_p` at max `C_bank` | Raise `I_bias` or widen cross-coupled `MN/MP` (`g_neg * R_p >= 2.5`) | Power ↑ or `f_max` slightly ↓ |
| `L(1 MHz)` gets *worse* when `I_bias` is raised | Tank peak swing vs `VDD` (`FETs entering deep triode!`) | **Lower** `I_bias` back to the current/voltage-limited knee. | Saves power AND lowers PN. |
| Frequency gap between band `k` and `k+1` | `|K_vco| * dV_ctrl` vs `f(k) - f(k+1)` at `FF_cold` | Increase `C_var` width (`1.5x`) or add `1` extra bank bit (smaller step) | Slightly higher `|K_vco|` |
| High `1/f^3` corner (`> 1 MHz` in LC) | Waveform rise/fall symmetry & `M_bias` `1/f` contribution | Adjust `W_P / W_N` for `50 %` symmetry; lengthen `L` of `M_bias` & bias mirror | Area ↑ |

## Trade-offs

Wider tuning range requires either lower `C_fixed` (smaller core FETs → tighter startup) or larger switched/varactor capacitance (lower `Q_C` and higher `|K_vco|` → **worse phase noise and higher spur sensitivity**; `FoM_T` captures this `20*log10(FTR/10%)` trade). Raising `Q_L` improves both phase noise (`1/Q^2`) and power (`R_p ∝ Q`), making inductor Q and bank-switch `R_on * C_off` the fundamental limits of any LC VCO.

## Worked example

**Target (hypothetical):** `10 GHz` `1.0 V` complementary CMOS LC VCO, `25 %` tuning range (`4-bit` bank), `L = 400 pH` (`Q_L = 14`), `Q_C = 35`, `I_bias = 2 mA`.
1. Run `python <skill>/scripts/analog_calc.py vco --mode lc --topology cmos --l 400p --f0 10e9 --ql 14 --qc 35 --ibias 2m --gmid 12 --vdd 1.0 --offset 1e6 --bank-bits 4 --f-range 0.25`:
   - `C_tot = 633.3 fF`, `Q_tank = 10.0`, `R_p,diff = 251.3 Ohm`.
   - Startup `2.5x` needs `gm >= 9.947 mS`; `I_bias = 2 mA` (`1 mA/side` at `gm/ID = 12`) gives `gm = 12 mS` → **startup gain `3.02x`** (adequate margin for `SS_hot` + divider load; raise `I_bias` if the buffer load is heavy).
   - Swing is `640 mV` `[current-limited]` (`Leeson L(1 MHz) = -112.0 dBc/Hz`, `FoM = -189.0 dBc/Hz` at `2 mW`).
   - `16` bands give a `166.7 MHz` step → `1.6x` overlap requires `|K_vco| >= 444.4 MHz/V` (`266.7 MHz` of `K_vco * V_ctrl,usable`).
