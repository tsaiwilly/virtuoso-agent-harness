# Block card: Harmonic-shaped (class-C / class-F), multi-core & series-resonant VCOs

Devices: **Class-C LC VCO** (`MN1/MN2` pair with lowered DC gate bias `V_G,dc ~ 0.55–0.65 * VDD` + tail cap `C_tail` + **mandatory class-B-to-C startup servo**); **Class-F VCO** (`1:2` transformer or dual-mode RLCM tank presenting a **`3*f_0` DM peak** for a pseudo-square swing, optionally with a **`2*f_0` CM resonance** via center-tap `L_CM` + `C_CM` bank and a background dither loop that holds that resonance at `2*f_0`); **Multi-Core (`2/4/8-Core`) & Inductive Mode-Switching VCO** (`N_core` coupled cores + **mode-rejection resistors `R_mode`**, or lossless even/odd inductive switches); **series-resonant-tank VCO** (rail-to-rail switches driving a low-`r_s` series `L_s-C_s` tank with internal `Q_tank * VDD` swing). Baseline Class-B/Ring VCO: [references/blocks/oscillator_vco.md](oscillator_vco.md).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Tight power budget needing **a few dB better `FoM`** than class-B without complex multi-winding transformers → **Class-C LC VCO (with dynamic startup bias loop)** | Simple moderate-jitter (`> 150 fs`) clock where startup simplicity matters more than `3 dB` power → standard Class-B LC VCO ([references/blocks/oscillator_vco.md](oscillator_vco.md)) |
| Low-jitter SerDes / wireless LO where **both a high thermal `FoM` AND a low `1/f³` flicker corner (well below `1 MHz`, tail-free at low `VDD`)** are required → **class-F VCO with a `2*f_0` common-mode resonance** | Very wide (`> 2:1`) inductorless clock under a `25 MHz` injection/PLL bandwidth → Ring VCO inside an `MDLL / ILCM` ([references/serdes/mdll_ilcm_dll_clocking.md](../serdes/mdll_ilcm_dll_clocking.md)) |
| Single-core tank inductance would have to shrink to a few tens of pH (interconnect loss ruins `Q_L`) to meet the phase-noise target → **Dual-Core (`-3 dB`) or Quad-Core (`-6 dB`) Coupled class-F VCO** | Tight die area or modest PN requirement → single-core class-F VCO |
| Near-octave tuning range needed **without** degrading `Q_C` through large lossy cap-bank switches → **Inductive Dual/Quad-Mode-Switching Coupled VCO** | Narrow (`15 %`) single-standard SerDes clock → single-mode switched-MOM bank |
| Lowest absolute phase noise with a large power budget (tens to hundreds of mW) → **series-resonant-tank VCO** | Low-power wireline clock or thin-oxide process without thick-oxide/MIM high-voltage tank caps |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Peak `FoM` `@ 1–10 MHz` | Class-B: about `-186..-191`; class-C and class-F: a few dB better; the best LC VCOs sit near `-195 dBc/Hz` | Verify your own with `pss` + `pnoise` and `analog_calc.py vco`; a result better than about `-200 dBc/Hz` is a bench error |
| Tuning-normalized `FoM_T` | `FoM` plus the tuning bonus | `FoM_T = FoM - 20*log10(FTR / 10%)` rewards lossless inductive mode switching |
| `1/f³` flicker PN corner | Class-B: often near `1 MHz`; **with a `2*f_0` CM resonance: a few hundred kHz or lower** | A corner well below the PLL bandwidth keeps VCO flicker out of the integrated jitter. |
| Multi-core PN scaling (`N_core`) | Dual-core: **`-3.0 dB`** (`2x P`); Quad-core: **`-6.0 dB`** (`4x P`); Octa-core: **`-9.0 dB`** (`8x P`) | Keeps each core's inductor at a high-`Q` size instead of shrinking `L` toward a few tens of pH. |
| Parasitic oscillation mode margin | Desired mode startup gain `>= 1.8x` higher than all undesired modes | **Mandatory `R_mode` damping resistors** across out-of-phase coupling nodes in `2/4/8`-core tanks. |

## Key equations

- **Class-C Current-Pulse Efficiency:**
  Lowering `V_G,dc` so `V_G,dc + V_tank,pk < V_DD + V_TH` keeps `MN1/MN2` **out of triode** while `C_tail >> C_tank` forms narrow current pulses at the tank peak (`fundamental/DC ratio alpha_I -> 2` vs `1.27` in Class-B): **up to `20*log10(2/1.27) ~= 3.9 dB` lower `L(df)` at identical power.**
  *Trap:* at `t = 0` (`V_osc = 0`), low `V_G,dc` starves `gm` and **fails startup at `SS_hot`** unless a dynamic bias servo starts at `V_G,dc = VDD` (Class-B) and pulls `V_G,dc` down to `~0.55–0.65 * VDD` as swing builds.
- **Class-F: third-harmonic differential shaping:**
  A secondary tank impedance peak at **`3 * f_0`** (`|Z_DM(3*f_0)/Z_DM(f_0)|` a large fraction of one) adds a small `V_3 = zeta_3 * V_1`, forming a **flat-top pseudo-square wave**: steeper zero crossings and flat conduction headroom lower the `ISF` `Gamma_rms^2` by a few dB. Use a symmetrical dual-mode resonator (`DMR`) or `1:n` (`n = 1.5..2`) transformer (`keep |V_GS,pk| <= V_max!`).
- **Common-mode (`CM`) resonance at `2 * f_0`:**
  Even harmonics (`2 * f_0`) circulate strictly in the **common-mode path** (`L_CM` + `C_CM`). When `f_CM = 1 / (2*pi*sqrt(L_CM*C_CM)) == 2 * f_0`: (a) in-phase `2 * f_0` source bounce prevents triode entry **without a tail current source**, and (b) reactive `2 * f_0` current vanishes (**Groszkowski pushing `-> 0`** & **ISF DC `c_0 -> 0`**), collapsing the **`1/f³` corner from `~1 MHz` to a few hundred kHz or below** and nulling `df_0 / dV_DD`. Applying a tiny bias dither in background and servoing `C_CM` until **`df_0 / dV_bias == 0`** locks exact `2 * f_0` CM resonance across all bands and PVT.
- **Multi-Core Phase-Noise Scaling & Mode Ambiguity:**
  Coupling `N_core` identical oscillators (`L_1, C_1, I_1` per core) in-phase locks their tank voltages while averaging uncorrelated thermal/flicker noise: **`L_N(df) = L_1(df) - 10 * log10(N_core)`** (`-6.0 dB` for quad-core at `4 * P_1`, identical `FoM`).
  *Trap:* `N_core` coupled resonators possess `N_core` eigenmodes (`e.g. [0,0,0,0]` in-phase vs `[0,pi,0,pi]` out-of-phase). If parasitic coupling gives the undesired mode higher `Q * L`, the VCO jumps modes. Place **mode-rejection resistors `R_mode` between virtual-equipotential nodes of the desired mode**: for the desired `[0,0,0,0]` mode `I(R_mode) == 0` (**zero `Q` loss.**), whereas for any out-of-phase mode `R_mode` heavily damps `Q` and kills oscillation.
- **Series-resonant tank VCO:**
  Driving a series `L_s - C_s` tank (`series loss r_s = w_0 * L_s / Q_tank ~= 1–3 Ohm`) with hard rail-to-rail switches creates sinusoidal current `I_pk = (2/pi) * V_DD / (r_s + R_sw)` and internal node voltage **`V_int,pk = Q_eff * (2/pi) * V_DD`** (several volts), giving very low phase noise when `R_sw << r_s` and thick-oxide/MOM capacitors protect against breakdown.

## Sizing procedure

1. **Choose the VCO class with `analog_calc.py vco`:**
   ```text
   python <skill>/scripts/analog_calc.py vco --mode lc --topology cmos --class-mode f23 --cores 2 --l 300p --f0 12e9 --ql 16 --qc 40 --ibias 2.5m --gmid 12 --vdd 1.0 --f-corner 800e3 --offset 1e6 --f-range 0.30 --area-mm2 0.15
   ```
2. **Design the `f_0` DM + `2 * f_0` CM / `3 * f_0` DM Multi-Resonant Tank (class-F):**
   - Extract differential `Z_DM(f)` AND common-mode `Z_CM(f)` of the center-tapped / multi-tap octagonal inductor (`single-turn multi-tap inductor`: differential excitation sees mutual `+M`, common-mode excitation sees smaller `L_CM`).
   - Place a dedicated **common-mode switched-capacitor array `C_CM` (a few bits)** from the inductor center tap (or common-source tail node) to AC ground so `f_CM` tracks `2 * f_0` within `+-3 %` across every coarse differential band.
   - If adding `3 * f_0` shaping via transformer (`k_m ~= 0.5–0.7`), tune `(L_2 * C_2)` so the upper/secondary resonance lands at `3 * f_0` (`check secondary gate peak <= 1.1 * VDD`).
3. **If the single-core inductance would fall too low (poor `Q_L`) to meet the PN target, switch to `2`-core or `4`-core:**
   - Double `N_core` (`1 -> 2 -> 4`) while keeping each core's `L_1` at its high-`Q` size.
   - Couple identical phase nodes across cores using compact **square/figure-8 inductor sharing** (`cancels far-field magnetic pulling too!`) and insert `R_mode` (tens to about a hundred Ohm) across equipotential pairs (`verify zero current in R_mode under desired mode in PSS`).
4. **If designing Class-C:**
   - AC-couple cross-coupled gates (`C_ac >= 5 * C_gs`) and feed DC gate bias `V_G,dc` from an **op-amp tail-current servo**: `I_tail,ref` sets steady `I_bias`; at `t = 0` (`I_osc = 0`), the op-amp drives `V_G,dc -> VDD` (**guaranteed Class-B startup.**); once oscillating, rectified DC current rises and the op-amp pulls `V_G,dc` down to `~0.55–0.65 * VDD` (`pure Class-C steady state`).

## Device-by-device tuning

| Device / Element | Role | Value / Width ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|
| `C_CM` (`2*f_0` CM resonator bank) | locks `f_CM == 2 * f_0` across bands | lowers `f_CM` | detuning `f_CM` by `> 8 %` restores the `1/f³` corner from its low value back toward the Class-B corner. | `1/f³` corner at its minimum & `|df_0 / dVDD|` hits local minimum. |
| Transformer `k_m` & `C_gate / C_drain` (class-F) | aligns `3*f_0` peak & gate-to-drain ratio | sharper square edge (`lower ISF`) | secondary resonance shifts off `3*f_0` or **two fundamental modes split (`bimodal jump`)** if `k_m` wrong. | single clean `f_0` peak + secondary peak at `2.95–3.05 * f_0` |
| Class-C steady `V_G,dc` | sets conduction angle & avoids triode | higher `V_G,dc` → safer startup, **worse PN** (`approaches Class-B`) | too low `V_G,dc` → **squegging (amplitude motorboating between `C_tail` & bias op-amp)** | `V_D,min >= V_G,max - V_TH` & op-amp loop `PM >= 65°`. |
| `R_mode` (multi-core mode-damper) | kills `[0,pi]` / `[0,pi,0,pi]` undesired eigenmodes | higher `R` → weaker damping; `R -> 0` shorts mismatch currents | slight mismatch between cores causes tiny `I^2*R_mode` loss (`match core layout identically!`) | undesired mode loop gain `< 0.5` across all corners |
| Inductive mode switch `M_mode` (`Dual/Quad-mode`) | flips coupling sign (`L + M` vs `L - M`) for `2x` FTR | wider `M_mode` → lower `R_on` in low-freq mode | places `M_mode` at **differential virtual ground** where AC voltage is zero in the other mode (`zero Q penalty!`) | `FoM` roughly flat across the whole tuning range |

**Tuning order**
1. Simulate **passive tank `Z_DM(f)` and `Z_CM(f)` alone** (`ac` / `sp` 2-port) at min, mid, and max bank codes before adding transistors: confirm `f_CM / f_DM == 2.00 +- 0.05` and (with `3*f_0` shaping) `f_DM2 / f_DM1 == 3.00 +- 0.08` with zero bimodal equal-height `f_0` peaks.
2. For multi-core VCOs, run **transient startup from asymmetric random initial conditions** (`+2 mV` on core 1, `-2 mV` on core 2, `+1 mV` on core 3...) at `SS_hot` and `FF_cold` to **prove unconditional convergence to the single in-phase eigenmode** (`zero mode ambiguity`).
3. For Class-C VCOs, verify **no squegging (relaxation oscillation)** in `500 ns` transient step of supply/bias: keep bias-servo op-amp unity-gain bandwidth **`<= f_0 / 500` (`< 10 MHz`)** and damp `C_tail` pole.
4. Run autonomous `pss` (`nharm >= 9` so `2*f_0` and `3*f_0` harmonics are resolved accurately) + `pnoise` (`1 kHz .. 100 MHz`), verify the `1/f³` corner, `FoM`, `K_vdd` null, and transient oxide stress (`|V_GS|, |V_GD|, |V_DS|`).

**Recipes**
- **Class-C VCO amplitude oscillates up and down every `50 ns` (`squegging`):** the large tail capacitor `C_tail` + dynamic gate-bias servo op-amp forms a 2-pole envelope loop with `< 0°` phase margin. Shrink `C_tail` slightly (`keep C_tail ~= 4–6 * C_tank`, not `100x`) and slow down the bias op-amp dominant pole (`PM >= 65°`).
- **Class-F transformer VCO suddenly jumps several GHz in frequency between two adjacent cap-bank codes (`mode jumping`):** transformer tank has two coupled resonant peaks (`omega_L` and `omega_H`), and as `C_drain / C_gate` changed across codes, `-gm * Re{Z}` of `omega_H` overtook `omega_L`. Co-tune `C_gate` and `C_drain` banks together with a fixed capacitance ratio (`~1 : n^2`) across all bands.
- **`1/f³` corner is low at mid-band but rises back toward the class-B value at both band ends:** `C_CM` was left fixed while `f_0` tuned across the band, breaking `f_CM == 2 * f_0`. Co-switch `C_CM` from the same digital band word (or run dither `df_0 / dV_DD == 0` tracking).

## Testbench and measurements

Bench A — **Harmonic-Resolved Autonomous `pss` (`nharm = 10..12`) + `pnoise` + Multi-Mode Transient:**
| Metric | How |
|---|---:|
| `Z_DM(f)` & `Z_CM(f)` harmonic alignment | `ac` `1 A` diff & CM current drives across tank across bank codes → check peaks at `f_0`, `2*f_0` (CM), `3*f_0` (DM) |
| Mode-ambiguity & squegging immunity | `500 ns` `tran` with anti-phase initial conditions across cores + `20 mV` supply step → verify monotonic lock to `[0,0,0,0]` mode |
| `L(100 kHz)`, `L(1 MHz)`, `L(10 MHz)`, `f_1/f3`, `FoM`, `FoM_T` | `pss` (`nharm = 12`) + `pnoise` → `results_to_csv.py pnoise` + `analog_calc.py fom vco` |
| Supply-pushing null `df_0 / dV_DD` | Sweep `C_CM` code at each band while measuring `f_0(VDD + 10mV) - f_0(VDD - 10mV)` → verify zero crossing coincides with minimum `1/f³` PN. |

## Sanity ranges

- Running `pss` on a class-F VCO with `nharm = 3` or `4` → **truncates `3*f_0` and `4*f_0` harmonics, giving completely wrong ISF and several dB wrong `1/f³` phase noise.** Always set **`nharm >= 10`** for harmonic-shaped oscillators.
- Simulating a quad-core VCO with perfectly identical `0.000 mV` initial conditions → hides deadly `[0, pi, 0, pi]` mode ambiguity that mismatch can select on a real die. Always perturb each core independently at `t = 0`.
- Transformer gate-boosted class-F VCO with `2.2 V` gate swing on `0.8 V` thin-oxide core FETs → **instant TDDB gate-oxide failure** in silicon even though `pnoise` looks amazing.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Multi-core VCO starts in an unwanted (out-of-phase) eigenmode well above the target | That mode has the higher `g_neg * R_p` | Add mode-rejection resistors between nodes that should be in phase, sized so the unwanted mode's loop gain is `< 1` | No loss in the wanted mode |
| Class-C VCO dead at `-40 °C` or `SS 125 °C` | Steady `V_G,dc` applied before oscillation starts | Add Class-B (`V_G = VDD`) startup envelope servo | 1 low-power op-amp |
| Supply noise still modulates `f_0` (`K_vdd = 180 MHz/V`) | `f_CM` missed `2 * f_0` (Groszkowski pushing nonzero) | Step `C_CM` bank until `df_0 / dV_DD` crosses `0` | Negligible `C_CM` area |
| Series-resonant VCO `FoM` is several dB worse than theory | Switch `R_on` + ground/VDD metal routing `R_stray` comparable to `r_s` (`1–3 Ohm`). | Widen switches + ultra-wide Mtop/RDL power/ground return mesh | High core power & area |

## Trade-offs

**Class-C** buys a few dB of `FoM` for near-zero area overhead, trading off dynamic bias-loop stability (`squegging` guard). **Class-F with a `2*f_0` CM resonance** gives a high `FoM`, a low `1/f³` corner and a near-zero `K_vdd` without a tail source, at the cost of co-designing `Z_DM` and `Z_CM` banks. **Multi-core coupling** trades `N_core x` power and area linearly for **`-10*log10(N_core)` dB absolute phase noise** past the single-inductor geometry limit.

## Worked example

**Target (hypothetical):** `12 GHz` `1.0 V` **dual-core CMOS class-F VCO with `2*f_0` CM resonance** (`--class-mode f23`; `30 %` tuning range, `L_1 = 300 pH` per core with `Q_L = 16`, `Q_C = 40`, `I_bias = 2.5 mA` per core, core area `0.15 mm²`, baseline Class-B `1/f³` corner `= 800 kHz`).
1. Run `python <skill>/scripts/analog_calc.py vco --mode lc --topology cmos --class-mode f23 --cores 2 --l 300p --f0 12e9 --ql 16 --qc 40 --ibias 2.5m --gmid 12 --vdd 1.0 --f-corner 800e3 --offset 1e6 --f-range 0.30 --area-mm2 0.15`:
   - Per-core `C_total = 586.3 fF`, `Q_tank = 11.43`, `R_p,diff = 258.5 Ohm`; `I_bias = 2.5 mA` (`5 mW` total across `2` cores) gives `921.6 mV` swing `[current-limited]` and `3.88x` startup gain.
   - `2*f_0` CM resonance brings the `1/f³` corner down to `100 kHz` (calculator input `--f-corner 800e3` is the Class-B baseline; the `/8` is the model's assumed divider, `--cm-corner-div`: replace it with your own `pnoise` result), while `2`-core coupling + harmonic ISF shaping gives **`L(1 MHz) = -119.0 dBc/Hz`**, **`FoM = -193.6 dBc/Hz`**, **`FoM_T = -203.2 dBc/Hz`**, and **`FoM_A = -201.9 dBc/Hz`**.
