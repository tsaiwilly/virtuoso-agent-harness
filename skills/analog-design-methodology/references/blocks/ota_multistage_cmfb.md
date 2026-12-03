# Multistage (NMC / RNMC), gain-boosted, rail-to-rail OTAs and CMFB

Devices: `M1/M2` input stage (`gain_stage_1`: differential pair, or complementary NMOS+PMOS rail-to-rail input), `M3/M4` active/cascode load, `M0` tail source, `M5/M6` `gain_stage_2`, optional `M7/M8` `gain_stage_3` (in 3-stage Nested Miller `NMC` or Reversed Nested Miller `RNMC`) or `Mbuf` unity-gain `output_stage` follower, compensation `Cc1`, `Cc2`, `Rz1`, `Rz2`, and common-mode feedback (`CMFB`: resistive + error amp, DDA pair, or switched-capacitor `Csense`/`Cref`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `VDD <= 1.0 V` needs **both** high DC gain (`> 75 dB`, where cascodes run out of swing) **and** rail-to-rail output swing into heavy capacitive/resistive loads → **3-stage NMC or RNMC** | `50–70 dB` gain at moderate swing is enough → [references/blocks/ota_two_stage_miller.md](ota_two_stage_miller.md) (one extra pole instead of a complex pole pair) |
| High gain (`> 80 dB`) + fast single-pole settling into purely capacitive load (SC integrator / MDAC) with moderate output swing → **Gain-boosted folded cascode** | Wide output swing (`> VDD - 0.3 V` per side) is required → 2-stage or 3-stage Miller |
| Input common mode spans nearly `VSS` to `VDD` (non-inverting buffer, instrumentation, rail-to-rail comparator front-end) → **Complementary NMOS+PMOS input pair** with `gm`-control | Fixed input CM (inverting integrator, SC stage, bandgap EA, LDO EA) → single NMOS or PMOS pair avoids crossover offset shift |
| Fully-differential signal chain (ADC driver, active-RC/Gm-C filter, SerDes VGA) → **Fully-differential OTA + explicit CMFB** | Single-ended load with ground reference → single-ended OTA |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Open-loop DC gain `A0` | `75–110 dB` (3-stage / gain-boosted) | Verify at each device's actual quiescent `|VDS|` (`gm_gds@low_VDS`) |
| Unity-gain bandwidth `GBW` | `1–500 MHz` | RNMC usually gives a clearly higher `FoM_S` than NMC for large `CL` (`Cc2` does not load `VOUT`; compare both with `analog_calc.py nodal`) |
| Differential phase margin `PM_dm` | `>= 60 deg` (all 0-dB crossings) | Also require closed-loop peaking `<= 1.0 dB` (pole-pair damping `zeta >= 0.70`) |
| Common-mode loop `PM_cm` & `GBW_cm` | `PM_cm >= 60 deg`, `GBW_cm ~ 0.3..1.0 x GBW_dm` | Too slow → slow CM recovery & even-order HD2; too fast → CM loop oscillates. |
| Output common-mode accuracy | `|V_ocm - V_cm,ref| <= 20..50 mV` across PVT | Includes CMFB amplifier offset and resistor/cap loading |
| Rail-to-rail `gm` variation | `<= +-10 %` across `V_icm` (`0..VDD`) | Uncompensated complementary pair varies `2x` in `gm` (`GBW` and `PM` shift `2x`) and jumps between `Vos,N` and `Vos,P` |

## Key equations

- **Outer Miller unity-gain frequency (first-order seed only):** `GBW_seed = gm1 / (2*pi*Cc1)`. The output pole pair and any follower gain `< 1` pull actual UGF down by `10–25 %`: always verify with `analog_calc.py nodal`.
- **NMC non-dominant pole pair (`Cc1`: stage1→out, `Cc2`: stage2→out):** Butterworth damping (`zeta = 0.707`, PM ≈ `60 deg` when `gm3 >> gm1, gm2`) requires `Cc1 = 4 * (gm1 / gm3) * CL` and `Cc2 = 2 * (gm2 / gm3) * CL`. Notice both caps load `VOUT` → poor `FoM` at very large `CL` unless `gm3` is huge.
- **RNMC stability & damping (`Cc1`: stage1→out, `Cc2`: stage1→stage2; `Cc2` never touches `CL`):**
  - Mandatory LHP pole-pair condition: `gm3 < gm2 * (1 + CL / Cc1)`. Pushing `gm3` arbitrarily high while `gm2` is tiny drives the inner pole pair into the **right half plane**.
  - Damping ratio of a complex pole pair `p = -sigma +- j*w_d`: `zeta = sigma / |p| = -Re(p)/|p|`. Require `zeta >= 0.70` (no closed-loop resonance peak).
- **Gain-boosting auxiliary amplifier window (`A_aux` boosting cascode `M_cas`):** `R_out ~= A_aux * gm_cas * ro_cas * ro_main`; to avoid a slow doublet (settling tail) **and** avoid instability, place `GBW_aux` strictly inside:
  `beta_closed * GBW_main < GBW_aux < f_p2,cascode / 2` (where `f_p2,cascode ~= gm_cas / (2*pi*C_cas_source)`).
- **CMFB loop gain & bandwidth (resistive sense `R_cm` per side, CMFB transconductance `gm_cmfb` injecting into load node `R_o,cm || C_o,cm`):**
  `T_cm(0) = gm_cmfb * R_o,cm`, `GBW_cm = gm_cmfb / (2*pi*C_comp_cm)`. Sense resistors must satisfy `R_cm >> R_out_stage` (`>= 10x` if unbuffered, else `R_cm` kills differential DC gain: `A_d_loaded = gm_last * (R_out || R_cm)`).

## Sizing procedure

1. **Choose architecture & check stack headroom first:** run `analog_calc.py dcpath` at `--vdd-min`:
   - 3-stage RNMC: Stage 1 inverting (`-gm1`), Stage 2 inverting (`-gm2`), Stage 3 non-inverting (`+gm3`), `Cc1` from Stage-1 out to Stage-3 out, `Cc2` from Stage-1 out to Stage-2 out. Each stage needs only 2 stacked transistors (`>= VDD - 2*Vdsat` swing).
   - Check Stage-1-to-Stage-2 DC interface equality: if CMFB senses final `VOUTP/VOUTN`, the overall loop servos Stage 1 and Stage 2 together; if Stage 1 has its own local CMFB pinning `V_cm1`, Stage 2's `|VGS|` **must match** `V_cm1`.
2. **Pick `gm/ID` and `L` by role** ([references/foundations/gmid_cheatsheet.md](../foundations/gmid_cheatsheet.md)):
   - `M1/M2` (`input_pair`): `gm/ID = 16–20`, `L = 2–4 * Lmin` (low noise/offset).
   - `M5/M6` (`gain_stage_2`): `gm/ID = 12–16`, `L = 1.5–2 * Lmin`.
   - `M7/M8` (`load_driving_stage` in 3-stage): `gm/ID = 10–14`, `L = 1–1.5 * Lmin` (high `fT` to drive `CL`).
   - Active loads / tails / CMFB current sources: `gm/ID = 8–12`, `L = 2–4 * Lmin`.
3. **Seed compensation and solve the exact nodal matrix (`(G + s*C)*v = b`):**
   - Start RNMC with `Cc1 ~= 0.15..0.3 * CL` (or `gm1 / (2*pi*1.2*GBW_target)`), `Cc2 ~= 0.3..0.5 * Cc1`, `gm2 >= 3 * gm1`, `gm3 ~= 2..3 * gm2` (keeping `gm3 < gm2*(1 + CL/Cc1)`).
   - Verify exact UGF, worst-crossing PM, GM and closed-loop peaking (`zeta`) with `analog_calc.py nodal`:
     `python <skill>/scripts/analog_calc.py nodal --mode rnmc --gm1 250u --g1 2.5u --c1 20f --gm2 900u --g2 9u --c2 30f --gm3 2.2m --g3 25u --c3 40f --cc 0.6p --rz 450 --cc2 0.25p --cl 4p`
### Common-mode feedback (CMFB) loop stability & sizing

4. **Size the CMFB loop:**
   - High-speed continuous-time: resistive divider `2 * R_cm` (`R_cm >= 20 kOhm` on output stage, bypassed by `C_cm = 0.2..0.5 pF` so the sense pole `1/(2*pi*R_cm*C_sense_in)` does not add phase lag) driving a differential error pair that steers `30–50 %` of the tail/load bias current (keep `70–50 %` fixed so startup cannot lock out).
   - Precision / rail-to-rail switched-capacitor: `C_sense` (`50–200 fF`) refreshed by `C_sw ~= 0.25..0.5 * C_sense` on non-overlapping clocks `phi1/phi2` (zero static resistive loading, rail-to-rail sense range).

## Device-by-device tuning

| Device / Element | Bias type | Mainly sets | W ↑ (or value ↑) | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `M1/M2` (`input_pair`) | current-defined | `GBW`, thermal/1/f noise, offset | `gm1 ↑` → `GBW ↑`, `PM ↓`, `zeta ↓` | `C_in ↑`; if self-loaded, raise `I_tail` instead | `gm/ID > 22` or `PM < 62 deg` |
| `Cc1` (outer Miller cap) | passive | `GBW`, `PM`, slew rate `I_1 / Cc1` | `GBW ↓`, `PM ↑`, `zeta ↑` | slew rate ↓, area ↑ | `Cc1 > 0.5 * CL` (switch to RNMC / buffer) |
| `M5/M6` (`gain_stage_2` in RNMC) | voltage/bias-defined | inner pole-pair damping `zeta`, LHP stability bound | `gm2 ↑` (scale load current with `W`) → **`zeta ↑`**, `PM ↑` | power ↑, `C1 ↑` | `zeta >= 0.72` and `cl_peak <= 0.8 dB` |
| `Cc2` (inner Miller cap) | passive | inner loop bandwidth & pole-pair splitting | damps complex pole pair (`zeta ↑`) up to `Cc2 ~ 0.6*Cc1` | too large slows stage 2 and lowers UGF | `Cc2 >= 0.7 * Cc1` |
| `M7/M8` (`gain_stage_3` in RNMC/NMC) | voltage-defined | output pole `gm3/CL`, output swing, slew into `CL` | NMC: `PM ↑`; **RNMC: too high `gm3` lowers `zeta` toward RHP.** | power ↑↑; add `Rz1 ~= 1/gm3` to cancel RHP zero | RNMC: `gm3 > 0.6 * gm2 * (1+CL/Cc1)` |
| `Rz1, Rz2` (nulling resistors) | passive | RHP → LHP zero placement | cancels feedforward RHP zero, boosts `PM` by `10–25 deg` | too large creates low-freq LHP zero + settling doublet. | `Rz` > `1.5 / gm_out` |
| `M_cmfb` & `R_cm / C_cm` | current-defined | `GBW_cm`, `PM_cm`, `V_ocm` accuracy | `gm_cmfb ↑` → `GBW_cm ↑`, faster CM recovery | `PM_cm ↓` if compensated at wrong node; `C_cm` bypass restores `PM_cm` | `PM_cm < 60 deg` |

**Tuning order**
1. Prove both differential and common-mode DC operating points (`op_table.py`, `|V_ocm - V_cm,ref| < 30 mV`, all devices `|VDS| - Vdsat >= 50 mV`).
2. Stabilize the **CMFB loop** (`stb` on the CM probe: `PM_cm >= 60 deg` across corners).
3. Set `GBW_dm` with `gm1` and `Cc1`.
4. Damp the non-dominant pole pair (`zeta >= 0.70`, closed-loop peaking `<= 1.0 dB` in `analog_calc.py nodal` and AC/STB) using `gm2`, `Cc2`, and `Rz1`.
5. Verify large-signal step response (no hidden doublet tail from gain-boost or `Rz`, no CM slewing latchup) and trim excess `Stage-3` current with `spec_check.py sens`.

**Recipes**
- **RNMC rings in step response despite `PM = 62 deg` at 0 dB:** a lightly damped complex pole pair sits above UGF (or nearly re-crosses 0 dB). **Raise `gm2` (`I_2` and `W_2` together)** and add `Rz2 ~= 1/gm2` or increase `Cc2` by `1.5x` — do **not** raise `gm3`.
- **Gain-boosted OTA settles rapidly to 99 % then creeps for 50 ns (doublet):** `GBW_aux` is below `beta * GBW_main`. Raise `gm_aux` (or shrink `C_load_aux`) until `GBW_aux >= 2 * beta * GBW_main` while keeping `GBW_aux < 0.5 * f_p2,cascode`.
- **Complementary rail-to-rail input jumps `4 mV` at mid-rail:** add `1:3` current-switch `gm`-equalizer or regulate the input supply with a charge pump / native low-`VT` single pair so only one matched pair operates across `V_icm`.

## Testbench and measurements

Bench A — **Fully-differential closed-loop / `diffstbprobe` bench** (`CL` per side, `V_cm,ref` applied):
| Metric | How (Maestro expression or calculator) |
|---|---|
| Differential loop `A0`, `GBW_dm`, `PM_dm`, `GM_dm` | `diffstbprobe` in differential mode → export loop gain CSV → `analog_calc.py pm loop_dm.csv` (inspect ALL 0-dB crossings) |
| Common-mode loop `A0_cm`, `GBW_cm`, `PM_cm` | `stb` on the CMFB loop probe (or `diffstbprobe` in CM mode) → `analog_calc.py pm loop_cm.csv` |
| Closed-loop peaking & settling | Inverting `G = -1` (`R_in = R_f`) AC + `vpulse` differential step → `analog_calc.py step step_diff.csv --gbw <GBW>` |
| `V_ocm` error & ICMR/swing | DC sweep of `V_icm` and differential input → check `0.5*(V(outp)+V(outn))` and `A_d(V_out_diff)` (`>= 0.7 * A_d(0)`) |
| Noise & mismatch | Classic `spectre` `noise`, `dcmatch`, and `N >= 200` `mc` → `spec_check.py yield` |

## Sanity ranges

- `A0 < 55 dB` on a 3-stage or gain-boosted OTA → `R_cm` is loading the unbuffered output directly, or a cascode / Stage-2 device is in triode (`op_table.py`).
- `PM_dm` looks `> 65 deg` at the first crossing, yet transient step rings `> 25 %` overshoot → second 0-dB crossing or under-damped RNMC pole pair (`zeta < 0.45`) above UGF. Plot `|L(jf)|` up to `20 * GBW`.
- `V(outp)` and `V(outn)` both sit at `VDD` or `0 V` while `V(outp) - V(outn) = 0` → CMFB loop sign is inverted.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Both outputs stuck at `VDD` or `VSS` | CMFB polarity & sense range (`check_cmfb_sense_swing`) | Swap CMFB injection polarity or widen CMFB input pair ICMR | — |
| Step response rings at `3–5 x GBW` | `|L(jf)|` hump near `-180 deg` (`zeta < 0.5` in RNMC/NMC) | RNMC: raise `gm2` or `Cc2`; NMC: raise `gm3` or `Rz1` | Stage-2/3 current ↑ |
| Slow exponential settling tail (`0.1 %` takes `10x` too long) | Pole-zero doublet in `A_aux` or misplaced `Rz`/`C_cm` | Move `GBW_aux` above `2 * beta * GBW_main`; set `Rz ~= 1/gm_out` | Aux current ↑ |
| Even-harmonic distortion `HD2` high in FD chain | `GBW_cm` too low or `R_cm` mismatch | Add bypass cap `C_cm` across `R_cm` and raise `gm_cmfb` | CMFB current ↑ |
| Stage-2 rails in open-loop FD AC bench | Stage-1 CMFB pins `V_cm1 != V_GS2` | Sense CMFB from final outputs `VOUTP/VOUTN`, or match `J_D2 = J_D,mir` | — |

## Trade-offs

3-stage RNMC decouples gain (`3 x gm/gds`) from swing (`2*Vdsat` per stage) and shields `VOUT` from `Cc2`, beating NMC on power at heavy `CL`, **at the price of a conditional complex pole pair** (`gm3` has an upper stability ceiling set by `gm2 * (1 + CL/Cc1)`). Gain-boosting gives `> 90 dB` with fast single-stage settling, **at the price of `4*Vdsat` stack headroom** and doublet sensitivity. Every fully-differential amplifier is **two feedback loops** (DM and CM): signing off DM while leaving CM slow or under-damped fails silicon.

## Worked example

**Target (hypothetical):** `1.0 V` 3-stage RNMC OTA driving `CL = 4 pF`, `GBW >= 50 MHz` (`60 MHz` with `20 %` margin), `A0 >= 80 dB`, `PM >= 60 deg`, closed-loop peaking `<= 1.0 dB`.
1. **Stage transconductances:** choose `Cc1 = 0.6 pF` → `gm1_seed = 2*pi * 60 MHz * 0.6 pF = 226 uS` → pick `gm1 = 250 uS` (`g1 = 2.5 uS`, `A1 = 40 dB`). Pick `gm2 = 900 uS` (`g2 = 9 uS`, `A2 = 40 dB`), `gm3 = 2.2 mS` (`g3 = 25 uS`, `A3 = 39 dB`; check RNMC bound `gm2*(1 + 4/0.6) = 6.9 mS > 2.2 mS` ✓), `Cc2 = 0.25 pF`, `Rz1 = 450 Ohm` (`~ 1/gm3`).
2. **Nodal verification:**
   `python <skill>/scripts/analog_calc.py nodal --mode rnmc --gm1 250u --g1 2.5u --c1 20f --gm2 900u --g2 9u --c2 30f --gm3 2.2m --g3 25u --c3 40f --cc 0.6p --rz 450 --cc2 0.25p --cl 4p`
   → `A0 = 118.9 dB`, `UGF = 62.6 MHz`, `PM = 71.1 deg`, `GM = 16.5 dB`, closed-loop peaking `0.00 dB` (`zeta >= 0.707`). All gates pass before touching SPICE.
