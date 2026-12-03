# Sub-1V references, Temp sensors & Fast FVF capless LDOs

Devices: **Banba Current-Mode Sub-1V Bandgap** (parasitic vertical PNPs `Q_1` (`1x`) & `Q_2` (`Nx`), PTAT resistor `R_1`, matched CTAT shunt resistors `R_2A = R_2B = R_2`, low-`VT` error amp `EA`, `3`-output PMOS mirror `M_1–M_3` + output scaling resistor `R_3`, startup circuit); **Subthreshold All-CMOS Reference** (resistorless MOS-triode `beta`-multiplier + subthreshold `V_GS` / `ΔV_GS` adder yielding `V_ref ~= V_TH0` at `nW` power); **BJT Temperature Sensor** (`ΔV_BE / V_BE` ratiometric frontend with Dynamic Element Matching `DEM` on current mirrors & PNPs); **Flipped-Voltage-Follower (`FVF`) Capless Fast LDO** (PMOS pass `M_pass`, FVF control `M_fvf`, folded/super-source-follower gate driver, active feedforward `M_ff` or dual-loop slow high-gain `EA` + fast local `FVF` loop).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `V_DD = 0.75 – 1.0 V` where classic `1.22 V` Brokaw/Kuijk bandgap cannot fit headroom, or arbitrary `V_ref = 0.4 – 0.9 V` is needed → **Banba Current-Mode Sub-1V BGR** | `V_DD >= 1.4 V` and `1.20 V` reference is desired → classic voltage-mode BGR ([references/blocks/bandgap.md](bandgap.md)) has fewer resistor branches |
| Ultra-low power (`10 – 500 nW` IoT / standby / Cryo-CMOS) or pure digital process with no characterized BJT / huge `MOhm` resistor area forbidden → **Subthreshold All-CMOS Reference** | Untrimmed `3*sigma` absolute accuracy `< +-1 %` required (`MOS V_TH0` process spread is `+-30..60 mV` vs BJT `V_BE` `+-2..5 mV` -> the subthreshold reference **requires 1-point voltage trim** if absolute accuracy matters) |
| Precision on-chip thermal management (`+-0.2 to +-0.5 C` `3*sigma` from `-40..125 C`) → **DEM-chopped BJT `ΔV_BE / (V_BE + alpha*ΔV_BE)` Temperature Sensor** | Coarse `+-3 C` overheat alarm → simple PTAT comparator trip |
| High-speed digital / SerDes / HBM clock or I/O rail needing **`< 5 ns` load-step settling without an external µF capacitor** (`C_out = 10 – 200 pF` on-chip) → **Multi-Loop FVF Capless LDO** | Audio / RF PLL needing `> 70 dB` low-frequency PSRR with an available external `1 uF` cap → external-cap EA LDO ([references/blocks/ldo.md](ldo.md)) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Banba `V_ref` & `V_DD,min` | `0.45 – 0.85 V`, `V_DD,min ~= V_EB + |V_dsat,P| ~= 0.80 V` | `EA` inputs sit at `V_EB ~= 0.65 V`: use **PMOS or native-NMOS** `EA` input pair at `0.8 V` supply. |
| Temperature coefficient (`Box TC`) | Banba: `8 – 25 ppm/C` (`3–8 ppm/C` curvature-corrected); subthreshold CMOS: `10 – 35 ppm/C` | Without `EA` chopper/large-area mirrors, `EA` offset `V_os` gets multiplied by `(1 + R_2/R_1) ~ 10x`, ruining TC. |
| BJT Temp Sensor `3*sigma` inaccuracy | `+-0.15 to +-0.5 C` (`with DEM + chopper`) | Without `DEM` on the `1:p` current mirror and PNP array, mirror mismatch `dI/I` causes `> +-1.5 C` error. |
| FVF Capless LDO settling & droop | `t_settle = 2 – 20 ns`, `dV_droop = 20 – 80 mV` (`C_out = 50–100 pF`) | Local FVF loop `UGF = 100 – 500 MHz` reacts in `< 2 ns`; slow outer `EA` loop sets DC accuracy & low-f PSRR. |

## Key equations

- **Banba Current-Mode Sub-1V Bandgap (`V_X = V_Y = V_EB1`; `I_PTAT = U_T*ln(N)/R_1`, `I_CTAT = V_EB1 / R_2` summed per branch):**
  `I_mirror = V_EB1 / R_2 + (U_T * ln(N)) / R_1`, and **`V_ref = (R_3 / R_2) * (V_EB1 + (R_2 / R_1) * U_T * ln(N))`**.
  - Zero first-order TC condition at `T_0`: `(R_2 / R_1) * ln(N) ~= |dV_EB/dT| / (k_B/q) ~= (1.6 mV/K) / (0.0862 mV/K) ~= 18.5..22` (for `N = 8`, `ln(8) = 2.079` → `R_2 / R_1 ~= 9..10.5`).
  - **Resistor sheet-TC cancellation:** `R_3 / R_2` and `R_2 / R_1` are **pure ratios of identical unit resistors** — first-order resistor sheet resistance TC cancels completely.
  - **Error-amplifier offset amplification (`#1` silicon failure):** `V_ref` error from `EA` offset `V_os` is `(R_3 / R_2) * (1 + R_2 / R_1) * V_os`. Size `EA` input pair for `< 0.3 mV` `3*sigma` offset (or chop `EA`).
- **Subthreshold All-CMOS Reference (`all signal FETs in subthreshold, M_R in deep triode`):**
  Combines `V_GS(T) = V_TH0 - kappa_VT * T + n * U_T * ln(...)` (CTAT) with subthreshold `ΔV_GS = n * U_T * ln(K_size)` (PTAT) across source-coupled loops → **`V_ref(T) -> V_TH0` (`extrapolated 0-K threshold voltage`)** when aspect-ratio product cancels `kappa_VT`. **Critical process warning:** leakage current `I_ds0` grows exponentially above `85–125 C` — verify `I_bias >> 20 * I_leak(125 C)`.
- **Flipped-Voltage-Follower (`FVF`) Dual-Loop Capless LDO:**
  - **Fast inner loop (`Loop 1`: `M_fvf` common-gate sensing `V_out` at its source → super-source-follower buffer → `M_pass` gate):** output impedance `R_out,FVF ~= 1 / (g_m,fvf * A_buf * g_m,pass * r_o,fvf)` (`sub-Ohm` up to hundreds of MHz). Dominant pole must sit either at `V_out` (`with high-f super-follower gate buffer`) **or** at `M_pass` gate **with Active Feedforward (`M_ff`)** placing an `I_load`-tracking LHP zero `z_1` that cancels the moving output pole `p_out = g_m,pass / C_out` down to zero load.
  - **Slow outer loop (`Loop 2`: high-gain folded-cascode `EA` comparing `V_out` to `V_ref`, setting `V_set` of `M_fvf`):** boosts DC loop gain and low-frequency `PSRR` by `(1 + A_EA)` while generating an LHP zero near `UGF_EA` so global phase margin stays `>= 50–60 deg` across `I_load,min .. I_load,max`.

## Sizing procedure

1. **For Banba Sub-1V BGR (`e.g. V_DD = 0.85 V, V_ref = 0.60 V`):**
   - Pick `N = 8` (`3x3` common-centroid PNP array, `1` center + `8` surround) and branch current `I_branch = 2–10 uA` (so `I_E` sits in flat high-`beta` BJT region).
   - Solve `R_1 = U_T * ln(8) / I_PTAT`, `R_2 = V_EB1 / I_CTAT` with `(R_2 / R_1) * ln(8) ~= 19.5` (fine-tune at `TT` for flat parabola vertex at `(T_min + T_max)/2` using `analog_calc.py tc`), and `R_3 = R_2 * (V_ref / 1.21 V)`.
   - Size `EA` with **low-`VT` PMOS** (or folded PMOS) input pair (`V_in = V_EB ~= 0.65 V`), large `W*L` (`analog_calc.py pelgrom` for `sigma_Vos < 0.15 mV`), and `PM >= 65 deg` driving the shared PMOS mirror gates `M_1–M_3` (`L = 4–8 * Lmin`, `gm/ID = 6–8`).
   - Add a **capacitive-kick + zero-current-detector startup circuit** (`V_X < 0.3 V` pulls PMOS mirror gate down; shuts `100 %` off when `V_X >= 0.55 V`).
2. **For Multi-Loop FVF Capless LDO (`C_out = 50–200 pF` on-chip, `< 10 ns` settling):**
   - Size `M_pass` at `I_load,max` and `V_dropout = V_in,min - V_out` (`analog_calc.py ldo` gives baseline `W_pass` and `C_gg,pass`).
   - Insert a **low-output-impedance Super-Source-Follower (`SSF`) / NMOS-assisted buffer** between `M_fvf` drain and `M_pass` gate so the gate pole `f_p,gate = g_m,buf * A_ssf / (2*pi * C_gg,pass)` sits **`>= 3x` above the FVF loop `UGF_1` (`200–500 MHz`)**.
   - Keep a **minimum internal bleed current** `I_bleed = 50–200 uA` (or active feedforward `M_ff` with `g_m,ff = g_m2 * (1 + C_out / C_m)`) so `p_out` at `I_load = 0` never collapses loop phase margin.
   - Size outer `EA` with `UGF_2 <= UGF_1 / 10` (`e.g. 20 MHz` vs `300 MHz`) compensated at `V_set` so Loop 1 looks like a clean unity-gain block to Loop 2.

## Device-by-device tuning

| Device / Element | Bias / Type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `R_2 / R_1` (Banba BGR) | unit resistor ratio | 1st-order TC slope (`PTAT vs CTAT tilt`) | tilts `V_ref(T)` upward with `T` (more PTAT weight) | shifts nominal `V_ref` slightly; re-scale `R_3` after centering parabola vertex. | `V_ref(T_min) == V_ref(T_max)` (`bow` centered) |
| `EA` input pair `W*L` (Banba) | current-defined | `sigma(V_os)` → **dominates chip-to-chip `V_ref` spread & TC spread.** | `sigma(V_ref)` ↓ (`1/sqrt(WL)`) | `C_in,EA` ↑; compensate `EA` at mirror gate | `3*sigma(V_ref) <= +-1.5 %` untrimmed (or add `R_3` tap trim) |
| `M_1–M_3` mirror `L` (Banba / subthreshold CMOS) | PMOS mirror | line sensitivity (`ppm/V`) & low-f `PSRR` | `r_o` ↑ → **line regulation & PSRR ↑↑** | `|V_dsat|` constant if `W/L` held; area ↑ | line reg `< 50 ppm/V` across `V_DD` |
| `SSF` gate buffer `I_buf` (FVF LDO) | FVF inner loop | `f_p,gate` at `M_pass` gate & gate slew rate on load step. | **`PM_Loop1` ↑, `dV_droop` ↓↓, `t_settle` ↓↓** | quiescent `I_Q` ↑ (add **dynamic transient-boost cap** so static `I_buf` stays small while `dV_out/dt` injects `mA` slew current) | `PM_Loop1 >= 55 deg` at both `I_min` & `I_max` |
| `C_1` (`EA` output cap at `V_set`, FVF LDO) | outer slow loop | `UGF_Loop2` separation from `UGF_Loop1` | `PM_global` ↑ (`decouples Loop 2 from Loop 1`) | slower `uV`-level fine DC recovery after fast FVF catch | `UGF_2 ~= UGF_1 / 10`, global `PM >= 50 deg` |

**Tuning order**
1. BGR / Reference: prove **startup** first (`tran` ramp `0 -> VDD_min` in `100 ns` AND `10 ms` across `-40, 27, 125 C` with `.ic` nudging toward zero state), then `stb` on the `EA` + mirror loop (`Banba has BOTH positive PTAT and negative CTAT feedback paths inside the EA loop — verify net loop gain is negative and PM >= 60 deg!`).
2. Center the temperature parabola at `TT` (`analog_calc.py tc`), then run `200+` `mc` runs across `-40..125 C` (`classic spectre`) to measure untrimmed `3*sigma` spread and design `4-bit` resistor-tap trim if required.
3. FVF LDO: verify **both Loop 1 (`probe at M_pass gate`) and Loop 2 (`probe at V_set`)** with `stb` at **`I_load = 0, I_mid, I_max`** and across `C_out +- 30 %`, then run `100 ps`-edge `I_min <-> I_max` load steps (`analog_calc.py step`).

**Recipes**
- **Banba BGR latches at `V_ref = 0 V` or oscillates:** the `EA` closes two loops of opposite sign, one through the `Q_1` (`1x`) node and one through the `R_1 + Q_2` (`Nx`) node; the net loop is negative only when the inputs match the mirror polarity. With the `EA` output driving the PMOS mirror gates directly, a falling gate raises `I_mirror`, and `V(R_1+Q_2)` then rises faster than `V(Q_1)` because `R_1 > r_e1`: put `EA(+)` on `R_1+Q_2` and `EA(-)` on `Q_1`, so the `EA` output moves the PMOS gate up and reduces the current. Swap the inputs if an inverting stage sits between the `EA` and the mirror. Check the loop sign with `stb` at DC; the phase must start at 0 deg.
- **Subthreshold CMOS reference shoots up exponentially above `90 C`:** drain-to-body junction and off-state leakage exceed subthreshold `nA` branch current. Raise unit current from `5 nA` to `30–50 nA` (`L` longer, high-Vt flavour) for `125 C` industrial grade.
- **Capless FVF LDO has `80 mV` undershoot on `0 -> 20 mA` `200 ps` edge:** `M_fvf`'s fixed bias current limits how fast `M_pass` gate can pull down. Capacitively couple `V_out` (`C_c ~ 0.5–1 pF`) into the FVF current mirror so `-dV_out/dt` dynamically multiplies pull-down current `10x` only during the transient edge.

## Testbench and measurements

Bench A — **Reference (`dc` temp/line + `stb` + slow/fast ramp `tran` + `noise` + `mc`) / FVF LDO (dual-probe `stb` + fast-edge `ipulse` + `xf` PSRR):**
| Metric | How |
|---|---|
| Box TC (`ppm/C`) & line reg (`ppm/V`) | DC temp sweep `-40..125 C` → `analog_calc.py tc --csv vref_t.csv`; DC `V_DD` sweep `V_min..V_max` |
| Startup from `0 V` & power-glitch recovery | `tran` `pwl` supply `0 -> V_min -> 0.2 V -> V_min` (`verify zero lockup!`) |
| Multi-loop FVF stability & eigenvalues | `stb` breaking at `M_pass` gate (global loop) AND at `V_set` (outer loop) across `I_load = 0..I_max` → `analog_calc.py pm` |
| PSRR spectrum (`100 Hz – 1 GHz`) | AC `1 V` on `V_in` → `20*log10(abs(V(out)))` (verify PSRR dip near `UGF_1` is damped) |

## Sanity ranges

- Banba `TC` is `300 ppm/C` monotonic instead of a `15 ppm/C` parabola → `R_2 / R_1` ratio error or wrong `1:N` emitter multiplier on `Q_2`.
- `mc` spread of `V_ref` is `0.00 mV` → mismatch model section not enabled; bimodal cluster near `0 V` → startup circuit failed on slow corner (`spec_check.py yield`).
- FVF LDO stable at `20 mA` and oscillates at `50 MHz` when `I_load = 0 mA` → `p_out` moved below `UGF_1` at zero load (`insufficient bleed / missing M_ff LHP zero`).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Banba locks at `V_ref = V_DD` or `0 V` | `EA` `+`/`-` input polarity (`Banba dual-path sign!`) | Check DC `stb` phase (`must start at 0 deg, not +-180 deg`); verify startup pull-down turns off | — |
| `3*sigma` `V_ref` spread is `+-45 mV` in Banba | `dcmatch` contributor list (`90 %` is `EA` input pair & `M_1/M_2` mirror) | Quadruple `EA` input `W*L` (`analog_calc.py pelgrom`) or add `EA` chopping | Area ↑ |
| FVF LDO rings at `300 MHz` after load step | `SSF` gate pole `f_p,gate` too close to `UGF_1` | Raise `SSF` bias / shrink `L_pass` (`higher f_T,pass -> smaller C_gg`) | `I_Q` ↑ or slightly lower `r_o,pass` |
| PSRR degrades to `-6 dB` at `10 MHz` | `C_gd,pass` feedforward from `V_in` to `M_pass` gate (the PMOS source sits on `V_in`, so `V_sg = V_in - V_g`) | Reference the gate driver / Miller cap to **`V_in` (source of PMOS pass)** so `V_g` tracks `V_in` ripple (`V_sg = 0` at high frequency). | Crucial connection rule. |

## Trade-offs

Banba enables `< 0.85 V` supply operation **at the cost of higher sensitivity to `EA` offset (`(1 + R_2/R_1)x`) and two parallel resistor branches**. The subthreshold all-CMOS reference runs at sub-µW power without resistors **at the cost of an untrimmed spread of a few % set by the `V_TH0` process spread and a high-temperature leakage ceiling**. Multi-loop FVF LDOs give a ns-scale capless transient response **at higher `I_Q` (`50 uA – 2 mA`) and strict dual-loop pole-zero separation**.

## Worked example

**Target:** Sub-1V Banba BGR at `V_DD = 0.85 V` (`V_min = 0.80 V`), `V_ref = 0.600 V`, `-40..125 C`, `N = 8` (`Q_1:Q_2 = 1:8`), `V_EB(27 C) = 0.650 V`, `dV_EB/dT = -1.60 mV/C`.
1. **Zero-TC ratio:** need `(R_2 / R_1) * (k_B/q) * ln(8) = 1.60 mV/C` → `(R_2 / R_1) * 0.08617 * 2.0794 = 1.60` → **`R_2 / R_1 = 8.93`**.
2. **Branch currents (`I_branch = 5 uA` per mirror leg, `15 uA` core total):** at `27 C` (`U_T = 25.85 mV`), `V_eq = V_EB + (R_2/R_1)*U_T*ln(8) = 0.650 + 0.480 = 1.130 V`; including the curvature term `(eta - delta)*U_T`, the zero-slope point near mid-range uses `R_2 / R_1 ~= 9.8` giving `V_eq ~= 1.18 V`. Pick `R_2 = 236 kOhm` (`I_CTAT = 2.75 uA`), `R_1 = 24.1 kOhm` (`I_PTAT = 2.23 uA`, sum `= 4.98 uA`), and **`R_3 = R_2 * (0.600 / 1.18) = 120 kOhm`** (`built from 20 : 2 : 10 unit poly segments`).
3. **EA offset budget (`< +-6 mV` = `+-1 %` at `3*sigma`):** offset gain is `(R_3/R_2)*(1 + R_2/R_1) = 0.508 * 10.8 = 5.49x` → need `3*sigma(V_os,EA) <= 1.09 mV` (`sigma <= 0.36 mV`). Run `python <skill>/scripts/analog_calc.py pelgrom --avt 2 --sigma-mv 0.36 --l 1` (invented AVT = 2 mV*um): requires `W * L = 30.86 um^2` (`W = 31 um` at `L = 1 um`).
