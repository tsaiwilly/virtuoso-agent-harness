# RF & mm-Wave front-end blocks: LNAs, Mixers and Transformer VCOs

Devices: **Inductively-Degenerated Cascode CS LNA** (input NMOS `M_1`, cascode `M_2`, source degeneration inductor `L_s`, series gate inductor `L_g`, optional gate-source padding cap `C_ex`, resonant LC tank or shunt-peaked load `Z_L`); **Wideband Noise-Canceling CG-CS / Cascoded-Inverter LNA** (`50-Ohm` matched common-gate or CMOS current-reuse stage + auxiliary inverting CS stage canceling channel noise & IM3); **Current-Commutating Passive / Active Gilbert Mixer** (transconductor `G_m`, `25 %` non-overlapping 4-phase passive switch quad or `50 %` active LO quad, TIA / RC baseband load); **Transformer series-resonant / class-F VCO** (`1:n` coupled transformer shaping `2nd/3rd` harmonics to flatten ISF or step up tank `Q`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Narrowband / multi-GHz wireless RX (`1 – 30 GHz`) needing **minimum Noise Figure (`0.8 – 1.8 dB`) simultaneously with `-15 dB` `50-Ohm` input match (`S11`)** → **Inductively-Degenerated Cascode CS LNA** | Multi-octave wideband RX (`0.1 – 10 GHz`) where bulky narrowband `L_g` is unacceptable or `V_DD <= 0.8 V` forbids cascode → **Noise-Canceling CG-CS / Current-Reuse Inverter LNA** |
| Decade-wideband `S11 < -12 dB`, inductorless small area, high `IIP3`, and `< 2 dB` `NF` → **Noise-Canceling CG-CS LNA** | Sub-`1 dB` narrowband cryogenic / satellite LNA → inductively-degenerated CS (or `3-stage` cascoded-inverter LNA with input `L`-match) |
| High-linearity blocker-tolerant zero-IF / low-IF RX (`IIP3 > +10 dBm`, near-zero `1/f` flicker noise at baseband) → **Voltage-Mode / Current-Mode `25 %-Duty` Passive Mixer + Baseband TIA** | High conversion gain at mm-Wave (`> 28 GHz`) where `25 %` rail-to-rail square LO clocks are impractical → **Active Gilbert-Cell Mixer** |
| Ultra-low phase noise (`FoM < -190 dBc/Hz`) breaking single-LC `V_DD` swing or `1/f^3` limits → **class-F (`3rd`-harmonic peaking) / series-resonant transformer VCO** | Moderate jitter / compact area without EM-modeled multi-coil transformer → standard CMOS LC VCO ([references/blocks/oscillator_vco.md](oscillator_vco.md)) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Input return loss `S11` | `<= -12 to -20 dB` across band | Never achieve `50-Ohm` match with a physical shunt `50-Ohm` resistor in an LNA (`instantly adds >= 3.0 dB to NF`) |
| LNA Noise Figure `NF` | Narrowband Ind-CS: `0.9 – 2.2 dB`; Wideband NC-CG: `1.5 – 3.0 dB` | Gate polysilicon/metal resistance `R_g` adds `10*log10(1 + R_g/50)` directly → **keep finger width `w_f = 0.5–1.5 um` (`double-contacted` if possible).** |
| Power gain `S21` & reverse isolation `S12` | `S21 = 14 – 24 dB`, `S12 < -30 dB` | Cascode `M_2` shields `C_gd1` Miller feedback, ensuring unconditional Rollett stability **`K_f > 1` (`mu > 1`) across ALL frequencies (`DC – f_max`).** |
| Linearity `IIP3` & `P_1dB` | LNA `IIP3 = -5 to +10 dBm`; `25%` Passive Mixer `IIP3 = +10 to +25 dBm`. | Passive mixer switches carry **zero DC current** → virtually zero `1/f` flicker noise in direct-conversion RX. |

## Key equations

- **Inductively-Degenerated Cascode CS LNA (`Z_in(s) = R_g + s*(L_g + L_s) + 1/(s*C_gs) + (g_m / C_gs)*L_s`):**
  - **Noiseless real `50-Ohm` input resistance:** `Re(Z_in) = R_g + omega_T * L_s = Z_0` → **`L_s = (Z_0 - R_g) * C_gs / g_m = (Z_0 - R_g) / omega_T`** (`typically 0.15 – 0.8 nH`, often realized by bondwire / on-chip ground-shielded micro-inductor).
  - **Resonant imaginary cancellation at `omega_0`:** `omega_0 * (L_g + L_s) = 1 / (omega_0 * C_gs)` → **`L_g = 1 / (omega_0^2 * C_gs) - L_s`**.
  - **Power-constrained `Q_L` optimization (`P_D`-constrained LNA):** if natural `C_gs` of a fast short-`L` FET is too small (`making L_g huge & lossy and Q_L = 1/(omega_0*C_gs*Z_0) >> 2`), **place an explicit high-Q MOM capacitor `C_ex` in parallel with `C_gs`** (`C_tot = C_gs + C_ex`). Adding `C_ex` lowers `Q_L` to `~1.5–2.5`, shrinks `L_g` to practical on-chip `nH` values (`higher inductor Q!`), without raising `I_D`.
  - Effective transconductance at resonance: `G_m,eff = g_m / (2 * omega_0 * C_tot * Z_0) = (omega_T / (2 * omega_0)) / Z_0`.
- **Wideband Noise-Canceling CG-CS LNA:**
  - Input match: `g_m,CG = 1 / Z_0 = 20 mS` (or complementary inverter `g_mN + g_mP = 20 mS` at half the DC current). Plain CG suffers `F >= 1 + gamma` (`~3.4 dB`).
  - **Exact channel-noise cancellation:** CG channel noise current `i_n,CG` creates **opposite-sign** voltages at the input (`+i_n * Z_0 / 2`) and CG drain (`-i_n * R_L,CG / 2`), whereas input signal `v_s` creates **same-sign** voltages (`+v_s/2` at input, `+(g_m,CG*R_L,CG)*v_s/2` at CG drain). Feeding the input to an inverting CS stage (`gain -A_CS`) and summing with CG drain **cancels `i_n,CG` thermal & `1/f` noise AND 1st-order `M_CG` nonlinearity when `A_CS = 1 + R_L,CG / Z_0`**.
- **Current-mode `25 %`-duty passive mixer + TIA:**
  Non-overlapping `25 %` LO phases ensure **two switches are never ON simultaneously**, preventing IQ crosstalk and raising conversion gain by `+3 dB` (`2*sqrt(2)/pi` vs `2/pi` for `50 %` LO), while transparently reflecting baseband TIA impedance up to `f_LO` (`bandpass impedance translation / N-path filtering`).
- **Transformer-coupled VCO (`L_p, L_s`, coupling **`k = 0.55..0.82` — NEVER assume `k = 1`.**):**
  Dual resonant peaks sit at `omega_L,H^2 = omega_0^2 / (1 +- k)` (symmetric); in class-F (`1:2` turns ratio tuned near `3*omega_0` / `2*omega_0`), `3rd`-harmonic voltage squaring flattens tank waveform crossings, shrinking `ISF_rms` (a few dB better FoM).

## Sizing procedure

1. **Run `analog_calc.py lna` (for LNA SNIM / NC-CG) and `analog_calc.py rf` (for wideband `.s2p` Edwards-Sinsky `mu > 1` stability & Cripps PA / balun synthesis):**
   ```text
   python <skill>/scripts/analog_calc.py lna --mode ind-cs --f0 2.4e9 --gm 25m --cgs 180f --rg 1.8 --rl 300
   python <skill>/scripts/analog_calc.py lna --mode nc-cg --f0 5e9 --z0 50 --rl 200
   python <skill>/scripts/analog_calc.py rf --s2p lna_wideband.s2p
   python <skill>/scripts/analog_calc.py rf --pa --class-mode ab --differential --vdd 1.2 --vknee 0.15 --pout-dbm 18 --f0 28e9
   ```
2. **Inductively-Degenerated Cascode LNA sizing:**
   - Bias `M_1` near the **minimum-`NF` current density `J_opt`** (`typically gm/ID = 10–14 V^-1`, `J_D ~ 0.1–0.2 mA/um` — remarkably invariant across CMOS generations), `L = Lmin`.
   - Use **narrow multi-finger layout (`w_f = 0.6–1.2 um`)** so `R_g = R_sheet * w_f / (3 * n_f * L) < 1.5 Ohm` (`double-side gate contacts cut R_g by 4x`).
   - If calculated `L_g > 6–8 nH` (`poor on-chip spiral Q < 8` adds huge thermal noise `R_series,Lg = omega_0*L_g/Q_Lg` directly at the gate), **add `C_ex` across `G-S` of `M_1`** until `Q_L ~= 2.0..3.5` and `L_g <= 4–6 nH`.
   - Size cascode `M_2` equal width to `M_1` (`shared source/drain diffusion in layout halves junction cap at the cascode node, suppressing cascode noise contribution at high frequency!`).
3. **Mandatory RF stability check (`Rollett K_f > 1` & `|Delta| < 1` from `DC` to `2 * f_T`):**
   - Series inductance on the cascode gate (`V_b,cas` routing wire) turns `M_2` into a **negative-resistance Colpitts oscillator at `10–30 GHz`**. Decouple `M_2` gate locally to `M_1` source ground with a low-Q damped MIM/MOM cap + small `10–30 Ohm` series damping resistor if needed.

## Device-by-device tuning

| Device / Element | Role | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|
| `L_s` (source degeneration) | sets `Re(Z_in) = R_g + (g_m/C_tot)*L_s` | `Re(Z_in) ↑` toward `50 Ohm` | **`G_m,eff` & `S21` ↓**, headroom unchanged (`DC = 0 Ohm`) | `Re(Z_in) == 50 Ohm` at `f_0` (`Smith chart center!`) |
| `L_g` (series gate inductor) | cancels `-j / (omega_0*C_tot)` | shifts `S11` dip **lower** in frequency | **parasitic series loss `omega_0*L_g/Q_Lg` adds directly to `R_g` (`hurts NF!`)**. Use `C_ex` to avoid huge `L_g` | `Im(Z_in) == 0` at `f_0` (`S11 <= -15 dB`) |
| `C_ex` (`G-S` pad cap on `M_1`) | decouples `Q_L` from `W_1` (`P_D`-constrained opt) | lowers `Q_L`, **shrinks needed `L_g`** | lowers `f_T,eff = g_m / (2*pi*(C_gs + C_ex))` → `NF_channel` ↑ if overdone | `Q_L ~= 2.0..3.5` (minimum total `NF` including finite `Q_Lg`) |
| `w_f` (finger width of `M_1`) | gate resistance `R_g ∝ w_f^2` (at fixed total `W`) | **`R_g ↑↑` → `NF` degrades fast.** | very narrow `w_f < 0.4 um` increases fringing `C_gd` / STI stress | `R_g <= 1.0–1.5 Ohm` (`NF` penalty `< 0.12 dB`) |
| `g_m,CS` in NC-CG LNA | cancels `M_CG` noise (`A_CS = 1 + R_L/Z_0`) | sweeps `NF` through a clear minimum notch. | `C_gs,CS` loads input node (`limits upper S11 bandwidth -> resonate with small input L!`) | `sp` noise analysis shows `M_CG` contribution `< 5 %`. |
| Passive mixer LO duty (`25 %` vs `50 %`) | conversion gain, `NF`, IQ isolation | `25 %` prevents switch overlap (`NF ↓ 2–3 dB`, `IIP2/IIP3 ↑`) | requires `2 * f_LO` divider + AND/NOR `25 %` clock generator power | `overlap == 0 ps` across `SS` to `FF`. |

**Tuning order**
1. Verify DC operating point (`op_table.py`), then run **`sp` (`S-parameter + SP noise`) with real `50-Ohm` `analogLib/port`s and finite inductor `Q`.** (Ideal `Q = inf` inductors under-predict `L_g`-dominated `NF` by `0.8–2.0 dB`).
2. Tune `L_s` on the Smith chart until `Z_in(f_0)` crosses the `r = 1` (`50-Ohm`) circle; then tune `L_g` (or `C_ex`) to slide along `r = 1` right onto `(50 + j0) Ohm` (`S11 < -18 dB`).
3. Plot **Rollett stability `K_f` (`kf(sp)`) and `B1f` from `10 MHz` to `50 GHz`**: fix any `K_f < 1` region before touching linearity.
4. Run two-tone `hb` / `pss + pac` (`qpss`) for `P_1dB` and **`IIP3`** (`two tones `f_1, f_2` spaced `1–10 MHz` apart; verify `IM3` slope is `3 dB/dB` at the chosen input power `-30..-20 dBm`.**).

**Recipes**
- **`S11` matches `-20 dB`, yet `NF = 3.8 dB` instead of `1.5 dB`:** inspect Spectre `sp` noise contributor table. #1 culprit (`80 %` of cases) is **series loss of a large `12 nH` on-chip `L_g` with `Q = 7`** (`R_series = 2*pi*2.4G*12n/7 = 25.8 Ohm` → adds `1.8 dB` right in front of the gate) or wide single-contact fingers (`R_g = 15 Ohm`). Add `100 fF` `C_ex` to cut `L_g` to `3.5 nH` and narrow `w_f`.
- **Cascode LNA oscillates out-of-band at `18 GHz` (`K_f = 0.6`):** `M_2` cascode gate bias trace has `300 pH` parasitic inductance (`Colpitts negative resistance at M_2 source`). Add `15 Ohm` series resistor directly at `M_2` gate pin.
- **Direct-conversion RX has poor `IIP2` (`IM2` baseband beat tone from out-of-band blocker):** LO feedthrough + passive mixer switch `V_TH` mismatch. Add `4-bit` gate-bias trim DAC on the `4` mixer switches + AC-couple LNA-to-mixer interface if low-IF allows.

## Testbench and measurements

Bench A — **2-port `sp` (`with doNoise=yes`, real `50-Ohm` `port`s, finite passive `Q`) + two-tone `pss/qpss` / `hb`:**
| Metric | How |
|---|---|
| `S11, S21, S12, S22`, `NF`, `NF_min`, `K_f` | Spectre `sp` (`ports=[PORT_IN PORT_OUT]`, `donoise=yes`) → check `S11 < -12 dB`, `NF`, and `Kf > 1` across full sweep. |
| `P_1dB` & `IIP3` | Sweep single-tone power (`P_1dB`), then two-tone (`f_1, f_2`) at `2` low power levels (`confirm 3:1 IM3 slope!`) → `IIP3 = P_in + (P_fund - P_IM3)/2` |
| Mixer conversion gain, `DSB/SSB NF` & `1/f` | `pss` (`fund = f_LO`) + `pac` (`RF -> IF`) + **`pnoise`** (`check 10 kHz flicker corner AND thermal floor; clarify SSB vs DSB NF by 3 dB!`) |

## Sanity ranges

- `NF < 0.3 dB` at `2.4–10 GHz` in bulk CMOS at `300 K` → **missing inductor `Q` loss, missing `R_g` gate resistance model (`use RF macro model with gate resistance enabled!`), or reading voltage gain instead of noise figure.**
- `IM3` rises at `1 dB/dB` or `5 dB/dB` instead of `3 dB/dB` → input tone power is too high (already near `P_1dB` compression) or simulator `reltol`/`maxacfreq` harmonic truncation is too coarse (`use conservative errpreset + >= 7–9 harmonics for IIP3!`).
- Transformer VCO simulated with `k = 1.0` ideal `mind` fails completely when replaced by EM `.s4p` → `k = 1.0` suppresses leakage inductance `L_leak = (1 - k^2)*L`, erasing the second resonant mode. Always model `k = 0.6–0.75` and finite `Q_1, Q_2` from the start.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| `S11` minimum is shallow (`-6 dB`) at `f_0` | Smith chart `Re(Z_in)` (`!= 50 Ohm`) | Adjust `L_s` (`Re(Z_in) = R_g + (g_m/C_tot)*L_s`: `L_s ↑` moves `Re` higher) | `S21` moves inversely |
| `S11` is `-20 dB` but shifted to `1.9 GHz` instead of `2.4 GHz` | `L_g + L_s` resonating `C_gs + C_pad` too low | Reduce `L_g` (or `C_ex`), accounting for `ESD + pad` capacitance. | Re-check `Re(Z_in)` |
| `K_f < 1` above `f_0` | Cascode gate impedance & `C_gd1` ground return | Damp cascode gate (`15 Ohm`), shorten source ground return (`shared Kelvin ground`) | `< 0.05 dB` NF |
| Passive mixer `NF` is `9 dB` instead of `4 dB` | `50 %` overlapping LO clocks shorting TIA virtual ground. | Switch to **`25 %` non-overlapping LO generator** and widen switches only until `R_sw ~ 10 Ohm` | `2*f_LO` clock power |

## Trade-offs

Inductive degeneration gives simultaneous **`S11` power match and near-`NF_min` noise match without noisy resistors**, **at the cost of narrowband spiral inductor area and sensitivity to finite `Q_Lg`**. Noise-canceling CG-CS gives **multi-GHz inductorless matching, low NF, and IM3 cancellation**, **at `~2–3x` higher DC current than a narrowband resonant LNA**.

## Worked example

**Target:** Wideband `0.5 – 5 GHz` inductorless Noise-Canceling CG-CS LNA (`Z_0 = 50 Ohm`, `R_L,CG = 200 Ohm`, `gamma = 1.2`).
1. Run `python <skill>/scripts/analog_calc.py lna --mode nc-cg --f0 5e9 --z0 50 --rl 200`:
   - Input match requires `g_m,CG = 20 mS` (using complementary CMOS current-reuse CG pair: `g_mN = 10 mS, g_mP = 10 mS` at `I_CG = 1.0 mA` for `gm/ID = 10`).
   - Plain CG floor without cancellation would be `3.42 dB`.
   - Exact noise-canceling auxiliary CS stage voltage gain **`A_CS = 1 + 200/50 = 5.00 V/V` (`14.0 dB`)** (`e.g. g_m,CS = 25 mS` into `200 Ohm`, `I_CS = 2.0 mA`) cancels `M_CG` thermal & `1/f` noise, dropping **`NF` to `1.41 dB`** at `3.0 mA` total current.
