# Precision & bio/sensor amplifiers: Chopper CCIA/CFIA, Auto-Zero and Neural AFEs

Devices: **Capacitively-Coupled Chopper Instrumentation Amplifier (`CCIA`)** (input chopper `CH_in` at `f_chop`, input & feedback MIM/MOM caps `C_in, C_fb`, core 2-stage / RFC OTA `G_m1 + G_m2` with Miller `C_m`, demodulating chopper `CH_out`, pseudoresistors `R_pseudo`, **Ripple Reduction Loop (`RRL`)**, **DC Servo Loop (`DSL`)**, and **Capacitive Impedance Boost Loop (`CIBL`)**); **Current-Feedback IA (`CFIA`)** (input transconductor `G_m,in` + feedback transconductor `G_m,fb` setting gain `(G_m,in/G_m,fb) * (1 + 2*R_1/R_2)` with `G_Ohm` input impedance); **Capacitive-Feedback Neural Amplifier** (`C_in / C_fb` capacitive feedback + MOS-bipolar pseudoresistor `R_p > 100 GOhm` without chopping when `f > 1 Hz`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Sensor bridge, current shunt, Hall sensor, EEG/ECG (`DC – 1 kHz`) needing **`< 1–5 uV` offset, `< 10 mHz` `1/f` corner, `> 110 dB` CMRR, and near-ideal `NEF`** → **Chopper `CCIA` (or `CFIA` when `Z_in > 100 MOhm` without `CIBL` is needed)** | Signal band is entirely above the `1/f` corner (`e.g. > 50 kHz`) → unchopped low-noise PMOS-input RFC/Miller OTA avoids chopper clock & ripple. |
| Action-potential neural spike recording (`300 Hz – 10 kHz`, rejecting `+-50 mV` electrode DC offset) at `< 2 uW/channel` → **Capacitive-Feedback Neural Amp** (`C_in / C_fb` + pseudoresistor) | Local field potentials (`0.5 – 300 Hz`) where `1/f` noise dominates → **Chopper `CCIA` + `DSL` + `RRL`** |
| Discrete-time / sampled sensor readout (`SC` ΔΣ front-end) needing offset & `1/f` cancellation without continuous-time chopper ripple → **Auto-Zero (`AZ`) / Correlated Double Sampling (`CDS`)** | Continuous-time ultra-low wideband thermal noise (`AZ/CDS` folds thermal noise by `~sqrt(2..3)` due to Nyquist aliasing; **chopping does NOT fold baseband thermal noise.**) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Residual input offset `V_os,res` | `0.2 – 5 uV` (chopped); `5 – 30 uV` (auto-zero) | Residual chopper offset comes from **clock charge-injection mismatch spikes** (`Q_inj * 2 * f_chop * R_source`) — minimize with tiny symmetric switches & dead-band demodulation. |
| Input-referred noise & `NEF` | `15 – 150 nV/sqrt(Hz)`, **`NEF = 1.5 – 3.8`** | Ideal subthreshold differential pair limit is `NEF ~= 2.0..2.9` (depending on `n`); `CCIA` approaches one diff pair when `C_in >> C_fb + C_p`. |
| Input impedance `Z_in` (CCIA) | Raw: `1 / (2*f_chop*C_in)` (`~2.5 MOhm`); with `CIBL`: **`0.2 – 2 GOhm`** | Dry bio-electrodes (`~1 MOhm`) attenuate signal unless `Z_in >= 100 MOhm`. |
| Output chopper ripple `V_ripple` | Raw: `50 – 500 mV` (!); with `RRL`: **`< 0.1 – 0.5 mV`** | Uncompensated `V_os1` upmodulated to `f_chop` integrates on `C_m` into a huge triangle wave that saturates the output. |
| Electrode DC offset tolerance (`DSL`) | `+-30 to +-100 mV` | Without `DSL`, `50 mV * 100x = 5 V` saturates a `1 V` amplifier. |

## Key equations

- **CCIA closed-loop gain & parasitic input-referred noise multiplication:**
  `A_cl = C_in / C_fb`; `v_n,in(f) = ((C_in + C_fb + C_p) / C_in) * v_n,Gm1(f_ + f_chop)` (where `C_p = C_gs1 + C_gd1 + C_wire`).
  **Optimal `G_m1` width law:** widening `M1/M2` at fixed `I_D` raises `g_m/I_D` only up to weak-inversion plateau (`~25 V^-1`), while `C_p ∝ W` keeps growing linearly. Stop widening when `C_p ~= 0.05..0.15 * C_in`.
- **Switched-capacitor input impedance of `CH_in + C_in` & positive-feedback `CIBL`:**
  Each half-cycle flips `C_in` between `+V_in` and `-V_in`, shuttling charge `2 * C_in * V_in` at `f_chop` → **`Z_in,raw = 1 / (2 * f_chop * C_in)`**.
  Adding positive-feedback capacitor `C_boost` from output (`gain G = C_in / C_fb`) back to input supplies the charging current internally when `C_boost,ideal = C_in / (G - 1) ~= C_fb`. **Mandatory stability margin:** cap mismatch can push `C_boost > C_in / (G - 1)` (**negative input resistance → oscillation.**); always set **`C_boost = 0.88..0.92 * C_in / (G - 1)`** (or trim `3-bit` cap) for a safe `~10x` `Z_in` boost.
- **Chopper triangle-wave output ripple & Ripple Reduction Loop (`RRL`):**
  `V_out,ripple,open = (V_os1 * G_m1) / (2 * f_chop * C_m)`.
  An AC-coupled synchronous `RRL` senses ripple at `V_out` (`C_s`), demodulates at `f_chop`, integrates on `C_int`, and injects cancellation current `-G_m,aux * V_int` into `G_m1`'s output: attenuated ripple is `V_out,ripple,open / LG_RRL(0)`. Keep **`f_UGF,RRL <= f_chop / 4`** so the RRL does not notch out signal near `f_chop`.
- **Noise Efficiency Factor (`NEF`) & Power Efficiency Factor (`PEF`):**
  `NEF = v_ni,rms * sqrt( 2 * I_tot / (pi * U_T * 4 * kT * BW) )`, `PEF = NEF^2 * V_DD`.

## Sizing procedure

1. **Choose `f_chop` and capacitor network (`analog_calc.py ccia`):**
   - Set `f_chop >= 3..5 * max(f_signal_BW, f_1/f_corner)` (typically `10–50 kHz` for `1–10 kHz` sensor/bio signals: high enough to clear `1/f` noise, low enough to keep `Z_in = 1/(2*f_chop*C_in)` high and charge-injection spikes small).
   - Run `analog_calc.py ccia`:
     ```text
     python <skill>/scripts/analog_calc.py ccia --cin 10p --cfb 100f --cp 200f --vn-gm1 25n --bw 10e3 --fchop 20e3 --vos 3m --gm1 15u --cm 4p --ripple-max 0.5m --rpseudo 100G --itot 1.2u --vdd 1.0
     ```
2. **Size the core OTA (`G_m1` dominates `95 %` of `NEF`):**
   - Bias `M1/M2` (PMOS input pair in deep subthreshold: **`gm/ID = 22–26 V^-1`**, `L = 2–4 * Lmin`) or use a **current-reuse inverter / RFC input stage** (`2x` `G_m` per `I_D`, cutting `NEF` toward `~1.4–1.8`).
   - Bias tail & active loads in strong inversion (`gm/ID = 6–8`, `L = 6–10 * Lmin`) so load thermal noise `(g_m,load / g_m1)` is `< 0.25`.
   - Place the demodulating chopper `CH_out` at the **low-impedance / current-steering folding node** (before Miller `C_m`) so `C_m` integrates signal while low-pass filtering upmodulated `V_os1`.
3. **Size `RRL`, `DSL`, and `R_pseudo`:**
   - Use **two series-connected balanced PMOS pseudoresistors** with gate-source clamping (`10^10 – 10^12 Ohm`) to bias the virtual ground (`f_hp = 1/(2*pi*R_p*C_fb) < 1 Hz`) without saturating on `10 mV` swings.
   - If electrode DC offset up to `+-50 mV` must be rejected, add a slow integrator `DSL` feeding an input DAC cap `C_dsl` (`max offset = (C_dsl / C_in) * V_DD` → for `+-50 mV` at `V_DD = 1 V`, `C_dsl / C_in >= 0.1`).

## Device-by-device tuning

| Device / Element | Bias / Type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `M1/M2` (`G_m1` input pair) | subthreshold (`gm/ID~24`) | thermal noise `v_n,Gm1`, `NEF`, `V_os1` (`ripple!`), `C_p` | `W ↑` at fixed `I`: `gm/ID` saturates, **`V_os1 ↓` (less ripple)**, `C_p ↑` | once `C_p > 0.15*C_in`, `(C_in+C_fb+C_p)/C_in` penalty hurts noise. | `C_p ~= 0.05..0.1 * C_in` & `gm/ID >= 22` |
| `C_in` & `C_fb` (`gain = C_in/C_fb`) | MIM / MOM | midband gain, `Z_in,raw = 1/(2*f_ch*C_in)` | larger `C_in, C_fb`: better matching & smaller `C_p/C_in` loss | **`Z_in ↓` (`∝ 1/C_in`)** and chip area ↑↑. | `C_fb >= 50–100 fF` |
| `f_chop` | digital 50% clock | `1/f` rejection vs `Z_in` & residual offset | clears higher `1/f` corner, **shrinks ripple (`1/f_chop`)** | **`Z_in ↓` (`1/f_chop`)**, residual charge-injection offset **`V_os,res ↑` (`∝ f_chop`)**. | `f_chop = 3..5 * max(BW, f_1/f)` |
| `CH_in` chopper switches (`4` MOS) | minimum-size CMOS/NMOS | residual offset & spike glitch | **DO NOT WIDEN.** Larger switches dump more `dQ_inj` → higher `V_os,res`. | use **minimum `W, L`** + dummy half-switches + `50 %` clock symmetry. | `R_on << 1/(2*pi*f_chop*C_in)` (easy even at `W_min`) |
| `C_boost` (`CIBL` positive FB) | matched cap | `Z_in` boost factor `1 / (1 - C_boost*(G-1)/C_in)` | `Z_in ↑` (`2.5 MOhm -> >100 MOhm`) | **if `C_boost >= C_in/(G-1)`, positive loop oscillates.** | `C_boost <= 0.90 * C_in / (G - 1)` across MC. |
| `RRL` integrator (`C_s, G_m,rrl`) | synchronous notch | output ripple suppression at `f_chop` | higher `LG_RRL(0)` → smaller `f_chop` ripple | creates a narrow notch at `f_chop` (`width = 2*f_UGF,RRL`); keep `f_UGF,RRL <= f_chop/4` | output ripple `< 0.5 mV` at `3*sigma(V_os1)` |

**Tuning order**
1. Verify unchopped (`f_chop = 0`, `CH` static) DC bias of virtual ground through `R_pseudo`, closed-loop AC gain `C_in / C_fb`, `stb` phase margin, and unchopped `1/f` corner (`noise`).
2. Enable chopping (`CH_in, CH_out` active) and run **Spectre `pss` (`fund = f_chop`) + `pac` + `pnoise`.** (Plain `.ac` / `.noise` **cannot** simulate chopper up/down-modulation — `pnoise` directly shows the `1/f` skirt disappearing at baseband).
3. Inject a deterministic `3*sigma` DC offset (`e.g. V_os1 = 5 mV`) in series with `G_m1` input in `tran` / `pss`: verify `RRL` settles cleanly and suppresses `f_chop` output ripple below spec without ringing.
4. Sweep `C_boost` mismatch in `mc` (`spec_check.py yield`) to prove `Re(Z_in) > 0` (`zero oscillation`) across every sample.

**Recipes**
- **Huge spikes at `2 * f_chop` appear at `V_out`:** input chopper edge skew + demodulator overlap. Add a **brief dead-band (`guard-band` / sample-and-hold blanking window)** on `CH_out` during `CH_in` clock edges so input switching spikes are never demodulated into DC offset.
- **Pseudoresistor `f_hp` shifts `100x` from `-20 C` to `85 C` or distorts large signals:** replace single subthreshold PMOS with **back-to-back symmetric source-follower-clamped pseudoresistors** (or duty-cycled switched-capacitor resistor `R_eq = T_clk / (D * C_sr)` when slight noise folding is acceptable).
- **`DSL` cancels signal below `10 Hz` instead of `< 0.5 Hz`:** `DSL` loop gain is multiplied by main gain `A_cl = C_in / C_fb`. Lower `G_m,dsl` (`nA` subthreshold / duty-cycled transconductor) because closed-loop high-pass pole is **`f_hp = A_cl * (C_dsl / C_in) * f_u,dsl`**.

## Testbench and measurements

Bench A — **Periodic steady-state (`pss` at `f_chop`) + `pac` + `pnoise` + offset/ripple `tran`:**
| Metric | How |
|---|---|
| Chopped transfer `A_cl(f)` & `f_hp` | `pss` (`fund = f_chop`) + `pac` (`sideband = 0`, `0.05 Hz .. 100 kHz`) |
| Chopped baseband input noise & `NEF` | `pss` + `pnoise` (`0.1 Hz .. BW`), divide output rms by `A_cl` → `analog_calc.py ccia` prints `NEF` & `PEF` |
| Output ripple & residual offset | Inject `V_os1 = 5 mV` inside `G_m1` + `R_source` mismatch at input in `tran` → measure settled DC shift (`/ A_cl`) and `f_chop` pk-pk ripple |
| Effective `Z_in(f)` | `pac` test current source at differential input (`V_in,pac / I_in,pac`) with `CH_in` and `CIBL` running. |

## Sanity ranges

- Running `.noise` instead of `pss + pnoise` still shows massive `1/f` noise at `1 Hz` → **simulation setup error**: linear `.noise` freezes chopper switches in one static phase.
- `NEF < 1.0` on a standard single-differential-pair amplifier → **calculation or gain-reference error** (forgot to divide output noise by actual in-band gain, or integrated over wrong bandwidth). Only complementary current-reuse (`inverter/RFC/FIA`) stages reach `NEF ~ 1.1–1.8`.
- `Z_in` turns negative at `FF` corner → `C_boost` exceeded `C_in / (A_cl - 1)`; reduce `C_boost` to `<= 0.90x` nominal.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Output rails with a `200 mV` triangle wave at `f_chop` | `V_os1 * G_m1 / (2*f_chop*C_m)` (`RRL` off or saturated) | Enable/widen `RRL` correction range `I_aux >= V_os1,max * G_m1` | Small RRL area/power (`<10%`) |
| Residual input offset `> 20 uV` when `R_source = 50 kOhm` | `CH_in` switch size & `CLK/CLKB` overlap skew | Shrink `CH_in` switches to minimum size, match `CLK/CLKB` routing, lower `f_chop` | Slightly higher `1/f` residual if `f_chop < f_1/f` |
| `CMRR < 80 dB` at `50/60 Hz` | `C_in+` vs `C_in-` layout mismatch & `CIBL` asymmetry | Common-centroid unit array for `C_in` & `C_fb` with dummy ring | Routing care |
| Slow `5-second` recovery after electrode step | `R_pseudo` stuck in ultra-high-R region | Add fast-settle reset switch across `C_fb` triggered by overload detector | 2 switches + comparator |

## Trade-offs

Raising `f_chop` suppresses `1/f` noise and shrinks output ripple (`1/f_chop`), **at direct cost in lower `Z_in` (`1/f_chop`) and higher charge-injection residual offset (`∝ f_chop`)**. Larger `C_in` reduces parasitic `C_p / C_in` noise loss and improves `CMRR`, **at silicon area and lower raw `Z_in`**.

## Worked example

**Target:** `40 dB` (`100 V/V`), `10 kHz`-BW neural/sensor `CCIA` at `V_DD = 1.0 V`, `I_tot = 1.2 uA`, `C_in = 10 pF`, `C_fb = 100 fF`, `C_p = 200 fF`, `f_chop = 20 kHz`, `v_n,Gm1 = 25 nV/sqrt(Hz)`, `3*sigma V_os1 = 3 mV`, `V_ripple,max = 0.5 mV`.
1. Run `python <skill>/scripts/analog_calc.py ccia --cin 10p --cfb 100f --cp 200f --vn-gm1 25n --bw 10e3 --fchop 20e3 --vos 3m --gm1 15u --cm 4p --ripple-max 0.5m --rpseudo 100G --itot 1.2u --vdd 1.0`:
   - Parasitic noise factor `= 1.030x` → input noise `= 25.75 nV/sqrt(Hz)`, integrated (`10 kHz`) `= 3.23 uV rms`, **`NEF = 1.36`, `PEF = 1.86`**.
   - Raw `Z_in = 2.5 MOhm`; safe `CIBL` `C_boost = 90.9 fF` boosts `Z_in` to `~25 MOhm` stably.
   - Raw ripple `= 281.2 mV pk` → `RRL` needs DC loop gain `>= 55.0 dB` (`f_UGF,RRL <= 5 kHz`); `R_pseudo = 100 GOhm` sets `f_hp = 15.9 Hz` (`use 1 TOhm for 1.6 Hz`).
