# Speed-Power Limit Engine, Bilateral Feedback & Topology Feasibility Envelope

Use this guide whenever pushing a given process node toward its **maximum achievable clock rate, data rate, or gain-bandwidth (`GBW`) at minimum power**, or when choosing/optimizing amplifier and high-speed analog topologies (`analog_calc.py ftlimit`, `analog_calc.py feedback`, `spec_check.py space`).

---

## 1. Extracting Maximum Speed & Minimum Power from Any PDK (`ftlimit`)

Square-law intuition ("just burn more current and lower $V_{\text{ov}}^{-1}$") fails catastrophically near a process's transit-frequency ceiling $f_T$. Every MOS stage obeys two coupled physical laws:

1. **Speed-Efficiency Peak $\max\!\big(f_T \cdot (g_m / I_D)\big)$:**
   - Weak inversion ($g_m/I_D > 22\,\text{V}^{-1}$): high $g_m/I_D$, but $f_T$ collapses $\propto I_D$ → huge transistor width $W$, massive self-capacitance $C_{dd}$.
   - Deep strong inversion ($g_m/I_D < 6\,\text{V}^{-1}$): $f_T$ saturates due to velocity saturation and mobility degradation, burning **3–4× DC current** for $< 15\%$ extra $f_T$ while eating $V_{DS,\text{sat}}$ headroom.
   - **Optimal speed-per-watt point:** query the PDK LUT with `analog_calc.py ftlimit --table <nmos_lut.csv> --l <Lmin>` — the peak of $f_T \cdot (g_m / I_D)$ (typically $g_m/I_D \approx 11\text{–}15\,\text{V}^{-1}$) delivers maximum bandwidth per milliwatt, while the **$85\%\text{-}f_{T,\text{peak}}$ knee** ($g_m/I_D \approx 9\text{–}11\,\text{V}^{-1}$) is the hard floor below which further overdrive wastes power.
2. **Moderate-Inversion $g_3 = 0$ Linearity Sweet Spot (`HD3` Null / Peak `IIP3`):**
   - Because $g_m(V_{GS})$ transitions from exponential (weak inversion, $g_3 > 0$) to sub-linear velocity-saturated (strong inversion, $g_3 < 0$), $g_2 = \partial g_m / \partial V_{GS}$ reaches a local maximum in moderate inversion where **$g_3 = \partial^2 g_m / \partial V_{GS}^2 = 0$** (`ftlimit` locates this exact `|VGS|` and `gm/ID` directly from the LUT). Biasing differential LNAs, Gm-C filters, and linear CTLE/VGA stages near this inflection point cancels 3rd-order `IM3`/`HD3` at low current.
3. **The Self-Loading Asymptote ($r = f_{\text{target}} / f_{\text{ceil}}$):**
   - With drain self-capacitance $C_{dd} = \gamma_{\text{self}} C_{gg}$ ($\gamma_{\text{self}} \approx 0.45\text{–}0.70$), a single gain stage's unloaded bandwidth ceiling is:
     $$f_{\text{ceil}} = \frac{g_m}{2\pi C_{dd}} = \frac{f_T}{\gamma_{\text{self}}}$$
   - Driving external load $C_L$ to $f_{\text{target}}$ requires:
     $$g_m = \frac{2\pi f_{\text{target}} C_L}{1 - f_{\text{target}} / f_{\text{ceil}}}, \qquad P_{\text{DC}} \propto \frac{1}{1 - r}$$
   - **Hard rule:** once $r = f_{\text{target}} / f_{\text{ceil}} \ge 0.50$ ($C_{\text{self}} \ge C_L$), widening $W$ costs hyperbolic power ($>2\times$ penalty; impossible as $r \to 1$). Stop brute-force sizing and engage one of the **five architectural speed multipliers** below.

---

## 2. Five Architectural Multipliers to Beat a Slow Process's RC Wall

| Technique | Speed / BW Multiplier | Extra DC Power | How It Works & Stability Guardrail |
|---|---:|---:|---|
| **1. Current-Mode `gm + Inverter-TIA` (Cherry-Hooper)** | **`2.0–3.5×`** vs high-$Z$ CS stage | Low (current reuse) | Summing currents into a shunt-feedback inverter TIA drops internal node impedance from $R_L$ to $1/g_{m,\text{TIA}}$, breaking Miller multiplication and pushing internal poles near $f_T$. |
| **2. Inductorless Active-Inductor / `-C` Neutralization** | **`1.55–1.85×`** | `10–25%` (or `0%` for passive `-C` cross-cap) | Cross-coupled $C_n$ across differential drains cancels $C_{gd}$ Miller + part of $C_L$; diode+resistor gate load synthesizes inductive $Z_L(s)$. **Guardrail:** keep $C_{\text{neg}} \le 0.70 \cdot C_{\text{pos,min}}$ at `FF_cold` so net conductance/capacitance never latches. |
| **3. Passive Shunt-Peaking ($L_{\text{peak}}$ in series with $R_L$)** | **`1.72×`** (max-flat $m=0.414$) to **`1.85×`** ($m=0.707$) | **`0 mW`** | $L_{\text{peak}} = m R_L^2 C_L$ delays current into $R_L$ so $C_L$ charges first, adding an LHP zero + complex pole pair without touching DC headroom. |
| **4. Symmetrical Bridged T-Coil ($k = 0.33\text{–}0.50$)** | **`2.72–2.83×`** | **`0 mW`** | Absorbs ESD/pad/input $C_L$ into a constant-resistance lattice (`serdes_calc.py tcoil`), nearly tripling bandwidth into a $50\,\Omega$ termination. |
| **5. Sub-Rate / Time-Interleaved Parallelism (`1/2`, `1/4`, `1/8`-rate, `M`-way TI)** | **`2×, 4×, 8×, M×` data/sample rate** | **Saves `2–5×` power** near $f_{\text{ceil}}$. | When $f_{\text{Nyquist}}$ or $f_{\text{clk}} > 0.35 f_{\text{ceil}}$ at `SS_hot`, splitting into $M$ parallel phases drops per-slice speed back to $r < 0.25$ where $P$ scales linearly instead of blowing up at $1/(1-r)$. Cost: phase skew (`QEC`) & mux/TI calibration. |

```text
python <skill>/scripts/analog_calc.py ftlimit --table nmos_lut.csv --l 0.18 --f-target 2e9 --cl 50f --vdd 1.8
```
(Placeholder numbers: use the LUT's own `Lmin`, the real target rate, load and supply.)

---

## 3. Bilateral Asymptotic-Gain Feedback & Reverse Noise Budgeting

Classical $H = A / (1 + A\beta)$ assumes unilateral forward amplification and zero direct feedthrough. In nanoscale CMOS, feedback networks ($R_F \parallel C_F$ in TIAs/active-RC filters, Miller $C_c$, gate-drain $C_{gd}$) conduct **bilaterally** at high frequency. Use the **Asymptotic-Gain Model** (`analog_calc.py feedback`):

$$H(s) = A_\infty(s)\,\frac{L(s)}{1 + L(s)} + \frac{\rho(s)}{1 + L(s)}$$

- $A_\infty(s) = \lim_{g_m \to \infty} H(s)$: ideal closed-loop transfer set purely by passive ratios ($-Z_F$ for TIA, $-Z_F/Z_S$ for inverting amp).
- $L(s)$: true return ratio of the active transconductor $g_m$ with port terminations in place.
- $\rho(s) = H(s)\big|_{g_m = 0}$: **direct passive leak** from input to output when $g_m = 0$ — the exact origin of the RHP feedforward zero $f_z = g_m / (2\pi C_F)$ and degraded high-frequency isolation.
- **Blackman's Impedance Relation:** $Z_{\text{port,cl}} = Z_{\text{port}}(g_m=0) \cdot \frac{1 + L_{\text{short}}}{1 + L_{\text{open}}}$.
- **Reverse Noise Budgeting:** before sizing any transistor, allocate total input-referred noise variance $\overline{i_{n,\text{in}}^2}$ (or $\overline{v_{n,\text{in}}^2}$) into explicit shares (e.g., $45\%$ to $R_F$, $55\%$ to core $g_m$ including high-frequency $(2\pi f C_{\text{in}})^2$ noise peaking) and solve directly for $R_{F,\min}$ and $g_{m,\min}$:
  ```text
  python <skill>/scripts/analog_calc.py feedback --mode tia --gm 12m --ro 4k --rf 2.5k --cf 25f --cin 150f --cl 40f --in-rms-max 450n --bw 5G
  ```

---

## 4. Amplifier Topology Feasibility Envelope & Optimization Space Audit

Before tuning sizes, verify the chosen topology sits inside its physical `(VDD, A0, GBW/f_T, CL)` feasibility envelope (typical envelope for common amplifier topologies):

| Supply & Load Regime | Gain Target $A_0$ | Speed / Settling Regime | Best-Fit Topology Family | Eliminate Immediately |
|---|---|---|---|---|
| $V_{DD} \ge 1.0\,\text{V}$, single-stage capacitive $C_L$ | $25\text{–}42\,\text{dB}$ | Ultra-high `GBW` ($0.1\text{–}0.35\,f_T$), max PM | **5T OTA** / **Symmetrical Current-Mirror OTA** | 3-stage NMC (unneeded pole complexity) |
| $V_{DD} \ge 1.0\,\text{V}$, medium/large $C_L$, quiet CM | $50\text{–}72\,\text{dB}$ | Fast linear settling, low noise | **Telescopic** (narrow ICMR) / **Folded Cascode** / **Recycling FC (`K=3` → `2× Gm, 3× SR` at same $I_{DD}$)** | 2-stage unbuffered if $C_L$ varies $10\times$ |
| $V_{DD} = 0.7\text{–}1.0\,\text{V}$, wide output swing ($\ge 70\%\,V_{DD}$) | $55\text{–}80\,\text{dB}$ | Moderate `GBW`, rail-to-rail out | **2-Stage Miller + Nulling $R_z$ (or Ahuja cascode Miller)**; heavy slew → **Monticelli Class-AB 2nd stage** | Telescopic / Gain-boosted cascode (no swing) |
| $V_{DD} \le 0.8\,\text{V}$, huge $C_L$ ($> 5\,\text{pF}$) | $80\text{–}110\,\text{dB}$ | Precision sensor / LDO / audio | **3-Stage RNMC (Reversed Nested Miller)** or **Damping-Factor-Controlled NMC** (`nodal` $\zeta \ge 0.707$) | Forward NMC when $g_{m3}$ cannot exceed $8\,g_{m1}$ |
| Switched-cap ADC / MDAC ($C_L$ known, clocked) | $65\text{–}90\,\text{dB}$ | Ultra-low energy per sample (`FoM`) | **Gain-Boosted FC** (continuous) or **FIA / Ringamp** (`analog_calc.py fia`, zero static $I_Q$) | Class-A 2-stage burning static slew current |
| Sub-$\mu\text{V}$ DC offset & $1/f$-free $\text{mHz–kHz}$ AFE | $80\text{–}120\,\text{dB}$ | Precision bio / current sense | **Chopper CCIA + Ripple-Reduction Loop (RRL) + Impedance-Boost** (`analog_calc.py ccia`) | Bare unchopped CMOS pair ($1/f$ + mV offset) |

### Post-Iteration Sanity & Search-Space Checks
1. **Small-Signal vs Large-Signal Gain Parity:** always check that large-signal transient step/sine gain (`tran_gain` / `THD`) agrees with `ac_gain` (if `ac_gain = 65 dB` yet a `100 mVpp` output swing clips or drops `20 dB`, one stage sits near triode).
2. **Search-Space Boundary-Clustering & Pre-PEX Guardband (`spec_check.py space`):** after `>= 5` sensitivity/BO trials or before layout handoff, run:
   ```text
   python <skill>/scripts/spec_check.py space --bounds "WF_IN:1u:8u,ITAIL:20u:120u" --history trials.csv --objective fom --maximize --spec spec.json --results best.csv --pex-shift "GBW:-20%,PM:-6"
   ```
   - `UPPER/LOWER-BOUND CLUSTER`: top candidates piled against a search bound → widen that bound (`2×`) or unfix its coupled bias knob.
   - `LOW IMPACT`: freeze dead knobs (`|r| < 0.12`) to cut optimization runs by `2–3×`.
   - `PEX WILL FAIL`: strengthen schematic `GBW`/`PM`/`F_MAX` margin **before** layout so post-extraction parasitics do not break signoff.
