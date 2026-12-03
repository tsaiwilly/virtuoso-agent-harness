# SerDes IBIS-AMI Behavioral Signoff & PAM4 Error-Propagation Reference

On-demand reference for bridging transistor-level SerDes TX/RX blocks (Spectre schematics) with system-level **IBIS-AMI (IBIS 8.0)** link simulators (EDA channel analyzers) and evaluating multi-level **PAM4 DFE burst-error propagation**.

---

## 1. Transistor-Level to IBIS-AMI Model Handoff (`IBIS` Analog Front-End + `AMI` Algorithmic Core)

An IBIS-AMI deliverable splits a transceiver into two strictly separated halves so system integrators can simulate $10^7\text{–}10^{12}$ bits in seconds without exposing proprietary transistor netlists:

| Layer | File | Physical Effects Captured | How to Extract from Virtuoso / Spectre |
|---|---|---|---|
| **Analog I/O Buffer (`[Model]`)** | `.ibs` | Pad/ESD capacitance $C_{\text{comp}}(V, f)$, differential termination I-V tables (`[Pullup]`, `[Pulldown]`, `[GND_clamp]`, `[POWER_clamp]`), package RLC / Touchstone `.s4p`, launch rise/fall ramps | DC sweep pad voltage `[-VDD, 2*VDD]` with TX driving high/low/tristate (re-reference clamp currents so ON-resistance isn't double-counted); extract `C_comp` from `sp` $\text{Im}(Y_{11})/\omega$ across frequency. |
| **Algorithmic Equalizer & CDR** | `.ami` + shared lib | TX FFE tap weights, RX CTLE poles/zeros (`pole-zero` or `S21` table), VGA saturation curve, DFE slicer thresholds & tap adaptation, CDR phase-tracking bandwidth | Export small-signal CTLE `Sdd21(f)` across all `code` settings + large-signal `DC`/`PSS` compression curve $V_{\text{out}}(V_{\text{in}})$ ($g_3$ THD); match behavioral filter poles/zeros within $\pm 0.3\,\text{dB}$ up to $1.5\,f_{\text{Nyquist}}$. |

### `AMI_Init()` (Statistical Mode) vs `AMI_GetWave()` (Time-Domain Bit-by-Bit Mode)
- **`AMI_Init()` (`Init_Returns_Impulse = True`):** convolves the channel + package + TX/RX linear impulse response $h(t)$ once and computes statistical eye / bathtub contours down to $\text{BER} = 10^{-15}$ assuming **LTI superposition** and fixed EQ taps.
  - **Cannot capture:** SS-LMS tap wander, CDR hunting/limit cycles, DFE burst error propagation, or AGC/CTLE compression on long run-length patterns.
- **`AMI_GetWave()` (`GetWave_Exists = True`):** streams waveform samples UI-by-UI through nonlinear saturation, adaptive FFE/CTLE/DFE LMS loops, and bang-bang/baud-rate CDRs, returning equalized `wave_out` and `clock_times`.
- **Golden Equivalence Gate (IBIS 8.0 `[AMI Test Configuration]`):** at low amplitude with adaptation frozen (`lms_freeze = 1`) and `DFE = 0`, `AMI_GetWave()` output on a PRBS pattern **must match** `AMI_Init()` convolved impulse response within `< 1%` RMS; any gain or 0.5-UI delay mismatch invalidates the AMI model.

---

## 2. PAM4 DFE Error Propagation & Burst Penalty (`1+αD` MLSD vs Hard-Slicer DFE)

In a $M$-ary (`NRZ`: $M=2$; `PAM4`: $M=4$, levels $\{-3, -1, +1, +3\}$) hard-decision DFE with normalized 1st post-cursor tap $\alpha_1 = h_1 / h_0$:

1. **Error-Propagation Probability ($p_{\text{prop}}$):**
   - When noise causes an adjacent-symbol slicer error of $\pm 2$ PAM4 units ($\Delta d = 2$, distance $2 \cdot V_{\text{eye}}/2$), tap $h_1$ injects an erroneous feedback kick of $\pm 2 h_1$ on the **very next UI**.
   - If $|h_1|$ approaches the half-eye threshold $d_{\min} = h_0 / 3$ (i.e. $\alpha_1 \ge 0.33$), one random noise error triggers a geometric burst of consecutive errors with continuation probability:
     $$p_{\text{cont}} \approx \frac{M - 1}{M} = 0.75 \quad (\text{PAM4 when } \alpha_1 \ge 0.33;\ 0.50 \text{ for NRZ when } \alpha_1 \ge 1.0)$$
   - Average burst length $L_{\text{burst}} = \frac{1}{1 - p_{\text{cont}}} \approx 4\text{ UI}$ (degrading raw pre-FEC `SER` by $3\text{–}5\times$ and breaking RS-FEC symbol interleaving if burst length exceeds FEC symbol boundary `10 bits = 5 PAM4 UI`).
2. **Design Rule for High-Loss Channels (`> 25 dB` @ Nyquist):**
   - Keep uncancelled post-cursor ratio **`|h_1 / h_0| <= 0.25..0.30` in PAM4** by shifting precursor/postcursor equalization onto **TX FFE + RX CTLE**, OR use **`1 + αD` duo-binary partial-response shaping + 4-state Viterbi `MLSD`** (`serdes_calc.py mmse --alpha 0.7..0.85`), which turns $h_1$ into useful signal energy with **zero DFE error propagation**.

---

## 3. SerDes Block-to-Link Signoff Checklist

1. **Passivity & Causality of `.s4p` Package/Channel Models:** run `serdes_calc.py s4p <channel.s4p>` to confirm singular values $\sigma_{\max}(S(f)) \le 1.001$, DC extrapolation down to $0\,\text{Hz}$, and explicit differential pin pairing (`1-3, 2-4` vs `1-2, 3-4`) before cascading CTLE/TX.
2. **Return-Loss Mask (`RL_d = Sdd11`, `RL_cm = Scc11`):** T-coil + ESD + RX termination must meet IEEE/PCIe/UCIe differential return loss (`<= -10 dB` at low freq, sloped mask to Nyquist) **and** common-mode return loss (`Scc11 <= -6 dB` via split center-tap `R_term = 2 × 50 Ohm` bypassed to `V_CM` with `10–50 pF`) so common-mode reflections do not convert back into differential ISI (`Sdc11`).
3. **Separate Jitter Classes (`RJ`, `DJ/ISI`, `PJ/SJ`, `DCD`, `EOJ`):** never report a noiseless 127-bit PRBS7 transient eye opening as `Total Jitter @ 1e-12`. Combine PRBS13+/statistically convolved `ISI` with Spectre `pnoise`-integrated `RJ` (`serdes_calc.py tj` / `sspll`) and even-odd duty/quadrature skew (`EOJ`).
