# Block card: Adaptive SerDes loops (SS-LMS, baud-rate CDR) & IEEE COM

Devices / Loops: **automatic gain control (`AGC` / `dLev` loop)**, **CTLE boost/zero adaptation**, **FFE / DFE sign-sign LMS (`SS-LMS`) tap engine**, **baud-rate phase detector** (Mueller-Müller `MM-PD`, a sign-sign MMSE PD that seeks the pulse peak, or a PD that locks on a fixed pre-cursor ratio `h_0 = N_t*h_-1`) driving the `CDR` (`Kp, Ki -> PI`), **background `DCC` / `QEC` / `TI-ADC skew` calibrators**, **TX FFE backchannel**, and **IEEE 802.3ck/dj channel operating margin (`COM` / `ERL` / `ICN`)** system signoff.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `56G – 224G PAM4` ADC-DSP or quarter-rate slicer RX where `2x` oversampling edge slicers double clock/AFE power and capacitive load → **baud-rate CDR (`1 sample/UI`) + `SS-LMS` adaptation** | Moderate-rate NRZ (`<= 25–32 Gb/s`) where a `2x` Alexander bang-bang PD gives channel-independent phase lock without EQ-CDR interaction ([references/serdes/cdr.md](cdr.md)) |
| Baud-rate CDR operating **simultaneously with an adaptive `h_1` DFE or post-cursor FFE** → a baud-rate PD whose lock point does not depend on `h_1`: biased sign-sign MMSE, a fixed pre-cursor ratio (`h_0 = N_t * h_-1`), or an `h_-1`-pinned target | **NEVER** pair a plain `h_1 = h_-1` Mueller-Müller PD with an unconstrained adaptive `h_1` DFE (the phase walks off and the eye collapses) |
| Evaluating whether a real `.s4p` package + PCB + cable channel + crosstalk aggressors can pass `112G / 224G` IEEE / OIF compliance → **Composite `COM >= 3.0 dB` + `ERL` + `ICN`** | Single-frequency `Sdd21` loss rule of thumb (ignores reflections & crosstalk resonance notches) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Loop-bandwidth hierarchy (fastest → slowest) | **`f_CDR` (`5–25 MHz`) >> `10x f_AGC/dLev` >> `5x f_FFE/DFE` >> `5x f_CTLE` >> `5x f_QEC/Skew`** | Violating bandwidth separation (`>= 5–10x` per tier) causes multi-loop hunting, limit cycles, or loss of lock. |
| IEEE 802.3ck / OIF `COM` | **`>= 3.0 dB`** (`20*log10(A_signal / A_ni)` at target DER `1e-4` / `1e-5`) | `3.0 dB` COM reserves margin for implementation non-idealities beyond the reference RX model. |
| Effective Return Loss (`ERL`) | **`>= 10.5 – 12 dB`** | Weights time-domain TDR reflections by the RX DFE/FFE capability (reflections outside FFE/DFE span hurt `1:1`) |
| Startup cold-lock convergence | `< 1 – 10 ms` (incl. coarse CTLE scan + TX preset sweep + fine LMS) | Must converge monotonically from **closed eye (`BER = 0.3` at t = 0)** without false-locking. |

## Key equations

- **Sign-Sign LMS (`SS-LMS`) Joint Update Equations (`error e_k = x_k - d_k * dLev`):**
  - Reference level (`dLev` / `AGC`): `dLev[n+1] = dLev[n] + mu_dlev * sign(e_k) * sign(d_k)` (for PAM4, track inner `+-1` and outer `+-3` `dLev` separately to measure **`RLM` compression** in real time).
  - FFE tap `w_m`: `w_m[n+1] = w_m[n] - mu_ffe * sign(e_k) * sign(x_{k-m})` (with **one main tap `w_0` pinned or constrained by `AGC`** so `AGC` and `w_0` cannot fight over total gain).
  - DFE tap `b_m` (`m >= 1`): `b_m[n+1] = b_m[n] + mu_dfe * sign(e_k) * sign(d_{k-m})`.
- **The `MM-PD` + adaptive `h_1` DFE deadlock (a common PAM4 adaptation bug) and its fixes:**
  - Classic Mueller-Müller timing function `f_MM(tau) = E[e_{k-1}*d_k - e_k*d_{k-1}] = h_1(tau) - h_-1(tau)` seeks `h_1 == h_-1`.
  - When an adaptive `h_1` DFE (or FFE `w_1`) is active, the equalizer drives residual **`h_1 -> 0`**. Then `f_MM` sees `0 - h_-1 < 0` ("late!") and shifts the sampling phase earlier and earlier trying to make `h_-1 == 0` — walking right off the main cursor `h_0` peak into the flat pre-cursor foot (**dead zone + eye collapse.**).
  - **Three fixes (pick one):**
    1. **Pinned pre-cursor / asymmetric target (`f_PD = h_1,pre_DFE - alpha_t * h_0` or `h_0 - N_t * h_-1 = 0`, `N_t ~ 4..8`):** locks uniquely on the steep rising shoulder of `h_0`, **independent of the `h_1` DFE**.
    2. **Sign-sign MMSE PD with a small bias (`f_MMSE = E[e_k * sign(x_{k+1} - x_{k-1})] + w_bias`):** seeks `dh_0 / dtau == 0` (the true pulse peak); the bias on selected transitions removes PAM4 dead zones without extra slicers.
    3. **Constrained `h_1` / frozen taps:** freeze `w_0, w_1` or cap `b_1 <= h_1,target` so `h_1,post == h_-1` stays positive.
- **Channel Operating Margin (`COM`, IEEE 802.3):**
  `COM = 20 * log10( A_s / A_ni(DER_0) )`, where `A_s` is the equalized PAM4 inner eye amplitude (`h_0 / 3` after TX FFE + package + channel + reference CTLE + reference DFE) and `A_ni` is the statistical `DER_0` (`e.g. 1e-4`) quantile of the **convolved PDF of residual ISI + reflections + integrated crosstalk (`ICN`) + TX/RX noise + dual-Dirac jitter (`A_DD * h_slope`)**.

## Sizing procedure

1. **Enforce Degrees-of-Freedom Orthogonality (`prevent two loops from controlling one physical quantity`):**
   - **Gain orthogonality:** if both `VGA` and digital `FFE` main tap `w_0` are free to adapt simultaneously to `e_k * d_k`, one saturates at max code while the other shrinks. **Rule:** `VGA / TAS` adapts to keep **ADC RMS / peak histogram at `75–80 % V_fs`** (preventing ADC clipping), while `FFE` adapts **all taps (`including w_0`)** to drive symbol levels to `+-1, +-3`. (In analog slicer RX without FFE, `VGA` sets `dLev_target`, and `dLev` tracks actual slicer error threshold).
   - **Phase orthogonality:** in an ADC-DSP RX, **fix FFE center tap index `d`** (`or pin w_-1 / w_0 ratio` only if CDR is disabled); **never** let an unconstrained FFE time-shift its own centroid left/right while the PI-based CDR also shifts sampling phase — they will walk the PI endlessly while FFE shifts taps in the opposite direction (`tap-drift runaway`). Fix `w_-1` or constrain `CoM(w) = 0`.
2. **Set the 5-Tier Adaptation Update-Rate Hierarchy:**
   - Tier 1 (**`CDR`**, `f_c ~ 5–20 MHz`): updates every deserialized word (`M = 16..64 UI`, `serdes_calc.py cdr`).
   - Tier 2 (**`VGA / AGC`**, `~ 200 kHz – 1 MHz`): keeps AFE/ADC swing optimal.
   - Tier 3 (**`FFE & DFE SS-LMS`**, `~ 20 – 200 kHz`, `mu ~ 2^-11 .. 2^-14` LSB/word): converges in `~ 20k–100k UI` (`< 2 us` at `112 GBd`) with `< 0.2 LSB` steady-state weight-dither penalty.
   - Tier 4 (**`CTLE` coarse zero/boost & TX FFE backchannel**, discrete step search during link training, then slow `1 kHz` temperature tracking via high-frequency/low-frequency error slope correlation).
   - Tier 5 (**`TI-ADC Skew / Gain / Offset & QEC`**, `<= 0.1–1 kHz` background accumulators over `2^16..2^20` symbols: completely invisible to CDR and FFE).
3. **Design Cold-Start Link-Training Sequence (State Machine):**
   - **Step 0 (Foreground < 50 us):** calibrate DC offsets (`slicers / comparators / VGA` with inputs shorted to `V_cm`) and PLL + `DCC/QEC` on clock pattern.
   - **Step 1 (AGC + Coarse CTLE + CDR lock):** set FFE = `[0..0, 1, 0..0]`, DFE = `0`; sweep `3–4` coarse CTLE presets or lock `CDR` + `AGC` on PRBS training frame.
   - **Step 2 (TX FFE Preset Handshake):** evaluate IEEE presets (`P0..P10`) via RX figure-of-merit (`eye height / MSE`) over backchannel (`ensure h_-1 is reduced without starving LF swing!`).
   - **Step 3 (Fine RX FFE / `1+alpha*D` / DFE LMS + TI-Skew Convergence):** enable `SS-LMS` with gear-shifted `mu` (`4x` fast `mu` for `10 us`, then `1x` tracking `mu`), followed by background `QEC` & `TI-skew` trim.

## Device-by-device tuning

| Loop / Parameter | Role | Step / Gain `mu` ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|
| `CDR` `Kp, Ki` (`Baud-rate PD`) | jitter tolerance & SSC tracking | wider `f_c`, faster lock | higher recovered-clock dither; if `f_c` approaches `FFE` rate, loops oscillate. | `serdes_calc.py cdr`: `zeta >= 2`, dither `<= 0.015 UI` |
| Pre-cursor ratio target `N_t = h_0 / h_-1` | pins the sampling phase on the pulse-peak shoulder | larger `N_t` (`e.g. 6 -> 10`) samples **earlier** (`smaller h_-1`, larger `h_1` left for DFE) | too early reduces `h_0` amplitude & increases `h_1` error propagation. | `h_-1 / h_0 ~= 0.08..0.15` (maximizes vertical PAM4 eye) |
| `SS-LMS` step `mu_ffe, mu_dfe` | tap convergence speed vs excess MSE (`weight dither`) | `4x` faster lock | steady-state tap rattle adds excess noise `∝ mu * N_taps`. Use **gear-shifting (`mu_acq -> mu_track`)**. | tracking tap rattle `< 0.25 LSB` |
| Tap leakage `(1 - gamma_leak)*w` (`Leaky LMS`) | prevents unconstrained tap drift on tonal/non-random data. | stops tap blow-up during idle / repetitive patterns | biases taps slightly toward `0` (`keep gamma_leak ~ 2^-16`) | zero tap drift on 64B/66B or idle transitions. |
| Error-slicer `dLev` DAC resolution | accuracy of `sign(e_k)` in analog RX | finer `dLev` → cleaner LMS & CDR votes | DAC area; **must be strictly monotonic** (`analog_calc.py dac --bits 6 --thermo 3`). | `LSB_dlev <= 2–4 mV` |

**Tuning order**
1. Prove **open-loop PD S-curve** first: sweep sampling phase `-0.5 UI .. +0.5 UI` across the equalized channel and plot `E[PD_out(tau)]` — verify **one unique zero crossing with positive restoring slope and NO flat dead zone** across PAM4 patterns.
2. Lock `CDR + AGC` alone (`FFE/DFE` fixed), then enable `FFE/DFE` LMS **with `tap-drift` constraint (`fixed center tap index`)** and verify `PI` code does not walk monotonically.
3. Test **adversarial link states**: (a) cold start from completely closed eye (`35 dB` channel); (b) `+-300 ppm` frequency offset + `5000 ppm` SSC ramp; (c) sudden `10 mV` crosstalk burst; (d) repetitive low-transition-density data (`Leaky LMS` hold test).

**Recipes**
- **PI phase code ramps endlessly (`0 -> 127 -> 0 -> 127` wraparound) at zero ppm offset while BER stays low, then suddenly glitches at tap boundary:** **`CDR` + `FFE` tap-drift fighting.** As `CDR` shifts sampling phase `+dt`, `FFE` shifts its tap weights `-dt` (`w_0` moves to `w_1`). **Pin the FFE pre-cursor/main-cursor timing anchor** (or add a center-of-gravity penalty holding `w_-1` symmetric/bounded).
- **Baud-rate CDR locks cleanly with DFE off, then loses lock (`eye closes`) the instant `h_1` DFE adaptation turns on:** classic **`MM-PD` (`h_1 = h_-1`) deadlock**. Switch the PD equation to a **fixed pre-cursor ratio (`e_k * d_{k-1}` term disabled, locking `h_-1 = h_0 / N_t`)** or to a **biased sign-sign MMSE PD**.
- **CTLE adaptation picks maximum peaking on a short `8 dB` channel and degrades BER (over-equalization):** naive `h_1`-zeroing pushes `h_1 < 0` (undershoot ripples). Adapt CTLE by comparing **under-equalized (`h_1 > 0`) vs over-equalized (`h_1 < 0` after baseline DFE)** or maximizing **`dLev / sigma_error` (`real-time eye-SNR monitor`)**.

## Testbench and measurements

Bench A — **Event-driven C++/Python / Verilog-A Behavioral Adaptation + Transistor-Level Block Parameter Extraction:**
| Metric | How |
|---|---|
| Baud-rate PD S-curve (`f_PD(tau)`) | Sweep sampling phase `-0.5..+0.5 UI` over `10^4` PRBS13Q symbols (both before and *after* DFE convergence) → check unique lock point & slope `K_pd` |
| Joint `CDR + AGC + FFE/DFE` convergence | Behavioral bit-true loop seeded with transistor-extracted AFE/ADC/PI INL/noise + `.s4p` pulse response: plot `PI_code(t)`, `w_k(t)`, `MSE(t)` over `200k UI`. |
| `COM`-style statistical BER & margin | Convolve single-symbol pulse response ISI distribution with crosstalk & Gaussian noise + dual-Dirac jitter (`serdes_calc.py mmse`, `serdes_calc.py ber`, `serdes_calc.py tj`) |

## Sanity ranges

- Simulating `SS-LMS` adaptation for only `200 UI` in SPICE transient and claiming "converged" → `SS-LMS` with `mu = 2^-12` needs **`10^4 – 10^5 UI`** to settle. Extract analog block transfer/nonlinearity/noise in Spectre, then run `10^6 UI` in bit-true behavioral/Verilog-A, and verify the final converged codes back in full transistor-level Spectre.
- `COM = 4.5 dB` computed without package `.s4p` or without `FEXT/NEXT` aggressors → **invalid compliance claim** (`package + crosstalk typically eat 2.5–4.5 dB of COM`).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| `PI` code wanders `+-0.15 UI` in PAM4 steady state | `SS-MM PD` dead zone around `h_1 == h_-1 == 0` | Switch to **biased sign-sign MMSE PD** (`adds deterministic vote on inner/symmetric transitions`) | Small LUT logic |
| `VGA` rails at max code while `w_0` shrinks to `0.2` | `VGA` and `w_0` both adapting on `e_k * d_k`. | Drive `VGA` from **ADC peak/RMS envelope detector**, NOT `e_k * d_k`. | Clean loop decoupling |
| Adaptation diverges on `8b/10b` or idle sequences | Insufficient spectral excitation (`ill-conditioned H^T H`) | Enable **tap leakage (`Leaky LMS`)** + freeze adaptation when transition density drops below threshold | Few adders |
| Outer PAM4 eyes pass, middle eye fails BER | Asymmetric compression (`RLM < 0.92`) or `dLev` assumes uniform `1:3` | Adapt **3 independent slice thresholds (`th_-, th_0, th_+`)** to actual eye centers. | 3 threshold DACs |

## Trade-offs

Baud-rate CDR saves **50 % of high-speed sampler & clock-buffer power** compared to `2x` bang-bang CDR, **at the cost of coupling timing recovery to the channel pulse shape — making the choice of an `h_1`-independent PD and `10x` loop-bandwidth separation non-negotiable**. Gear-shifted leaky `SS-LMS` gives both fast acquisition (microseconds) and a small tracking MSE loss.

## Worked example

**Target:** `112 Gb/s` (`56 GBd`, `UI = 17.86 ps`) PAM4 ADC-DSP RX baud-rate CDR (`deserialization M = 32 UI` per `1.75 GHz` DSP clock, pipeline latency `D = 4` DSP cycles `= 128 UI`, effective timing noise `sigma_ui = 0.025 UI`, target `f_c ~= 12 MHz`, `zeta >= 2.0`).
1. Run `python <skill>/scripts/serdes_calc.py cdr --kp 0.00018 --ki 2.5e-7 --baud 56e9 --decim 32 --latency 4 --sigma-ui 0.025`:
   - Check `f_c`, `zeta`, `PM`, and limit-cycle dither (`< 0.015 UIpp`).
2. **Adaptation rate separation:** with `f_CDR ~= 12 MHz` (`1.75 GHz` update clock), set `AGC` bandwidth `<= 800 kHz`, `FFE/DFE SS-LMS` bandwidth `<= 100 kHz` (`mu_track = 2^-13`), and background `Rank-1 TI-skew / QEC` bandwidth `<= 2 kHz` (`zero multi-loop interaction!`).
