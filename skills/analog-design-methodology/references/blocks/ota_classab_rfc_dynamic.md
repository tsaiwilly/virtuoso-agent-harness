# Efficiency-boosted & dynamic OTAs: Recycling FC, Monticelli Class-AB, FIA and Ringamp

Devices: **Recycling Folded Cascode (`RFC`)** (`M0` tail, split input pair `M1a/M1b` & `M2a/M2b`, `1:K` cross-over recycling mirrors `M3b:M3a` & `M4b:M4a`, cascodes `M5/M6`, matching diode cascodes `M11/M12`, cascode loads `M7–M10`); **Monticelli Rail-to-Rail Class-AB Stage** (`MP_out/MN_out` common-source push-pull drivers, floating translinear bias mesh `MP_ab/MN_ab` biased by stacked diode references); **Floating Inverter Amplifier (`FIA`)** (`MN1/MP1` & `MN2/MP2` complementary inverter pairs powered solely by floating reservoir capacitor `C_res` + precharge/reset switches); **Ring Amplifier (`Ringamp`)** (`3` cascaded inverter stages, auto-zero input cap `C_az`, split dead-zone offset caps `C_dz,p / C_dz,n` driving high-swing `MCP / MCN`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| You need **more `GBW`, DC gain and slew rate, and lower input thermal/1/f noise** than a folded cascode at the **same power and supply** (roughly double `GBW` at `K = 3`; verify with `analog_calc.py rfc`) → **Recycling Folded Cascode (`RFC`)** | Ultra-high `GBW` approaching `f_T / 5` where the `1:K` recycling mirror pole `f_T,mir / (1 + K)` degrades phase margin → plain Folded Cascode ([references/blocks/ota_folded_cascode.md](ota_folded_cascode.md)) |
| Driving heavy resistive or large capacitive loads (`10 pF – 15 nF`) where peak transient current must be `10–50x` quiescent current with rail-to-rail swing → **Folded-Cascode + Monticelli Class-AB Output** (or a **3-stage NCM**) | Purely capacitive small load (`<= 2 pF`) at constant clock rate → single-stage RFC or dynamic FIA / Ringamp |
| Switched-capacitor ADC residue / SAR comparator pre-amp needing **several times better energy-noise efficiency than a bare latch**, zero static power, **input-CM insensitivity**, and **no CMFB circuit** → **Floating Inverter Amplifier (`FIA`)** | Continuous-time unclocked amplification → continuous-time RFC or Miller OTA |
| High-speed switched-capacitor pipelined / SAR-assisted MDAC (`>= 50–500 MS/s`, `10–14 bits`) in deeply scaled CMOS needing rail-to-rail swing, high gain and fast slewing from digital inverters → **Ring Amplifier (`Ringamp`)** | Continuous-time loops without reset/auto-zero phases → CT multistage OTA ([references/blocks/ota_multistage_cmfb.md](ota_multistage_cmfb.md)) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| RFC recycling ratio `K` | `K = 2.5 – 3.5` (standard `K = 3`) | `K = 3` doubles `G_m` (`(1+K)/2 = 2x`) and triples symmetrical `SR` at identical total current (`4 * I_b`). |
| Monticelli `I_peak / I_Q` & `I_min / I_Q` | `I_peak = 10–40 x I_Q`, `I_min >= 0.15 x I_Q` | Keeping `I_min > 0` prevents crossover dead-zone distortion and keeps the non-conducting output FET's gate from slewing from zero. |
| FIA effective `(G_m / I_D)_avg` & gain | `35 – 50 V^-1` (`2x` CMOS reuse + dynamic degeneration), `25–35 dB` (`50–60 dB` cascoded FIA) | Output common mode stays intrinsically constant by charge conservation on `C_res` (`I_res+ == I_res-` → zero CM current into `C_load`) |
| Ringamp embedded dead-zone `V_DZ` | `100 – 250 mV` (`input accuracy +-V_DZ / (2*|A_1|)`) | `V_DZ = 0` oscillates forever like a 3-inverter ring oscillator; sufficient `V_DZ` locks into subthreshold high-`r_o` weak zone in 1–2 cycles. |

## Key equations

- **Recycling Folded Cascode (`M1, M2` split equally into `M1a/b, M2a/b` carrying `I_b/2` each; `M3b:M3a = M4b:M4a = 1:K`; cascode branches carry `(K - 1)*I_b/2`):**
  - Effective transconductance: `G_m,RFC = g_m1a * (1 + K)` (`= 2 * g_m1,FC` when `K = 3` at equal total current `I_tot = 2*I_b*(1 + (K-1)/2) = (K+1)*I_b`).
  - Symmetrical slew rate (with CMFB): `SR_RFC = 2 * K * I_b / C_L` (`3x` conventional FC at `K = 3`).
  - Mirror pole-zero pair & phase-margin ceiling on `K`: `f_p,mir ~= f_T,mir / (1 + K)`, `f_z,mir ~= f_T,mir`. Requiring `f_p,mir >= 3 * GBW` sets **`K_max = sqrt(f_T,mir / (3 * GBW)) - 1`** (use NMOS recycling mirrors for higher `f_T,mir` -> PMOS input pair).
  - Input-referred thermal noise (`K = 3`): `v_n,RFC^2 = (8*kT*gamma / G_m,RFC) * (5/4 + (3/4)*(g_m3/g_m1) + (1/4)*(g_m9/g_m1))` — lower than conventional FC because `g_m3` and `g_m9` terms are divided down.
- **Monticelli Class-AB floating translinear loop (`V_GS,outP + V_GS,outN = V_GS,abP + V_GS,abN`):**
  Quiescent output current `I_Q = I_ref * (W/L)_out / (W/L)_ref` is PVT-insensitive (set purely by current mirror & area ratios). During large slewing in one direction, one floating-mesh transistor shuts off and the complementary mesh transistor acts as a **common-gate cascode** clamping the minimum gate drive of the opposite output transistor to `I_min > 0`.
- **Floating Inverter Amplifier (`C_res` precharged to `VDD/VSS` during `phi_rst`, discharges by `ΔV_s` during `phi_amp`):**
  - Open-loop integration gain: `A_v(T_int) ~= (C_res / C_x) * ΔV_s * (G_m / I_D)_avg`.
  - Input-referred rms noise: `sigma_in,FIA = sqrt(2 * n * kT / (C_res * ΔV_s * (G_m / I_D)_avg))`.
  - Energy-noise FoM: `FoM_FIA = E_comp * sigma_in^2 = 4 * n * kT * V_DD / (G_m / I_D)_avg` (several times better than a bare StrongARM because `C_x` is not fully discharged to ground and `(G_m/I_D)_avg` rises above `40 V^-1` as `C_res` degenerates both sources).
- **Ring Amplifier dead-zone lock condition :**
  Static input error `|v_err,in| <= V_DZ / (2 * |A_1|)`. Progressive overdrive decay requires `2 * beta * (t_d * I_ramp / C_L) - V_DZ / |A_1| <= V_DD / (|A_1| * |A_2|)` — if initial ramp overshoot exceeds the dead-zone capture window, `MCN/MCP` never de-saturate and the loop oscillates.

## Sizing procedure

1. **For Recycling Folded Cascode (+ optional Monticelli Class-AB stage):**
   - Choose **PMOS split input pair** (`M1a, M1b, M2a, M2b` — verify all four are **PMOS** connected to the PMOS tail `M0` drain) so the `1:K` recycling mirrors (`M3b:M3a`, `M4b:M4a`) are **high-`f_T` NMOS** (`f_p,mir` stays far above `GBW`).
   - Run `analog_calc.py rfc`:
     ```text
     python <skill>/scripts/analog_calc.py rfc --gbw 100e6 --cl 5p --k 3 --ft-mir 6e9 --iq-ab 200u
     ```
   - **Mandatory systematic-offset fix:** add two small cascode devices `M11, M12` (same cascode gate `V_bn_cas` as `M5/M6`, width `1/K` of `M5/M6`) in series with the diode-connected mirror references `M3b, M4b` so `V_DS(M3b) == V_DS(M3a)` and `V_DS(M4b) == V_DS(M4a)`. Without `M11/M12`, `M3b` sits at `V_GS3` while `M3a` sits at `V_GS3 - V_GS,cas` → `K * g_ds3 * dV_DS` creates several mV of systematic input offset.
   - Realize `1 : K` (`1 : 3`) strictly with `1` vs `3` identical unit fingers (`same L, same w_f`).
2. **For Floating Inverter Amplifier (`FIA`):**
   - Run `analog_calc.py fia --mode fia`:
     ```text
     python <skill>/scripts/analog_calc.py fia --mode fia --cres 1p --cx 250f --dvs 0.2 --gmid-eff 42 --vdd 1.0 --fs 20e6
     ```
   - Size `C_res` (`0.5–4 pF` high-density MOM/MIM with symmetrical top/bottom plate connection or two split `2*C_res` caps for perfect P/N parasitic balance) from the noise target `sigma_in`.
   - For closed-loop `> 50 dB` SC gain (**Cascoded FIA**), cascode the floating inverters and **reset internal cascode source nodes during `phi_rst`** so trapped charge from the previous sample causes zero memory/nonlinearity.
3. **For Ring Amplifier (`Ringamp`):**
   - Run `analog_calc.py fia --mode ringamp` to balance `I_ramp`, `t_d`, `|A_1|`, `|A_2|`, and `V_DZ` (or use a **resistive/CMOS-transmission-gate Class-AB dead-zone bias resistor** right before `MCP/MCN` for PVT-tracking dead-zone).

## Device-by-device tuning

| Device / Element | Bias type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `K` (`M3a/M3b` unit ratio in RFC) | unit mirror ratio | `G_m = (1+K)*g_m1a`, `SR = 2*K*I_b/C_L` | `GBW ↑`, `SR ↑`, `A_0 ↑` | **`f_p,mir = f_T/(1+K) ↓` → `PM ↓`**, mirror mismatch `∝ K` | `K = 3` (or `f_p,mir = 3.5 * GBW`) |
| `M3b/M3a, M4b/M4a` `L_mir` (RFC) | bottom mirror | `r_o3`, `1/f` noise vs `f_T,mir` (`PM`) | `A_0 ↑`, `1/f` noise ↓, matching ↑ | `C_gs3 ↑` → **`f_p,mir ↓` → `PM ↓` & settling doublet.** | `PM = 62–70 deg` with clean step |
| `M11/M12` (RFC diode cascodes) | cascode match | `V_DS(M3b) == V_DS(M3a)` balance | eliminates systematic offset & mirror ratio error across PVT | zero extra static power (`already in M1b/M2b branch!`) | `W_11 / W_5 == 1 / K`, `L_11 == L_5` |
| `MP_ab / MN_ab` (Monticelli mesh) | floating Class-AB | `I_Q` accuracy, `I_min` floor, high-f drive | `g_m,ab ↑` → lower series `1/g_m,ab` lag between N & P output gates | parasitic cap on folded cascode output node ↑ (`p_2 ↓` unless Miller `C_c` split to cascodes) | `g_m,ab ~= 1.5 * g_m,cascode` |
| `C_res` (FIA reservoir cap) | dynamic floating rail | `sigma_in` (`1/sqrt(C_res)`), gain `(C_res/C_x)` | **noise ↓, integration gain ↑** | `E_comp = 2*C_res*dV_s*V_DD ↑`, area ↑ | `sigma_in <= 0.7 * target` |
| `V_DZ` (Ringamp dead-zone) | dynamic / R-bias | phase margin / lock speed vs static accuracy | **faster dead-zone lock, zero ringing** | larger static dead-zone error `V_DZ / (2*|A_1|)` (unless fine Class-AB weak-zone conducts) | settles in `<= 1.5` cycles with `< 0.25 LSB` error |

**Tuning order**
1. RFC / Class-AB: verify `op_table.py` (`I_M3a == K * I_M3b` within `2 %`, zero systematic `V_os` with `M11/M12` present, Monticelli `I_Q` within `+-15 %` across `V_icm` and PVT).
2. RFC `stb` & large-signal step: verify `PM >= 60 deg` and check step settling to `0.1 %` for any mirror pole-zero doublet tail.
3. FIA / Ringamp: run clocked `tran` across `V_icm = 0.2..0.8 * VDD` and `SS_hot` / `FF_cold`, checking settled accuracy at end of `phi_amp` and `pss + pnoise` (`sampled` jitter/noise mode) for `sigma_in,rms`.

**Recipes**
- **Two-stage Folded-Cascode + Monticelli Class-AB has poor PM:** connect the two Miller capacitors `C_c,P` and `C_c,N` back to the **cascode source (folding) nodes** (`Ahuja / cascode-Miller compensation`) instead of the high-Z folded output nodes — pushes the output pole up by `(C_c / C_par)` and eliminates the RHP zero.
- **FIA gain varies slightly across corners in closed-loop SC:** add internal cascode FETs + reset switches on the cascode sources during `phi_rst` (Cascoded FIA).
- **Ringamp rings throughout `phi_amp` at `FF_cold, high VDD`:** Stage-1/2 delay-current product `t_d * I_ramp` grew at `FF_cold`. Use a CMOS resistor biased by replica inverter threshold to generate a **PVT-tracking Class-AB dead-zone** right ahead of `MCP/MCN`.

## Testbench and measurements

Bench A — **RFC / Class-AB (`stb` + large-step `tran` + `noise` + `mc`) / FIA & Ringamp (clocked SC `tran` + `pss`/`pnoise` sampled):**
| Metric | How |
|---|---|
| RFC `A_0, GBW, PM` & doublet check | `stb` + `0.1 %` fine-band step settling (`analog_calc.py step step.csv --band 0.001`: doublet shows as slow tail) |
| Class-AB `I_Q` vs `I_peak` & `THD` | DC quiescent `I(MP_out), I(MN_out)` + large-step peak `I(CL)` + full-swing sine `THD` (`serdes_calc.py lin` / FFT) |
| FIA / Ringamp settled error, `V_icm` CMRR & `sigma_in` | Clocked SC bench sweeping `V_in,diff` & `V_icm`; `pss` + `pnoise` (`timedomain`/`sampled` at end of `phi_amp`) |

## Sanity ranges

- RFC `GBW` equals conventional FC instead of `~2x` → either `K` was left at `1`, `M3a/M4a` drains were wired to the wrong side (must **cross over** so `M1a` and `M2b->M3b->M3a` add **in phase** at `M5` source), or `M1a..M2b` have wrong MOS polarity.
- Monticelli `I_Q` explodes `10x` at `FF_cold` → diode bias stack and `MP_out/MN_out` used different transistor `VT` flavors or `L` values, breaking the translinear loop.
- FIA output common mode drifts `> 30 mV` during `phi_amp` → `C_res` has asymmetric parasitic capacitance to ground (`use split symmetric `2*C_res` caps back-to-back so bottom-plate `C_bot` is equal on `V_res+` and `V_res-`.**).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| RFC signals cancel (`A_0 < 0 dB`) | Cross-over connection of `M1b/M2b` to `M4b/M3b` | `M1a` (Vinp) feeds `M5` source; **`M2b` (Vinn)** must feed `M3b->M3a` into the **same `M5` source** so signals add. | — |
| RFC has `4 mV` nominal offset at `TT` | `V_DS(M3b)` vs `V_DS(M3a)` | Insert `1/K`-sized cascode `M11/M12` above diode `M3b/M4b` | Zero extra current |
| Monticelli output clips `0.35 V` from rail | Floating mesh `MP_ab/MN_ab` saturating early | Adjust bias-stack `V_GS` so `V_G(MN_ab)` allows `V_G(MP_out)` to swing to `VSS + V_dsat` | Check `I_Q` spread |
| Ringamp dead-zone error too large | `V_DZ / (2*|A_1|)` | Lengthen `L` of Stage-1 inverter (`|A_1| ↑` to `20–30 V/V`) or bias edge of dead-zone in weak Class-AB | Slightly slower initial slew |

## Trade-offs

RFC trades one extra mirror pole-zero pair (`limiting max UGF to ~f_T,mir / 12`) for **higher `GBW` (`(1+K)/2`), slew rate and DC gain and lower noise at the same power** (check the numbers with `analog_calc.py rfc`). Monticelli Class-AB decouples `SR` from `I_Q` **at the cost of careful translinear matching (`same VT flavor & L`) and two-pole Miller compensation**. FIA and Ringamp eliminate static bias power and headroom limits **at the requirement of clocked reset/auto-zero phases**.

## Worked example

**Target:** `100 MHz` `GBW` (`120 MHz` with `20 %` margin) Recycling Folded Cascode driving `C_L = 5 pF` (`K = 3`, NMOS mirror `f_T = 6 GHz`).
1. Run `python <skill>/scripts/analog_calc.py rfc --gbw 100e6 --cl 5p --k 3 --ft-mir 6e9 --iq-ab 200u`:
   - Needed `G_m,eff = 3.77 mS` → each split PMOS quarter `M1a/b, M2a/b` needs only `g_m1a = 942.5 uS` (`I = 58.9 uA` at `gm/ID = 16`).
   - Total core current `= 471.2 uA` (conventional FC would need `942 uA` for the same `G_m`), `SR_RFC = 141.4 V/us` (`3.0x` conventional FC `47.1 V/us`).
   - Mirror pole `f_p,mir = 1.5 GHz` (`> 12x` design `GBW` → `PM` degradation `< 5 deg`, zero doublet issue), thermal noise `= 6.38 nV/sqrt(Hz)`.
