# Block card: ADC-DSP wireline RX (112G/224G class): wideband AFE, time-interleaved SAR ADC and DSP equalization

Devices: broadband pad network (bridged T-coil or a multi-coil network + distributed ESD + `50-Ohm` termination) → **wideband AFE (CTLE + VGA)**: a CML source-degenerated CTLE, or an inverter-based transadmittance–transimpedance (Cherry-Hooper-style) stage on a regulated supply → **`M_1 × M_2` hierarchical track-and-hold (`e.g. 4×16` or `8×8 = 64-way` bootstrapped switches + buffer)** → **`M`-way time-interleaved (`TI`) `6–7 bit` SAR ADCs** (asynchronous, optionally loop-unrolled) → **DSP** (`16–32 tap` MMSE FFE + `1-tap` speculative DFE, **or** `1 + alpha*D` partial-response target + reduced-state Viterbi `MLSD`; baud-rate CDR; background TI offset/gain/timing-skew calibration).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `56 – 224+ Gb/s` PAM4 / PAM6 over medium-to-long-reach channels (`25 – 42+ dB` loss at Nyquist: IEEE 802.3ck/dj, CEI-112G/224G-LR, PCIe Gen6/7) where `15–32` FFE taps, reflection cancellation, and `MLSD` are needed → **`TI-ADC + DSP` RX** | Channel loss `<= 10–16 dB` (`XSR / VSR / UCIe`) where `< 1.2 pJ/b` and `< 1 ns` latency forbid DSP power → analog slice CTLE + quarter-rate slicers (or `2b/3b` mini-ADC without heavy DSP, [references/serdes/ucie_d2d_optical_lpo.md](ucie_d2d_optical_lpo.md)) |
| Channel loss `>= 34–42 dB` where a full-response (`FR`) FFE amplifies Nyquist thermal/crosstalk noise by `15–22 dB` → **analog AFE + MMSE FFE shaping to `1 + alpha*D` (`duobinary`) + reduced-state `MLSD`** | Moderate loss (`20–30 dB`) where an FR MMSE FFE + `1–2 tap` DFE already reaches pre-FEC `BER < 1e-6` (`KP4 FEC` threshold `~2.4e-4`) → skip `MLSD` hardware |
| Low-supply advanced node needing wide AFE peaking at tens of GHz, compact layout and high linearity → **inverter-based transadmittance–transimpedance AFE** (or a CML CTLE if headroom allows) | Higher-supply node at moderate baud rates (`<= 28 GBd`) → standard NMOS CML `RS/CS` CTLE ([references/serdes/ctle.md](ctle.md)) |

## Typical specs and limits

| Metric | Typical (`112G / 224G PAM4`) | Comment |
|---|---|---|
| Baud rate & Nyquist `f_N` | `56 GBd` (`f_N = 28 GHz`) / `112 GBd` (`f_N = 56 GHz`) | Pre-FEC target BER with KP4 / concatenated FEC: **`1e-5` to `1e-4`** (`Q ~= 3.7 – 4.3`, NOT `7.03`) |
| TI-ADC resolution & ways `M` | **`6 – 7 bits`**, `M = 32 – 64` (`f_slice = 1.5 – 3.5 GS/s`) | Nyquist **effective `SNDR = 27 – 32 dB` (`4.2 – 5.0 ENOB`)**; `>= 8 bits` wastes `4x` ADC power because clock `RJ` (tens of fs) & TI skew cap HF `SNDR`. |
| Front-end T/H track bandwidth | `>= 0.70 – 0.85 × f_baud` (`>= 40 GHz` / `>= 85 GHz`) | Hierarchical `4×16` or `8×8` rank-1 + rank-2 T/H isolates `64` SAR loads from the AFE. |
| AFE boost & THD | `12 – 20 dB` peaking, **`THD <= -34 to -40 dB`** at `0.5–0.7 Vppd` | **Never clip in the AFE or ADC.** DSP FFE is linear — any analog compression before the ADC cannot be inverted by DSP. |
| Residual TI skew / gain / offset | **`sigma_skew <= 40–60 fs rms`**, `gain <= 0.5 %`, `Vos <= 1 mV` | At `f_in = 56 GHz`, `100 fs` uncalibrated skew alone limits `SNDR` to `29.1 dB` (`-20*log10(2*pi*f_in*sigma_skew)`). |

## Key equations

- **Transadmittance–transimpedance (Cherry-Hooper-style) stage (`G_m = g_mN + g_mP` of an inverter into an inverter TIA with feedback `R_F`):**
  `Z_in,TIS ~= (R_F + R_out,inv) / (1 + G_m,tis * R_out,inv) ~= 1 / G_m,tis + R_F / A_tis` (the low-impedance summing node lowers the inter-stage RC time constant by about `A_tis`), overall DC/peak voltage gain `~= -G_m,tas * R_F`. Splitting the transadmittance stage into a main path plus a parallel high-pass path (`C_S, R_S`) tunes the Nyquist boost while holding the DC gain fixed. A CML CTLE ([references/serdes/ctle.md](ctle.md)) is the simpler alternative when supply headroom allows.
- **TI-ADC high-frequency `SNDR` budget (`V_sig,rms = V_fs / (2*sqrt(2))`, input tone `f_in`):**
  `10^(-SNDR/10) = (2 / (3 * 2^(2B))) + (v_n,th / V_sig,rms)^2 + (2*pi * f_in * sigma_RJ)^2 + (2*pi * f_in * sigma_skew)^2 + sigma_gain^2 + (sigma_Vos / V_sig,rms)^2`.
  Notice `sigma_RJ` spreads broadband noise, whereas `sigma_skew` creates `M - 1` coherent interleaving image spurs at `k * f_baud / M +- f_in` that masquerade as ISI/crosstalk inside the DSP.
- **MMSE FFE + DFE vs `1 + alpha*D` Partial-Response (`PR`) + Viterbi reduced-state `MLSD`:**
  - Optimal MMSE FFE vector `w` for target response `h_target` (`[1, 0..]` for FR, `[1, alpha, 0..]` for PR):
    `w_opt = (H_unc^T * H_unc + (sigma_n^2 / sigma_a^2) * I)^(-1) * H_unc^T * h_target`.
  - FFE noise power enhancement is `||w||^2`. Because `(1 + alpha * z^-1)` has magnitude `sqrt(1 + alpha^2 + 2*alpha*cos(2*pi*f/f_baud))` — dropping to **`1 - alpha` at Nyquist `f_baud/2`** (`a spectral null when alpha = 1`) — targeting `1 + alpha*D` (`alpha = 0.5..1.0`) avoids boosting Nyquist noise where channel loss is `35–42 dB`, while a 4-state reduced-state `MLSD` recovers sequence distance.

## Sizing procedure

1. **Audit the TI-ADC + Clocking bottleneck first (`serdes_calc.py tiadc`):**
   ```text
   python <skill>/scripts/serdes_calc.py tiadc --baud 100e9 --ways 64 --bits 6 --vfs 0.6 --vn-rms 1.2m --rj 65f --skew 50f --gain-err 0.005 --offset 1m
   ```
   - Pick `bits = 6` (or `7` for `>= 38 dB` LR channels where post-ADC digital gain needs finer quantization floor) and `ways = 32..64` so `f_slice = f_baud / ways <= 1.5..3.0 GS/s` (`loop-unrolled asynchronous SAR` closes `6–7` bit cycles in `< 350 ps` with zero internal bit clock).
2. **Partition Analog CTLE vs Digital FFE/DFE/MLSD (`serdes_calc.py mmse`):**
   - **Golden ADC-DSP partition rule:** do **NOT** try to open the eye completely in the analog CTLE. Over-peaking the analog CTLE boosts analog HF noise and clips large low-frequency patterns. Set the analog AFE to equalize **roughly `40–55 %` of the Nyquist channel loss (`12–18 dB` analog boost on a `35 dB` channel)** — shortening the pulse tail so a `16–24 tap` digital FFE + `1-tap` DFE / `1+alpha*D` `MLSD` handles the rest without ADC clipping.
   - Run `serdes_calc.py mmse` on the AFE-equalized pulse cursors to compare Full-Response vs `1 + alpha*D` `MLSD`:
     ```text
     python <skill>/scripts/serdes_calc.py mmse --cursors "0.03,0.09,0.21,0.16,0.10,0.06,0.04,0.02,0.01" --ffe-taps 15 --ffe-pre 4 --dfe-taps 1 --snr-db 24 --pam 4 --alpha 0.75
     ```
3. **Design the AFE and its supply:**
   - CML CTLE: follow [references/serdes/ctle.md](ctle.md).
   - Inverter-based AFE: a CMOS push-pull inverter (`MN + MP` sharing input & output, biased at its trip point `V_inv ~= VDD_reg / 2` through `R_F` DC feedback) has **`G_m = g_mN + g_mP` (`2x` current efficiency)**, **but `PSRR ~= 0 dB` if tied directly to raw `VDD`**. Power the inverter slices from a regulated supply; letting the regulator track a replica inverter holds `G_m * R_F` across PVT.
4. **Design the Hierarchical `M_1 × M_2` Front-End Sampler (`e.g. 4 × 16` or `8 × 8`):**
   - Rank-1 (`4` or `8` quadrature/octal phases at `28` or `14 GHz`): **bootstrapped NMOS switch** ([references/blocks/sample_hold_switch.md](../blocks/sample_hold_switch.md)) sampling onto intermediate hold cap `C_h1 = 40–80 fF`, buffered by a high-linearity source follower (`or neutralized push-pull buffer`) driving `8` or `16` Rank-2 SAR sub-ADCs.
   - **Critical Rank-1 rule:** Rank-1 clock edges define the **exact `112-GS/s` sampling instants**. Put `7–8 bit` fine digitally controlled delay lines (`DCDL`, step `<= 20–30 fs`) on the **Rank-1 `4/8` phases only** — Rank-2 clocks merely re-sample an already-held flat voltage, so Rank-2 jitter and skew do **not** hurt HF `SNDR`.

## Device-by-device tuning

| Block / Device | Role | Larger / More | Side effect / other move | Stop when |
|---|---|---|---|---|
| Transadmittance inverter slices (`enabled unit count`) | AFE gain / AGC & `v_n,AFE` | higher gain, lower input-referred noise | `C_in` ↑, output swing approaches compression (`THD ↑`) | ADC input swing fills **`75–85 %` of `V_fs`** (leave `15–25 %` crest-factor headroom against clipping) |
| `R_F` & series peaking `L_f` (transimpedance stage) | transimpedance gain & Nyquist bandwidth | `R_F ↑`: gain ↑, bandwidth ↓; `L_f` extends `-3 dB` BW `~1.6x` | excessive `L_f` causes group-delay ripple that costs extra FFE taps. | Bessel-like flat group delay up to `0.6 * f_baud` |
| Rank-1 `M_boot` & `C_h1` (`4/8-way` T/H) | `85 GHz` track BW, `HD3`, `kT/C_h1` | `W_boot ↑`: `R_on ↓` (track BW ↑); `C_h1 ↑`: `kT/C ↓` | `W_boot ↑` adds nonlinear `C_db` & clock load; `C_h1 ↑` lowers `1/(2*pi*R_on*C_h1)`. | `R_on * C_h1 <= 0.18 * UI` (`> 99 %` tracking) & `THD <= -38 dB` at `f_N` |
| Rank-1 buffer (`SF` + current source) | isolates `16` Rank-2 SARs from `C_h1` | higher `g_m,sf` → faster settling into Rank-2 CDACs | follower attenuation `g_m / (g_m + g_mb + g_ds)` (~`0.82 V/V`) → use deep-N-well (`S=B`, `g_mb = 0`) | settles to `< 0.5 LSB` (`6–7b`) within `M_1 * UI * 0.4` |
| Loop-unrolled SAR comparators (one dedicated latch per bit) | removes the SAR feedback mux and comparator reset from each bit cycle | `1` comparator per bit avoids `6x` cycling clock | `6–7` comparator offsets per slice must be calibrated (`foreground/background`). | `f_slice` closes with `>= 15 %` timing margin at `SS_hot` |
| Rank-1 `QEC / Skew DCDL` (`step <= 25 fs`) | cancels `4/8`-phase timing skew spurs | finer step → lower residual `sigma_skew` | `DCDL` chain adds its own thermal `RJ` if too many stages. Keep fine `C-DAC` to `1–2` stages | skew image spurs `< -42 dBc` at `f_in ~= f_N` |

**Tuning order**
1. Pad + T-coil (or multi-coil) return loss (`Sdd11 <= -10 dB` to `0.75 * f_baud`) and AFE small-signal `AC` boost range + `THD` (`<= -36 dB` at max `V_fs`).
2. Rank-1 T/H + buffer standalone `pss + pac` / coherent-sine FFT at `f_in ~= 0.49 * f_baud`: verify **`SFDR >= 40 dB` and `SNDR >= 32 dB` before attaching the 64 SAR slices**.
3. Single SAR slice at `f_slice = f_baud / M`: verify noiseless + transient-noise `ENOB >= 5.3 bits` (`6b` ADC) or `6.1 bits` (`7b` ADC) at `SS_hot`.
4. Assemble `M`-way TI-ADC + background offset/gain/Rank-1-skew calibration, then run end-to-end channel + AFE + TI-ADC + `serdes_calc.py mmse` (`FR` vs `1 + alpha*D` `MLSD`) to optimize AFE peaking code for **minimum pre-FEC BER (NOT maximum AFE peaking)**.

**Recipes**
- **ADC `SNDR` is `35 dB` at `2 GHz` input, then plunges to `22 dB` at `50 GHz`:** inspect FFT bins. If discrete spurs appear at `f_s/4 +- f_in` or `f_s/8 +- f_in`, **Rank-1 quadrature/octal clock skew** is uncalibrated (`calibrate Rank-1 DCDLs!`); if the **noise floor rises uniformly across all bins** proportional to `f_in`, **sampling clock `RJ`** (`PLL + clock tree`) is too high (move to a lower-jitter PLL such as a sub-sampling PLL and to resonant clock buffers, [references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md)).
- **Raising AFE peaking from `14 dB` to `20 dB` makes post-DSP BER *worse*:** AFE output peaks on `11110000 -> 0101` transitions are **clipping the ADC full scale (`+-V_fs/2`)**. Back off AFE/VGA gain by `2–3 dB` and enable `1 + 0.7*D` partial-response shaping in the DSP (`serdes_calc.py mmse --cursors <h> --alpha 0.7`).
- **Loop-unrolled SAR slice shows missing codes at `6-bit` transitions:** each bit in a loop-unrolled SAR uses a **different physical comparator** (`CMP_1 .. CMP_6`). Relative offset mismatch between `CMP_k` and `CMP_{k+1}` directly causes missing codes unless every comparator is calibrated to the **exact same `0 V` differential reference** (`or 1 redundant cycle is added`).

## Testbench and measurements

Bench A — **Coherent Nyquist/near-Nyquist TI-ADC FFT + Channel PRBS13Q/31Q + DSP MMSE/MLSD link bench:**
| Metric | How |
|---|---|
| AFE gain family, group delay, noise & `RLM/THD` | Differential `ac`, `noise`, and two-tone / 4-level `tran` (`serdes_calc.py rlm`, `serdes_calc.py lin`) |
| TI-ADC `SNDR(f_in)`, `SFDR(f_in)`, skew spurs | Coherent sine near `0.05 * f_baud` (checks quantization/thermal/linearity) AND `0.48 * f_baud` (exposes `RJ` & `sigma_skew`): `serdes_calc.py tiadc` |
| End-to-end pre-FEC `BER` & `COM`-like SNR | Channel `.s4p` (`serdes_calc.py s4p`) + AFE + TI-ADC samples → `serdes_calc.py mmse` (`compare --alpha 0 vs --alpha 0.75`) |

## Sanity ranges

- Designing an `8-bit` (`49.9 dB` ideal) `112-GS/s` TI-ADC when clock `RJ = 80 fs` (`caps 56-GHz SNR at 31.0 dB`) → **severe architectural over-design** (`4x` wasted SAR CDAC & comparator power for `< 0.2 dB` total `SNDR` gain).
- Testing an inverter-based AFE with an ideal `0-Ohm` `vdc` supply hides its near-zero PSRR → **always include the real regulator and inject `10–20 mV` AC supply ripple (`xf`/`psrr`) in verification.**

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Spurs at `k * f_baud / M` (independent of `f_in`) | Per-slice DC offset mismatch `sigma_Vos` | Digital per-slice mean subtraction (`accumulator`) or comparator offset DAC | Negligible digital gates |
| Image spurs at `k * f_baud / M +- f_in` growing `20 dB/dec` with `f_in` | Rank-1 `M_1`-phase clock skew `sigma_skew` (`vs gain mismatch which is flat vs f_in!`) | Enable derivative/autocorrelation skew detector `E[|x_k - x_{k-1}|]` driving Rank-1 `DCDL`s. | `< 25 fs` DCDL step |
| Error floor `BER > 1e-4` on `38 dB` channel despite clean ADC | FFE noise enhancement (`> 18 dB`) or reflection beyond FFE span | Switch FR FFE to **`1 + 0.75*D` + 4-state reduced-state `MLSD`**, or add floating reflection taps | Small ACS DSP block |
| `HD2` & even-eye skew in an inverter-based AFE | P/N inverter trip-point mismatch or single-ended CM drift | Add AC coupling + independent P/N self-bias resistors (`R_bias >> R_F`) + DCC | Cap area |

## Trade-offs

Analog CTLE peaking shortens ISI memory (fewer DSP FFE taps) and reduces required ADC dynamic range, **but excessive analog peaking amplifies analog thermal noise and causes nonlinear compression that DSP can never undo**. `1 + alpha*D` partial-response + reduced-state `MLSD` trades a compact Viterbi ACS block for **a few dB of SNR (often an order of magnitude or more in pre-FEC BER) on `> 35 dB` channels**; check the gain on your own pulse response with `serdes_calc.py mmse`.

## Worked example

**Target:** `200 Gb/s` (`100 GBd`) PAM4 LR receiver (about `35 dB` Nyquist channel loss; after a `15 dB` analog AFE, pulse cursors are `0.03, 0.09, 0.21, 0.16, 0.10, 0.06, 0.04, 0.02, 0.01` at `24 dB` input pulse SNR; `64-way` `6-bit` TI-SAR with `RJ = 65 fs`, residual skew `50 fs`).
1. **TI-ADC budget:** run `python <skill>/scripts/serdes_calc.py tiadc --baud 100e9 --ways 64 --bits 6 --vfs 0.6 --vn-rms 1.2m --rj 65f --skew 50f --gain-err 0.005 --offset 1m`:
   - `f_slice = 1.56 GS/s`, Rank-1 T/H BW `>= 75 GHz`; Nyquist `SNDR = 30.4 dB` (`4.8 ENOB`), limited about `46 %` by the `65 fs` clock RJ and `27 %` by the `50 fs` TI skew (`6-bit` quantization is only `18 %`, so more bits would not help).
2. **Equalizer & MLSD choice:** run `python <skill>/scripts/serdes_calc.py mmse --cursors "0.03,0.09,0.21,0.16,0.10,0.06,0.04,0.02,0.01" --ffe-taps 15 --ffe-pre 4 --dfe-taps 1 --snr-db 24 --pam 4 --alpha 0.75`:
   - Full-Response (`15-tap FFE + 1-tap DFE`): `SNR = 15.2 dB`, `BER = 3.9e-3` (**fails** a KP4 FEC threshold of about `2.4e-4`).
   - **`1 + 0.75*D` partial-response + reduced-state `MLSD`**: less noise enhancement, effective sequence `SNR = 18.0 dB` (about `+2.9 dB`), pre-FEC `BER = 1.4e-4` (passes the KP4 threshold with margin).
