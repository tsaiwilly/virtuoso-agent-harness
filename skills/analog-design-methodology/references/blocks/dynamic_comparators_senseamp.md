# Low-voltage dynamic comparators & offset-canceling sense amplifiers

Devices: **Double-Tail Comparator** (Stage-1 dynamic pre-amp: `M_tail1`, input pair `M_1/M_2`, PMOS reset switches `M_3/M_4` on nodes `f_n/f_p`; Stage-2 latch: intermediate shielding/gain pair `M_R1/M_R2`, cross-coupled inverters `M_5–M_8`, independent tail `M_tail2`); **Regeneratively-Boosted Double-Tail Comparator** (adds cross-coupled PMOS keepers `M_c1/M_c2` + cut-off switches on `f_n/f_p` for exponential `dV_fn` gain & zero static shoot-through); **FIA-Preamp Comparator** (floating-reservoir CMOS inverter pre-amp + StrongARM latch); **Offset-Canceling SRAM/DRAM Sense Amplifier (`OCSA`)** (coupling caps storing trip-point/VT mismatch during precharge before bitline evaluation).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| **`V_DD <= 0.65 – 0.85 V`** (StrongARM stacks 4 transistors and slows dramatically at low `V_DD` / low `V_icm`) **or low kickback onto a sensitive CDAC/bitline is needed** → **Double-Tail Comparator** (self-timed or regeneratively boosted) | `V_DD >= 0.9 – 1.2 V` with well-controlled `V_icm ~= 0.6 * V_DD` and single-phase simplicity → classic StrongARM ([references/blocks/comparator_strongarm.md](comparator_strongarm.md)) |
| **`>= 11–14 bit` low-power SAR ADC** where comparator thermal noise (`< 50 uV rms`) dominates total ADC power and `V_icm` varies (e.g. monotonic switching) → **FIA-Preamp Dynamic Comparator** (several times better `E * sigma_n^2` FoM than a bare StrongARM at equal noise & `V_icm`-insensitive) | Ultra-high-speed `> 5–20 GS/s` SerDes / loop-unrolled `6–8 bit` SAR where reset of `C_res` limits cycle rate → **self-timed double-tail or CML-latched comparator** |
| Low-voltage SRAM / DRAM / CiM bitline sensing with `< 30–50 mV` bitline swing across severe FinFET/nanoscale `V_T` mismatch → **Capacitive Offset-Canceling / Flip-Point Sense Amplifier (`OCSA`)** | Large full-rail swing memory array → standard 6T/8T cross-coupled latch SA |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Minimum operating `V_DD` | Double-Tail: **`0.45 – 0.65 V`**; StrongARM: `0.75 – 0.9 V` | Double-Tail stacks only **2** FETs in Stage 1 (`M_tail1 + M_1`) and **3** in Stage 2 (`independent of V_icm`) |
| Clock-to-Q delay (`1 mV` overdrive) | `25 – 300 ps` (advanced node) | Delay degrades with rising temperature (`d(t_0)/dT > 0` in Double-Tail: **always sign off at `SS_125` AND `SS_m40`.**) |
| Input-referred noise `sigma_n` | `40 uV – 1.2 mV rms` | Controlled by **`C_fn` (`Stage-1 integration cap`)** and Stage-1 `gm/ID` (`sigma_n^2 ∝ kT / (C_fn * G_1)`) |
| Kickback voltage onto input | Double-Tail: **`2 – 5x` lower** than StrongARM | `M_R1/M_R2` isolate rail-to-rail `Outp/Outn` swings from `M_1/M_2` drains. |
| Sense-amp residual `3*sigma` offset | Uncanceled: `25 – 60 mV`; `OCSA`: **`4 – 12 mV`** | Directly sets minimum reliable bitline discharge time (`SRAM read speed & energy`). |

## Key equations

- **Double-Tail two-stage delay:**
  `t_total = t_0 + t_latch`, where `t_0 ~= 2 * V_THN * C_L,out / I_tail2` (time until latch regeneration starts) and:
  `t_latch = (C_L,out / g_m,eff) * ln( (V_DD / 2) / dV_0 )`, with initial latch imbalance **`dV_0 = (2 * V_THN * g_m,R / I_tail2) * (g_m1 * t_0 / C_fn) * dV_in`**.
  - **Key physical insight:** `I_tail1` (Stage 1) and `I_tail2` (Stage 2) are **decoupled**. Keep `I_tail1` moderate (`high gm1/I_tail1 = 16–20` for **low offset & low thermal noise** and longer integration window `t_0`), while making `I_tail2` large (`fast regeneration tau_reg = C_L,out / g_m,eff`).
  - **Warning:** if `I_tail2` is made *too* huge (`t_0` tiny), `f_n/f_p` barely integrate any `dV_fn` before `Stage 2` fires → **`dV_0` collapses, and Stage-2 latch mismatch & noise are no longer suppressed by Stage-1 gain (`G_1 = g_m1 * t_0 / C_fn`).** Keep Stage-1 differential voltage gain before latch trigger **`G_1 >= 4..8 V/V`**.
- **Inner regenerative boost (boosted double-tail):** cross-coupled PMOS `M_c1/M_c2` on `f_n/f_p` multiply `dV_fn` by `exp(G_m,c * t_0 / C_fn)` AND hold one `M_R` ON during regeneration (`g_m,eff -> g_m,eff + g_m,R`), cutting `t_latch` by `30–50 %` at `V_DD = 0.6 V` (series NMOS cut-off switches prevent static current after decision).
- **Offset-Canceling Sense Amplifier (`OCSA`):**
  During precharge (`AZ` phase), each inverter / sensing branch is shorted (or biased at its metastability flip point) while coupling capacitors `C_c` sample `V_trip,L - V_trip,R = dV_TH`. During bitline sense, `dV_BL` adds directly on top of the exact stored trip point → residual offset shrinks to **`dV_os,res ~= dV_TH / (1 + A_az) + dQ_sw / C_c`**.

## Sizing procedure

1. **Choose the dynamic comparator topology by `V_DD`, `sigma_n`, and `f_clk`:**
   - `sigma_n < 150 uV` at low energy (`<= 100 MS/s`): size an **FIA pre-amp** (`analog_calc.py fia --mode fia`) ahead of a minimum-size StrongARM/Double-Tail latch.
   - `V_DD <= 0.8 V` or `> 200 MS/s – 5 GS/s`: choose a **self-timed double-tail** (PMOS-input Stage 1 → direct NMOS-latch Stage 2 without extra `M_R` inversion) or a **regeneratively-boosted Double-Tail**.
2. **Stage-1 pre-amplifier sizing (`sets 85 % of offset & thermal noise`):**
   - Size `M_1/M_2` with `gm/ID = 16–20`, `L = 1–2 * Lmin`, `W * L` from `analog_calc.py pelgrom` (plus calibration DAC if `3*sigma` offset spec is `< 2 mV` — **in high-speed ADCs, a tiny `5-bit` unbalanced-cap / current-trim offset DAC at `f_n/f_p` is `10x` faster and lower-power than giant `50 um` input FETs**; size `M_1/M_2` for **thermal noise**, trim static offset).
   - Size `C_fn` (explicit symmetric MOM cap if thermal noise `sigma_n` requires it: `sigma_n,1^2 ~= 2 * n * kT / (C_fn * (V_DD - V_TH) * (gm/ID)_1 * factor)`).
3. **Stage-2 latch & handoff timing (`sets speed & metastability`):**
   - Size `M_5–M_8` at `L = Lmin` for `tau_reg = C_out / g_m,latch <= t_budget / 30` (`P_meta < 10^-15`).
   - Tune `W_tail2 / W_tail1` so that at the instant `Outp/Outn` crosses latch threshold (`t = t_0`), `f_n/f_p` has discharged by **`250 – 450 mV`** (`G_1 ~= 5–10 V/V` -> Stage-2 latch offset & noise divided by `5–10x`).
4. **Output SR / dynamic NOR latch:** follow `Outp, Outn` (which reset to `0/0` in Double-Tail or `VDD/VDD` in StrongARM) with a matched **NAND** (for `VDD/VDD` reset) or **NOR** (for `0/0` reset) RS latch so the downstream SAR/DFE register sees clean rail-to-rail hold data across the entire clock period.

## Device-by-device tuning

| Device / Element | Role | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|
| `M_1/M_2` (`Stage-1` input pair) | `V_os`, `sigma_n`, `G_1`, kickback | `V_os ↓`, `sigma_n ↓`, `G_1 ↑` | `C_in ↑`, kickback ↑, `C_fn ↑` (slower `f_n` discharge unless `I_tail1` scales) | `sigma_n` meets budget (trim excess `V_os` digitally if faster) |
| `I_tail1` (`M_tail1` width) | `f_n/f_p` discharge rate | faster Stage-1 discharge (`t_delay ↓`) | **`gm1 / I_tail1 ↓` & shorter integration time → `G_1 ↓`, `sigma_n ↑`, Stage-2 offset leaks through.** | `dV_cm(f_n)` reaches `~0.35 V` right at `t_0` |
| `I_tail2` (`M_tail2` width) | `t_0` latch trigger time & initial slew | `t_0 ↓` (`faster trigger!`) | **fires Stage 2 TOO EARLY before `dV_fn` builds up → `sigma_n` & `V_os` explode.** | `G_1(t_0) >= 5 V/V` across all corners. |
| `C_fn` (explicit cap on `f_n/f_p`) | thermal-noise integration bandwidth | **`sigma_n ↓` (`1/sqrt(C_fn)`), `G_1` timing easier** | energy per decision `C_fn * V_DD^2` ↑, `t_delay` ↑ | `sigma_n <= target` |
| `C_c` & `AZ` switch (`OCSA`) | offset storage in memory SA | smaller charge-injection error & less `C_c / (C_c + C_par)` attenuation | precharge time & cell pitch area ↑ (`must fit column pitch!`) | `3*sigma(V_os,SA) <= 0.2 * dV_BL,min` |

**Tuning order**
1. Verify reset state (`Outp, Outn` fully `0/0` or `1/1`, `RS` latch holds previous bit without glitching) and check which clock edge triggers evaluation.
2. Sweep differential overdrive `dV_in` (`10 uV .. 100 mV` log steps) at `TT`, `SS_125`, `SS_m40`, and `FF` (`[references/verification/timing_bench.md](../verification/timing_bench.md)`): plot `t_clk_q` vs `log10(dV_in)` → slope gives `tau_reg` directly.
3. Check **`f_n/f_p` vs `Outp/Outn` waveforms at `t_0`** across `V_icm` and temperature: confirm Stage 1 builds `>= 5x` differential gain *before* Stage 2 latches at **both `-40 C` and `125 C`** (`Double-Tail delay & handoff shift with temperature!`).
4. Measure dynamic offset (`mc` overdrive ramp / binary search) and dynamic input-referred noise (`pss + pnoise` `sampled` / transient-noise CDF fit, [references/verification/sampled_measurements.md](../verification/sampled_measurements.md)).

**Recipes**
- **Double-Tail offset/noise is `3x` worse than hand `M_1/M_2` Pelgrom prediction:** `M_tail2` is turning Stage 2 ON in `15 ps` while `f_n/f_p` has barely moved `40 mV`. **Shrink `M_tail2` (or delay Stage-2 clock by 1 inverter / use self-timed direct PMOS-to-NMOS coupling where Stage 2 CANNOT turn on until `f_n/f_p` rises past `V_THN`)** — the self-timed coupling makes the Stage-1-to-Stage-2 handoff **self-timed by `V_THN`** instead of a race between `I_tail1` and `I_tail2`.
- **Input kickback disturbs `10-bit` CDAC by `3 LSB`:** add half-sized **cross-coupled neutralization capacitors** (`M_neut` drain/source shorted to opposite drain, gate to input, `W_neut = 0.5 * W_in`) canceling `C_gd1` feedthrough, and shield with Double-Tail / FIA pre-amp.
- **OCSA sense amplifier fails at `SF / FS` skewed corner:** single-MOS `AZ` shorting switch fails to equalize trip point within `t_precharge` at low `V_DD` — use a low-`VT` CMOS transmission gate + half-size dummy charge-cancellation switch.

## Testbench and measurements

Bench A — **Clocked overdrive, metastability, kickback (`R_source` / `C_dac` source impedance), `mc` offset & `tran noise` CDF bench:**
| Metric | How |
|---|---|
| `t_clk_q(dV_in)` & `tau_reg` | Log overdrive sweep `0.1 mV, 1 mV, 10 mV` → `tau_reg = (t(0.1mV) - t(1mV)) / ln(10)` |
| Dynamic `V_os` (`mean` & `sigma`) | Classic `spectre` `mc` (`N >= 200`) with slow differential staircase (`0.2 mV/cycle`) → transition voltage per MC run → `spec_check.py yield` |
| Input-referred `sigma_n,rms` | Fix `dV_in` at `5` points around `0`, run `tran` with transient noise (`200+` cycles), fit `P(Q=1)` to `0.5*erfc(...)`. |
| Kickback peak error | Drive inputs through realistic `C_dac` (`e.g. 500 fF` floating after sample) and measure `dV(inp - inn)` just before latch decision. |

## Sanity ranges

- Measuring kickback with ideal `0-Ohm` `vdc`/`vpulse` voltage sources connected directly to `inp, inn` gives **`0.00 V` kickback** (`INVALID` bench — voltage sources swallow all kickback current. Drive through a sampled `C_hold` or `R_s`).
- Double-Tail `RS` latch flips on **reset** instead of **evaluation** → used a `NAND` RS latch (`expects active-low pulses from VDD/VDD reset`) on a `0/0`-reset Double-Tail output (`needs NOR RS latch`).
- Comparator appears to have `0.01 mV` hysteresis in one sweep direction and `8 mV` in the opposite → **memory / incomplete reset** of `f_n/f_p` or internal latch nodes at high `f_clk` (`widen M_3/M_4 reset switches`).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Wrong decisions on fast alternating `1-0-1-0` after long string of `1`s | Incomplete reset of `f_n/f_p` or `Outp/Outn` (`hysteresis memory!`) | Widen reset switches `M_3/M_4` & output reset switches (`settle within < 0.01 mV` in `t_rst`) | Clock cap ↑ |
| High `sigma_n` & `V_os` at `FF_cold` | `I_tail2 / I_tail1` race firing latch too early | Switch to **self-timed PMOS-input coupling** (`f_p/f_n` resets to `0 V`, PMOS input charges `f_p/f_n` UP to trigger NMOS latch at `V_THN`) | Inverters swap N/P |
| Delay blows up `4x` when `V_icm` drops to `0.25 V` | NMOS input pair starved (`V_GS1 = V_icm`) | Use a **PMOS input pair** (self-timed double-tail) for low `V_icm`, or **FIA pre-amp** for wide `V_icm`. | — |
| Static current flows after decision in a boosted double-tail | Missing series NMOS cut-off switch under `M_c1/M_c2`. | Add `Outp/Outn`-gated cut-off switches breaking the `f_n/f_p` keeper path once latched | 2 small FETs |

## Trade-offs

The double-tail comparator breaks StrongARM's `4-FET` stack into two `2/3-FET` stages, gaining **`0.5 V` headroom, `3–5x` lower kickback, and independent pre-amp vs latch current optimization**, **at the cost of resetting two sets of capacitive nodes (`~1.3x` clock/switching energy unless FIA pre-amp is used) and tighter Stage-1/Stage-2 handoff timing**.

## Worked example

**Target:** `12-bit`, `20 MS/s` `1.0 V` SAR ADC comparator needing `sigma_n <= 45 uV rms` at minimal energy (`FIA pre-amp` + small double-tail or StrongARM latch, `C_x = 250 fF`, `dV_s = 0.20 V`).
1. Run `python <skill>/scripts/analog_calc.py fia --mode fia --cres 1p --cx 250f --dvs 0.2 --gmid-eff 42 --vdd 1.0 --fs 20e6`:
   - `C_res = 1.0 pF` (realized as two symmetric `2 pF` series or `0.5 pF` cross-coupled MOM caps) gives pre-amp voltage gain **`A_v = 33.6 V/V` (`30.5 dB`)** → divides latch noise (`~600 uV`) & latch offset (`~12 mV`) down to `< 18 uV` and `< 0.36 mV` at the input.
   - Pre-amp input-referred noise **`sigma_n = 35.8 uV rms`** (`combined with latch: sqrt(35.8^2 + 18^2) = 40.1 uV rms <= 45 uV` ✓).
   - Energy per comparison `= 400 fJ` (`8.0 uW` at `20 MS/s`), **`FoM = 0.513 nJ*uV^2`**; the calculator also prints the ratio against a bare StrongARM latch at equal noise (several times better).
