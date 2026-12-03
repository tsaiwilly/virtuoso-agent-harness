# Block card: Fractional-N & low-jitter PLLs (XO and reference buffer, reference-sampling and double-sampling PD, DTC with background calibration & cascaded PLLs)

Devices: **crystal / BAW reference** (`XO` + thick-oxide AC-coupled reference buffer, or a double-sampling PD on rising and falling `REF` edges, or a buffer-less reference-sampling PD); **multi-modulus divider (`MMD`) + delta-sigma modulator** (`MASH 1-1 / 1-1-1` or 1st-order) with optional multi-phase range reduction (`1/M_ph`); **DTC** (a ramp whose slope is held constant so the delay is linear in the code, or a variable-slope switched-capacitor DTC), merged with the sampling PD or followed by a bang-bang PD; **background `K_DTC` calibration** (LMS on the gain, optionally on 2nd/3rd-order terms); or a **DTC-free cascaded PLL** in which two stages share one DSM. Classic CP-PLL: [references/serdes/pll.md](pll.md); integer SSPLL: [references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Fine frequency synthesis (`< 1 Hz – 10 kHz` step, SSC modulation, multi-standard Ethernet/PCIe/wireless LO) needing **tens-of-fs RMS jitter AND low near-integer fractional spurs (around `-60 dBc` or better)** → **DTC-assisted fractional-N sampling / bang-bang PLL** (linear DTC + background gain calibration + `1/M_ph` range reduction) | Pure integer ratio `f_out = N * f_ref` → integer-N `SSPLL` / reference-sampling PLL ([references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md)) avoids `MMD + DSM + DTC` completely. |
| Fast cold-start lock with low fractional spurs and **no LMS convergence wait** → **two-stage cascaded PLL sharing one DSM**, or a quantization-error cancellation path that needs no calibration | Tight area/power budget where a second auxiliary LC VCO is unaffordable → single-loop `DTC-BBPLL / SPLL` |
| Pushing integer or fractional PLL jitter so low that `N^2 * (S_XO + S_buf)` rivals the VCO → **higher-frequency XO (`>= 150–250 MHz`, or an on-chip BAW) + double-sampling PD or buffer-less reference-sampling PLL** | Standard SerDes clock with a relaxed jitter budget (above about `100 fs`) and a `100 MHz` differential CMOS reference |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Integrated random jitter (`RJ_rms`) | tens of fs for LC fractional-N and for integer double-/reference-sampling PLLs | Compare designs with `FoM_J = 10*log10(sigma_t^2 * P_mW)` and the `N`-normalized **`FoM_jitter,N = FoM_J - 10*log10(N)`**; `serdes_calc.py fracpll` prints both. |
| Worst-case near-integer fractional spur | Uncalibrated variable-slope DTC: `-35..-45 dBc`; linear (constant-slope) DTC with background calibration, or a cascaded PLL: much lower (`-60 dBc` class) | Always test at **`alpha_frac * f_ref = 50–500 kHz` (inside `f_c`)** where the loop does NOT filter the spur. |
| `DTC` full-scale range & `INL` | `1*T_vco` (`1st-ord DSM`) or `2*T_vco / M_ph` (`MASH 1-1`); raw linear-DTC `INL` a fraction of a percent of full scale before calibration | Cutting the `DTC` range by `M_ph` (`2x..8x`) cuts `DTC` thermal jitter, power, AND `INL` together. |
| Reference path (`XO` + buffer) jitter | a clean high-frequency XO plus an optimized buffer stays near or below `10 fs`; a slow `40 MHz` sine into a plain CMOS inverter adds tens of fs | A double-sampling PD (rising + falling edge sampling) cuts `XO` + buffer jitter power by **`3 dB`** (more for slow, correlated drift). |
| LMS calibration convergence | correlated power-basis `[x, x^2, x^3]` LMS: milliseconds; decorrelated (orthogonal) basis or `RLS`: a few times to an order of magnitude faster | Plain powers `[x, x^2, x^3]` are strongly correlated (slow eigenvalues); an orthogonal polynomial basis decouples the coefficients. |

## Key equations

- **Why a `DTC` is needed in high-gain fractional-N PLLs:**
  In fractional-N synthesis (`N(n) = N_int + DSM[n]`), the accumulated quantization phase error at the divider output spans **`Phi_QE,pp = 2^(M_ord - 1) * T_VCO`** (`2 * T_VCO = 200 ps` at `10 GHz` for `MASH 1-1`). A high-gain sub-sampling, reference-sampling or bang-bang PD has a linear capture window of only a few ps — without time-domain cancellation `t_DTC[n] = K_DTC * Phi_QE[n]`, the PD saturates every cycle and folds the `DSM` high-pass quantization noise into a high white in-band floor.
- **Variable-slope vs constant-slope `DTC`:**
  - *Variable-slope `DTC` (switched `C(code)` + `R` + threshold comparator)*: the ramp slope `dV/dt = V_DD / (R * C(code))` changes with the code, so the slope-dependent comparator delay `t_cmp(slope)` adds 2nd/3rd-order `INL` (percent-level of full scale) and fractional spurs.
  - *Constant-slope `DTC`*: first pre-charge `C` to a **code-linear voltage pedestal `V_ped(code)`**, then cross `V_th` with a **code-independent slope** (the same `dV/dt` at every code, so the comparator delay does not depend on the code); a linear resistor in place of a MOS current source also removes `g_ds` nonlinearity and `1/f` current noise.
- **Near-integer spur & background LMS:**
  - The residual peak `DTC` error `dt_INL,pk = INL_LSB * LSB_DTC` at the near-integer beat `f_beat = alpha_frac * f_ref` gives the SSB spur:
    **`Spur_beat (dBc) = 20 * log10( pi * f_out * dt_INL,pk / sqrt(1 + (f_beat / f_c)^2) )`** (`<= -65 dBc` at `10 GHz` in band requires `dt_INL,pk <= 18 fs`).
  - Background `LMS`: `K_DTC[k+1] = K_DTC[k] - mu_1 * e[k] * Phi_QE[k]`. For 2nd/3rd-order `INL`, replace the correlated `[x^2, x^3]` powers with orthogonal polynomials `P_2(x) = x^2 - E[x^2]`, `P_3(x) = x^3 - (E[x^4]/E[x^2])*x` so `g_1, g_2, g_3` converge faster and without cross-talk.
- **Reference buffer noise & double-sampling:**
  Sharpening a sinusoidal crystal input (amplitude `V_XO`, period `T_ref`) with a CMOS inverter injects NMOS and PMOS channel thermal noise over the active transition window `Delta_T ~= T_rise,out / 2`:
  **`S_phi,buf(f) = (2 * pi^2 / (SR_out^2 * C_L^2)) * (Delta_T / T_ref) * (4*kT*gamma*(gm_N + gm_P))`**.
  A higher `f_ref` (`150–250 MHz` vs `40 MHz`) steepens `SR_in = 2*pi*f_ref*V_XO`, shrinking `Delta_T` and the buffer jitter. A **double-sampling PD** samples *both* rising and falling `REF` edges (`2 * f_ref` rate), averaging uncorrelated thermal jitter (**`-3 dB`**) and cancelling correlated slow buffer threshold/supply drift (more at low offsets).
- **Two-stage cascaded PLL sharing one DSM:**
  Stage 1, an integer-N PLL, generates a clean `f_aux ~= N * f_ref`. Two `MMDs` driven by the **same `DSM` sequence `q[n]`** divide `f_aux` by `(N + 1 + q[n])` (forming the main PLL reference) and `f_main` by `(N + q[n])`: the quantization phase errors match to `(N / (N+1))` → **`Q-error` power drops by `1 / N^2` (`~ -36 dB` at `N = 64`) with no `DTC` and no `LMS` calibration time**.

## Sizing procedure

1. **Budget `XO` + reference buffer, `DTC` range/bits/linearity, near-integer spur, and the cascaded alternative with `serdes_calc.py fracpll`:**
   ```text
   python <skill>/scripts/serdes_calc.py fracpll --fout 11.0005e9 --fref 200e6 --fc 2e6 --dsm-order 2 --dtc-bits 10 --dtc-phases 2 --dtc-inl-lsb 0.15 --double-sample --vco-pn-1m -118 --power 12m
   ```
   Compare directly against the DTC-free cascaded option (shared DSM):
   ```text
   python <skill>/scripts/serdes_calc.py fracpll --fout 11.0005e9 --fref 200e6 --fc 2e6 --cascaded --double-sample --vco-pn-1m -118 --power 18m
   ```
2. **Shrink the `DTC` full-scale range first (`1 / M_ph` range reduction):**
   - Never force a `DTC` to span `4 * T_VCO` (`400 ps`) if you can span `0.5 * T_VCO` (`50 ps`).
   - Options: **1st-order `DSM` + `FCW` subtractive dithering** (`DR = 1 * T_VCO`), **`MASH 1-1` + a PD that can use both VCO edges** (`M_ph = 2`, `DR` halved), or **`4/8` VCO/divider phases** (`M_ph = 4..8`) with background phase-mismatch LMS.
3. **Design the `DTC` and its supply isolation (a common layout/circuit killer):**
   - Size `C_ramp` (around a pF, metal capacitor) from the thermal jitter `sigma_t,DTC = sqrt(2*kT*C_ramp) / I_slope` so the `DTC` thermal floor sits `>= 6 dB` below `N^2 * S_ref`.
   - **Dynamic distortion guard (required):** a `DTC` draws a sharp current spike on every `CK_REF` edge; if its local `V_DD,DTC` droops and has not settled before the next `CK_REF` edge, **code-dependent supply memory creates dynamic `INL` that a static calibration cannot remove**. Put the `DTC` on a dedicated fast-settling regulator, or add a complementary dummy load so the total `I_DD(code)` is constant, and reset unit-cap bottom plates to a fixed voltage every cycle.
4. **Optimize the reference input buffer or switch to a reference-sampling PLL:**
   - With a buffer: AC-couple the off-chip XO (`C_ac >= 10 pF`) into a **self-biased thick-oxide high-`gm` inverter on the IO supply** (`R_fb` sets the bias at mid-supply; around a milliwatt is well spent on slew rate) powered by a low-noise regulator, followed by a fast thin-oxide buffer; enable the **double-sampling PD** (needs a 50 % XO duty cycle or background duty-cycle correction).
   - If the XO is a clean sine and `f_ref <= 150 MHz`: use a **reference-sampling PLL** where buffered VCO edges sample the XO sine directly; a passive switched-capacitor voltage gain stage can raise the detector gain, enabled only after lock so no device is overstressed.

## Device-by-device tuning

| Block / Parameter | Role | Larger / Stronger | Side effect / other move | Stop when |
|---|---|---|---|---|
| Reference buffer first-stage `W` & IO supply | sharpens the sinusoidal `XO` edge (shrinks the active noise window `Delta_T`) | buffer thermal & `1/f` jitter ↓ | input capacitance loads the `XO` (`keep C_in <= 1–2 pF`), `P_buf` ↑ | `rj_buf <= 0.5 * rj_XO` |
| `DTC` range-reduction phases `M_ph` | shrinks `DR_DTC = 2^(M-1)*T_VCO / M_ph` | `DTC` thermal noise ↓ (`1/M_ph`), `INL` ↓, power ↓ | multi-phase spacing mismatch creates spurs unless calibrated by `LMS` | `DR_DTC <= 50–100 ps` |
| `DTC` ramp capacitor `C_ramp` | sets `kT/C` thermal jitter vs power (`P ∝ C * V^2 * f_ref`) | `sigma_t,DTC ∝ 1/sqrt(C_ramp)` ↓ | larger `C_ramp` needs a proportionally larger `I_ramp` (watch supply droop) | `rj_DTC_eff` within its share of the jitter budget |
| Sampling-PD / `Gm` offset cancellation `1-bit DAC` | removes the DC offset between the PD lock point and the `LMS` sign slicer | zero static `e[k]` bias → unbiased `K_DTC` convergence | an uncalibrated comparator offset biases `sign(e[k])`, so the **`K_DTC` LMS converges to the WRONG gain** | `E[sign(e[k])] == 0.00` in steady lock |
| LMS step sizes `mu_1, mu_2, mu_3` | track `K_DTC` & 2nd/3rd-order `INL` over temperature | faster cold-start convergence | steady-state weight rattle adds in-band phase noise → **gear-shift `mu` down after lock** | near-integer spur within spec across `-40..125 °C` |

**Tuning order**
1. Simulate **the reference buffer alone** (`pss` + `pnoise` driven by a realistic `0.8–1.2 Vpp` sinusoidal `XO` source with `50 Ohm` source impedance + regulator noise): verify `L_buf(100 kHz .. 10 MHz)` is `>= 3 dB` below `L_XO`.
2. Simulate the **`DTC` + `MMD` path in `pss/pnoise` and a dynamic `PRBS` code-sequence transient**: extract **both the static `INL(code)` AND the dynamic memory `INL(code[n] | code[n-1])`** (with the real regulator/package inductance attached). If the dynamic `INL` differs from the static `INL` by more than a few fs, fix the `DTC` supply (constant-current dummy load, complete cap reset) BEFORE writing any digital predistortion (a static polynomial LMS cannot cancel inter-cycle supply memory).
3. Close a behavioral/Verilog-A event-driven fractional-N loop at a **worst-case near-integer channel (`alpha_frac = 1/256` or `1/512`, `f_beat ~ 200–500 kHz` inside `f_c`)**: verify the LMS (`g_1, g_2, g_3` + comparator offset servo) converges monotonically from a `+5 %` initial `K_DTC` error down to the near-integer spur target.

**Recipes**
- **Static `DTC` sweep shows a few fs of `INL`, yet the fractional-N transient has strong spurs:** **inter-cycle `DTC` supply droop (memory effect)**. Each code draws `Q(code) = C_dac * V_ref * code` from `VDD_DTC`, leaving unsettled droop at the next `CK_REF` edge. Add a complementary dummy DAC drawing `(code_max - code)` so the **total `VDD_DTC` charge per `T_ref` does not depend on the code**.
- **`K_DTC` LMS converges in behavioral sim, then mis-converges by a few percent in transistor sim:** DC offset between the `Gm` lock point and the `sign(e[k])` LMS slicer. Add a slow auxiliary loop that servos the slicer threshold until `mean(sign(e[k])) == 0`.
- **A double-sampling PD raises the `f_ref` spur:** the `XO` duty cycle is not `50 %` (rising/falling asymmetry). Enable background reference duty-cycle correction before the double-sampling PD.

## Testbench and measurements

Bench A — **block-level Spectre (`pss`/`pnoise` + dynamic-memory `DTC` `tran`) → event-driven bit-true fractional-N loop:**
| Metric | How |
|---|---|
| Reference buffer additive PN & jitter | Driven `pss` + `pnoise` at `f_ref` with sinewave input → `results_to_csv.py pnoise` + `analog_calc.py jitter` |
| `DTC` static & dynamic `INL`, thermal `RJ` | (1) Ramp code `0..1023` (`analog_calc.py dnl`); (2) pseudo-random `DSM` code sequence (`measure delay(code_k) spread across different preceding code_{k-1}`); (3) `pss`+`pnoise` at min/mid/max code |
| Closed-loop near-integer spur & folded PN | Event-driven time-stepped loop (`>= 2^18` `f_ref` cycles, `df_FFT <= 500 Hz`) seeded with Spectre-extracted `DTC INL + memory + noise` & `VCO PN` at `alpha_frac = 2^-9, 2^-8, 2^-4`. |

## Sanity ranges

- Claiming a very low fractional spur from a channel at `alpha_frac = 0.25` (spur far outside `f_c`, strongly attenuated by the loop filter) → **meaningless**. Compliance requires sweeping **near-integer channels (`f_beat < f_c / 2`)** where the loop attenuation is `0 dB`.
- Simulating `MASH 1-1-1` with a `BBPD` and *no* `DTC` → the `BBPD` hard-limits `4 * T_VCO` phase excursions, turning `60 dB/dec` shaped noise into white noise (jitter grows to the ps range).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Elevated flat in-band PN plateau ONLY in fractional mode (clean in integer mode) | `K_DTC` gain mismatch or `DTC` thermal/folding noise (`serdes_calc.py fracpll`) | Calibrate `K_DTC` + zero the `sign(e)` offset; halve `DR_DTC` via `M_ph = 2` | Duty-cycle-correction logic |
| `2*f_beat` spur vanishes after `g_2` LMS, `3*f_beat` spur remains | Odd-order S-shaped `DTC INL` (a pseudo-differential `DTC` only cancels even orders) | Enable the cubic (`P_3`) LMS term or move to a constant-slope DTC | Small digital LUT/MAC |
| Low-jitter integer/frac PLL hits a floor regardless of VCO power | `N^2 * (S_XO + S_buf)` reference wall | Raise `f_ref` (`>= 200 MHz`), boost the buffer slew on a higher-voltage regulated supply, or add a double-sampling PD (`-3 dB`) | Clean XO crystal cost |
| Cold-start lock waits a long time for `LMS` | Coupled power-basis `[x, x^2, x^3]` LMS | Orthogonalize the basis + gear-shift `mu`, or use the cascaded PLL with a shared DSM | Digital gates or aux PLL |

## Trade-offs

**A linear `DTC` with background calibration and a `BBPD`/sampling PD** gives the smallest area and the best `FoM_N`, at the cost of the cold-start LMS convergence time and strict constant-current `DTC` supply isolation. **Two-stage cascaded PLLs with a shared DSM** trade roughly `1.5x` power/area (an auxiliary integer LC PLL) for **fast lock and low spurs without any `DTC` calibration**.

## Worked example

**Target:** `11.0005 GHz` (`N = 55.0025`, worst-case in-band near-integer beat `f_beat = 500 kHz` inside `f_c = 2 MHz`) fractional-N sampling PLL from a `200 MHz` crystal (`L_XO = -170 dBc/Hz`), double-sampling PD, `MASH 1-1` (`ord = 2`) with `1/2` range reduction (`M_ph = 2`: the PD uses both VCO edges), `10-bit` constant-slope DTC (residual `INL = 0.15 LSB` after background LMS), VCO `L(1 MHz) = -118 dBc/Hz`, `P = 12 mW`.
1. Run `python <skill>/scripts/serdes_calc.py fracpll --fout 11.0005e9 --fref 200e6 --fc 2e6 --dsm-order 2 --dtc-bits 10 --dtc-phases 2 --dtc-inl-lsb 0.15 --double-sample --vco-pn-1m -118 --power 12m`:
   - Double-sampling holds the `XO` + buffer contribution to **`4.83 fs rms`** (`-137.5 dBc/Hz` output floor).
   - `1/2` range reduction shrinks the `DTC` full scale to **`90.9 ps`** (`LSB = 88.8 fs`, effective `DTC` thermal jitter `= 37.5 fs` → **`10.7 fs rms`** closed-loop contribution).
   - Total random jitter **`RJ = 30.3 fs rms`**, worst-case in-band **`500 kHz` fractional spur `= -67.0 dBc`** (`total RJ + spur = 31.7 fs rms`), **`FoM_J = -259.6 dB`**, **`FoM_jitter,N = -277.0 dB`**.
2. Cascaded alternative (`--cascaded`, `--power 18m`): `Q-error` down `34.8 dB` without a DTC, `RJ = 28.5 fs`, spur `-86.0 dBc`, `1.5x` power.
