# Power & cross-domain blocks: Charge pumps, DC-DC loops and Level shifters

Devices: **Switched-Capacitor Charge Pump / SC DC-DC** (`2:1`, `1:2` doubler, Dickson `N`-stage, or cross-coupled 4-switch latch pump: flying caps `C_fly`, output cap `C_out`, power switches `M_sw`, non-overlapping bootstrapped/cross-domain gate drivers); **Inductive Buck/Boost Converter** (high-side/low-side power FETs `M_HS, M_LS`, dead-time controller, external `L, C_out`, PWM/current-mode Type-II or Type-III compensator); **Cross-Domain Level Shifter (`LS`)** (low-domain inverter `VDDL`, NMOS pull-down pair `MN1/MN2`, cross-coupled PMOS latch `MP1/MP2` or contention- mitigated current-limiting Wilson/pass-gate assist on `VDDH`, plus optional `supply-valid` POR clamp).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| On-chip boosted gate drive (`bootstrapped/NVM/varactor/pass-gate`, `1–20 mA`) or fully integrated fractional rail (`2:1` step-down, `1:2` doubler, negative bias) with **no external inductor** → **Switched-Capacitor (`SC`) Charge Pump** | Continuous arbitrary conversion ratio at `> 50 mA – 10 A` with `> 85–95 %` efficiency across wide `V_in` → **Inductive Buck / Boost DC-DC** |
| Step-down at low power (`< 10 mA`) where `V_out` is close to `V_in` (`V_out / V_in > 0.75`) **and** ultra-clean ripple/PSRR is required (`VCO / SerDes AFE / RF`) → [references/blocks/ldo.md](ldo.md) (or **Buck + post-LDO**) | `V_out / V_in < 0.5` at `> 20 mA` (LDO burns `> 50 %` power as heat) → Buck or `2:1` SC pre-regulator |
| Digital control, clock, or enable crossing from `VDDL` (`0.7–1.0 V`) to `VDDH` (`1.8–3.3 V` or regulated domain) with **zero static crowbar current** on `VDDH` → **Cross-coupled / contention-mitigated Level Shifter** | Crossing **down** from `VDDH` to `VDDL` (`overvoltage-tolerant CMOS inverter` on `VDDL` using thick-oxide/IO input FETs suffices if `VDDH` flag is handled) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| SC Charge Pump efficiency `eta` | `65–88 %` (near rational target ratio `M/N * V_in`) | Upper-bounded by ideal linear drop `V_out / (M/N * V_in)` **minus** bottom-plate `alpha * C_fly * V_sw^2 * f_sw` loss. |
| SC output resistance `R_out` & ripple | `5–200 Ohm`, `dV_pp = 5–50 mV` (`4-phase interleaved: < 10 mV`) | Interleaving `K = 2..8` phases shrinks `C_out` ripple by `~K` without adding external caps. |
| Inductive Buck crossover `f_c` & `PM` | `f_c = f_sw / 10 .. f_sw / 5`, `PM >= 55 deg` | Voltage-mode LC double pole `f_LC = 1/(2*pi*sqrt(L*C))` drops phase `-180 deg` abruptly → **requires Type-III (2 zeros)** or **Current-Mode + Type-II**. |
| Level-shifter delay & duty-cycle distortion (`DCD`) | `30 ps – 2 ns`, `DCD < +-2 %` (for clock paths) | Plain cross-coupled PMOS latch fails completely at `SS_NMOS / FF_PMOS` + low `VDDL` (`< 0.65 V`) due to **write contention**. |
| Power-up / power-down safe state (`VDDL = 0, VDDH = on`) | Defined `0` or `1` output, `I_crowbar = 0` | When `VDDL` collapses or ramps after `VDDH`, unguarded LS nodes float mid-rail (`mA` crowbar current + accidental enable assertion). |

## Key equations

- **Switched-Capacitor Charge Pump `R_out` (Seeman-Sanders Slow-Switching `SSL` & Fast-Switching `FSL` limits):**
  - `V_out,no-load = M_ratio * V_in` (e.g. `2 * V_in` for 1-stage doubler; `(N+1)*V_in - N*V_drop` for diode Dickson; `(N+1)*V_in` for cross-coupled latch Dickson with zero threshold drop).
  - Slow-switching limit (`f_sw` low, full charge transfer): `R_SSL = k_SSL / (f_sw * C_fly)` (`k_SSL = 1` for ideal 2-phase doubler; `N` for `N`-stage Dickson).
  - Fast-switching limit (`f_sw` high, switch `R_on` limited): `R_FSL = k_FSL * R_on / D` (sum of `a_{r,i}^2 * R_on,i / D_i`).
  - Combined output resistance: **`R_out ~= sqrt(R_SSL^2 + R_FSL^2)`**. Raising `f_sw` past the knee `f_opt` where `R_SSL = R_FSL` **stops lowering `R_out`** while burning `f_sw * (alpha_bot * C_fly * V^2 + C_gate * V_drv^2)` parasitic power linearly with `f_sw`.
  - Output ripple (single phase): `dV_pp ~= I_load / (2 * f_sw * C_out)`.
- **Inductive Buck converter (`D = V_out / V_in`, `dI_L = V_out*(1 - D) / (L * f_sw)`):**
  - Voltage-mode plant: `f_LC = 1 / (2*pi*sqrt(L * C_out))`, `f_z,ESR = 1 / (2*pi * R_ESR * C_out)`. Ceramic `C_out` has tiny `R_ESR` (`f_z,ESR >> f_c`) → plant phase hits `-180 deg` right above `f_LC`, so a **Type-III compensator** must place **two zeros near `f_LC`**.
  - Peak/valley **Current-Mode Control**: inner current loop turns `L` into a controlled current source → plant becomes **1st-order `R_load || C_out`** (compensated easily with **Type-II**), **plus mandatory slope compensation `m_a >= 0.5 * m_2` when `D >= 0.5`** to prevent sub-harmonic oscillation (`period doubling`).
  - Boost / Buck-Boost **Right-Half-Plane Zero (`f_RHPZ = R_load * (1 - D)^2 / (2*pi * L)`):** **cannot** be canceled; loop `f_c` **must stay `<= f_RHPZ / 3` at maximum load and minimum `V_in`**.
- **Cross-Domain Level Shifter contention ratio (`VDDL` driving `MN1/MN2` vs `VDDH` `MP1/MP2`):**
  During a transition, `MN1` (gate = `VDDL` — weak or subthreshold when `VDDL <= 0.65 V`) must overpower `MP1` (gate = `0`, `|V_GS,P| = VDDH` — deep strong inversion). At **`FS` (`Fast PMOS, Slow NMOS`), cold temperature, `VDDL_min` & `VDDH_max`**, plain `MP1` wins and the latch **never flips**.
  *Solutions:* (a) **Wilson / current-mirror-limited top** or **series PMOS cut-off transistor** gated by the opposite input (cuts off `MP1`'s `VDDH` path during `MN1` pull-down); (b) **depletion/low-`VT` NMOS** (with thick-oxide drain cascode if `VDDH` exceeds core `V_max`); (c) **explicit `POR / VDDL_OK` clamp** forcing known output when `VDDL` is invalid.

## Sizing procedure

1. **For SC Charge Pump (`I_load,max`, allowed drop `dV_drop = V_no_load - V_out,min`):**
   - Budget `R_out,max = dV_drop / I_load,max`; allocate `R_SSL ~= R_FSL ~= R_out,max / sqrt(2)`.
   - Choose `f_sw` (`10–200 MHz` on-chip) and `C_fly = k_SSL / (f_sw * R_SSL)` using high-density MOM/MIM (`keep bottom-plate parasitic `alpha_bot = C_bot / C_fly` minimal — connect the higher-swing node to the TOP plate, or shield over deep N-well.**).
   - Size switches `M_sw` so `k_FSL * R_on <= R_FSL` at `SS_cold` (`check device breakdown `|V_GS|, |V_DS|, |V_GD| <= V_max_PDK` across ALL clock phases!**), and add `t_dead` non-overlap (`1–3 %` of `T_sw`) so `C_fly` never shorts `V_in` directly to `GND`/`V_out`.
2. **For Cross-Domain Level Shifter (`VDDL -> VDDH`):**
   - Check voltage rating first: if `VDDH > 1.1 * VDD_core_max` (e.g. `2.5 V` vs `1.0 V`), **every transistor seeing `VDDH` (`MP1/MP2` and `MN_cascode` shielding `MN1/MN2` drains) MUST be an IO / thick-oxide device**. Never expose a thin-oxide core drain directly to `VDDH`.
   - Use **contention-free split-gate / pass-gate-assisted or current-starved PMOS** topology rather than a brute-force `20x` wide `MN1`: cut off the fighting PMOS branch with a series PMOS driven by the complementary node, keeping `MP_keep` weak (`L = 2–4 * Lmin`, narrow `W`).
   - Add a supply-valid (`POR`-style) flag from the `VDDL` domain as a NAND/NOR clamp at the output buffer when driving power switches, charge pumps, or reset lines.

## Device-by-device tuning

| Device / Element | Bias / Type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `C_fly` (charge pump) | passive | `R_SSL = k / (f_sw * C_fly)`, max load capability | `R_SSL ↓`, `V_out` load regulation ↑ | area ↑↑; bottom-plate loss `alpha * C_fly * V^2 * f_sw` ↑ linearly. | `R_SSL ~= R_FSL` at `I_load,max` |
| `f_sw` (pump clock) | digital clock | `R_SSL` vs switching loss | `R_SSL ↓` until `R_FSL` dominates, ripple ↓ | gate-drive & `C_bot` dynamic loss ↑ `∝ f_sw` (**use PFM / hysteresis skip at light load.**) | `R_SSL <= R_FSL` |
| `M_sw` (`SC` / `Buck` power FETs) | rail-driven switch | conduction loss `I^2 * R_on` vs gate loss `C_gg * V^2 * f_sw` | `R_on ↓` (heavy-load `eta ↑`) | `C_gg ↑` (light-load `eta ↓`), overlap shoot-through risk ↑ | `P_cond ~= P_gate` at target nominal load |
| `t_dead` (non-overlap dead time) | clock delay | prevents `M_HS + M_LS` shoot-through crowbar | safer against `FF` skew shoot-through (`0` crowbar spike) | in Buck: body diode conducts during excessive `t_dead` (`V_d ~ 0.7 V` loss + reverse recovery) | `t_dead = 2..4 %` of `T_sw` (zero overlap across all PVT) |
| `MN1/MN2` vs `MP1/MP2` (`Level Shifter`) | contention latch | `VDDL_min` operating floor, `t_pd`, `DCD` | stronger `MN` / weaker `MP` (`longer L_P`) lowers `VDDL_min`. | too weak `MP` slows rising edge → **`DCD` skews**. Equalize rise/fall in output `VDDH` inverter chain | flips cleanly at **`FS_cold`, `VDDL_min`, `VDDH_max`** with `< 2 %` DCD |

**Tuning order**
1. Voltage-stress & well check (`|V_GS|, |V_DS|, |V_GB|` across every phase and startup ramp `<= PDK V_max`; N-well of flying-cap PMOS switches tied to highest instantaneous source/drain).
2. Non-overlapping dead time verification at `FF_cold` and `SS_hot` (inspect instantaneous supply current: distinguish capacitive `C * dV/dt` charging pulses from destructive `M_HS + M_LS` shoot-through).
3. Heavy-load `V_out` regulation (`SS_hot`, `V_in,min`) and light-load efficiency / ripple.
4. Loop stability (`pss` + `pstb` / average-model `stb` for regulated pumps and Buck/Boost across `I_load,min..max`).
5. Level-shifter worst contention corner (**`FS` — Fast PMOS / Slow NMOS, `-40 C`, `VDDL_min`, `VDDH_max`**) + power-sequencing transient (`VDDH` up while `VDDL = 0`).

**Recipes**
- **Level shifter fails to toggle at `-40 C`, `FS` corner, `VDDL = 0.65 V`:** do **not** just make `MN1` `50x` wider (huge `VDDL` input cap & still fails at `0.55 V`). Add a **series current-interrupting PMOS** above each cross-coupled keeper (or a `VDDL`-referenced pass-gate + capacitor kick) and lengthen keeper `L_P = 3 * Lmin`.
- **PMOS switch bulk diode forward-biases in a `1:2` voltage doubler:** while `V_out` ramps from `0 V` to `2 * V_in`, the top PMOS sees `V_in` on one side and `V_out < V_in` (during startup) then `V_out > V_in` (steady state). Tie its N-well via a **dynamic bulk-selector (`max(V_fly, V_out)`)** so the drain/source-to-well junction never forward-biases.
- **Current-mode Buck alternates wide-narrow-wide duty cycles (`D > 0.5`):** classic sub-harmonic instability. Add compensating ramp `m_a >= 0.5..1.0 * (V_out / L)` to the sensed current ramp.

## Testbench and measurements

Bench A — **Periodic steady-state / transient power & cross-domain bench:**
| Metric | How |
|---|---|
| Efficiency `eta` & `R_out` | Settled periodic window `T_win = K * T_sw` (`dV_cout(t2) == dV_cout(t1)` so stored cap energy = 0): `eta = (average(V_out * I_load)) / average(V_in * I_in)` |
| Output ripple `dV_pp` & load step | Settled `pk-pk` on `V(out)`; `ipulse` `I_min <-> I_max` droop and recovery time (`analog_calc.py step`) |
| Regulated loop `PM` / `GM` | Average model `.stb` (inductive/linearized) cross-checked by Spectre `pss` + `pstb` or load-step damping. |
| Level-shifter `t_pd,LH / t_pd,HL`, `DCD`, `I_stat` | Pulse at `VDDL` → measure `50 % VDDL` to `50 % VDDH` both edges, clock duty (`analog_calc.py clock`), static `I(VDDH)` in both states **and** with `VDDL = 0 V` |

## Sanity ranges

- Measured efficiency `eta > 100 %` (or `> M_ratio * V_in / V_out` in an unregulated SC converter) → **measurement window bug**: `C_out` was precharged by `.ic` and is discharging into the load. Measure **only** after `V(out)` reaches periodic steady state (`V(t + N*T_sw) == V(t)` within `0.1 mV`).
- `10 mA` sharp current spikes on `V_in` at every clock edge while `I_load = 0.5 mA` → either overlapping switches (`shoot-through` — check `V_GS` of both switches simultaneously) or huge unshielded `C_bot` charging.
- Level shifter works at `TT_27` and fails `15 %` of Monte Carlo at `SS/FS_cold` → contention margin is negative in the tail; run `spec_check.py yield` at `FS_cold, VDDL_min, VDDH_max`.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Doubler settles at `1.3 * V_in` instead of `~1.9 * V_in` | PMOS N-well forward-biased, or high-side switch gate only swings `0..V_in` instead of `V_in..2*V_in`. | Add cross-coupled level-shifted gate driver (`V_in .. V_out`) + dynamic bulk tie | Aux bootstrap caps |
| Buck rings at `f_LC` on load step | Phase dip near `f_LC` (`Type-II` used on ceramic-cap voltage-mode Buck) | Upgrade compensator to **Type-III** (two zeros at `0.8 * f_LC`) or current-mode control | 2 extra passive `R, C` |
| Boost goes unstable ONLY at heavy load, low `V_in` | `f_RHPZ = R_load*(1-D)^2 / (2*pi*L)` dropped below `2 * f_c`. | Lower loop crossover `f_c <= f_RHPZ_min / 3` (or lower `L`) | Slower load recovery |
| Level shifter draws `500 uA` DC when `VDDL` is powered off | Floating `VDDL` input leaves `MN1/MN2` or `VDDH` gate at mid-rail | Gate with `VDDH`-domain `vddl_valid` (`POR`) flag forcing rail state | 1 NAND/NOR gate |

## Trade-offs

In SC charge pumps, larger `C_fly` and wider `M_sw` cut heavy-load `R_out`, **at direct cost in bottom-plate and gate-drive losses (`P_sw ∝ f_sw * C`) that crush light-load efficiency unless frequency is scaled down (PFM)**. In inductive converters, smaller `L` raises `f_RHPZ` and shrinks footprint **at higher ripple current `dI_L` and core/RMS loss**. In level shifters, contention mitigation adds `2–4` transistors **to gain `200–300 mV` lower `VDDL_min` and order-of-magnitude better yield across skewed corners**.

## Worked example

**Target:** On-chip `2-phase` interleaved `1:2` SC voltage doubler (`V_in = 1.0 V` → `V_out >= 1.8 V` at `I_load = 2 mA`, ripple `dV_pp <= 15 mV`, `f_sw = 50 MHz`).
1. **Resistance budget:** `V_no-load = 2.0 V` → allowed drop `dV = 0.2 V` → `R_out,max = 0.2 / 2 mA = 100 Ohm`. Allocate `R_SSL = R_FSL = 100 / sqrt(2) = 70.7 Ohm`.
2. **Flying & output capacitors:** total `C_fly = 1 / (50 MHz * 70.7 Ohm) = 283 fF` (`141 fF` per interleaved phase). With `2-phase` interleaving (`effective ripple rate = 2 * f_sw = 100 MHz`), `C_out >= I_load / (2 * f_sw * dV_pp) = 2 mA / (100 MHz * 15 mV) = 1.33 pF` → choose `C_out = 2.0 pF`.
3. **Switches & verification:** four switches per phase conduct in series pairs (`k_FSL = 4` at `D = 0.48`) → each switch needs `R_on <= 70.7 * 0.48 / 4 ~= 8.5 Ohm` at `SS_cold` (`V_ov` boosted to `1.0 V` via cross-coupled clock bootstrap; IO devices where `|V_DS| = 2.0 V` during startup/fault). Verify settled efficiency over `10` cycles after `500 ns` startup and check `dcpath` / breakdown voltages across all phases.
