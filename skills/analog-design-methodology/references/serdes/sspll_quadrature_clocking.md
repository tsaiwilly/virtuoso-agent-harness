# Block card: Low-jitter SerDes clocking (sub-sampling PLL, quadrature generation, JTF & DCC/QEC)

Devices: **sub-sampling PLL (`SSPLL`) / reference-sampling PLL** (isolated buffer + dummy-balanced sub-sampling T/H phase detector `SSPD` sampling VCO zero crossings directly without a feedback divider, pulser-gated sub-sampling charge pump `SSCP` or `BB-TDC` + digital loop filter, parallel dead-zone frequency-locked loop (dead-zone PD + divider) for harmonic acquisition, LC VCO (class-B, class-C or harmonic-tank) with a `2*f_0` tail filter); **quadrature & distribution chain** (injection-locked quadrature generator / `RC-PPF` / divide-by-2 from `2*f_clk`, coarse/fine **duty-cycle corrector `DCC`**, **quadrature error corrector `QEC`**, and inductively-peaked / resonant clock buffers).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `112G / 224G PAM4` (`56 / 112 GBd`) TX or TI-ADC RX requiring **total integrated clock `RJ` of tens of fs rms** from a `100–312.5 MHz` reference (`N` of roughly `100–300`) → **sub-sampling PLL (`SSPLL`) or reference-sampling digital PLL** | `<= 32 Gb/s` NRZ (`RJ` budget of a few hundred fs rms) where a standard divider CP-PLL ([references/serdes/pll.md](pll.md)) meets the budget without a dual FLL+SSPD loop |
| Generating `4` (`quarter-rate`, `28 GHz` for `112 GBd`) or `8` (`eighth-rate`, `14 GHz`) low-jitter phases without running the VCO at `56–112 GHz` → **quarter-rate LC SSPLL + injection-locked quadrature generator / `2-stage PPF` + background `DCC/QEC`** | Modest frequency where running a single VCO at `2 * f_clk` + CML divide-by-2 gives `0/90/180/270 deg` directly with a smaller IQ calibration range |
| Distributing `14 – 28 GHz` clocks across `4–8` SerDes lanes (`1–3 mm` spine) without `2x` jitter amplification (`JTF` peaking) or `> 100 mW` CMOS inverter power → **resonant or inductively peaked (series/shunt) CML/TIA clock spine** | Short `< 150 um` single-lane local clock at `<= 10 GHz` → unpeaked CMOS inverter buffer chain ([references/serdes/clocking_datapath_timing.md](clocking_datapath_timing.md)) |

## Typical specs and limits

| Metric | Typical (`112G / 224G PAM4`) | Comment |
|---|---|---|
| Integrated `RJ_rms` (`10 kHz – 100 MHz` / CDR-weighted) | **tens of fs rms** for the PLL plus distribution | IEEE 802.3ck/dj weights TX jitter through a **`4 MHz` first-order CDR high-pass filter** (`1 - H_cdr(s)`). |
| PLL jitter-power `FoM` | around **`-250 dB`** (`10*log10(sigma_t^2 * P_mW)`) | Divider CP-PLLs usually sit roughly 10 dB worse because of `N^2` CP noise; `serdes_calc.py sspll` prints both floors. |
| Reference spur | **`<= -60 dBc`** class | `1 dBc` of deterministic spur near `f_baud` boundaries converts directly into bounded `DJ`. |
| Post-calibration `DCD` & `QEC` (`EOJ`) | **`DCD <= 0.3 % UI`**, **`IQ error <= 0.3 – 0.5 deg` (`< 30–50 fs` EOJ)** | At `112 GBd` (`UI = 8.93 ps`), just **`1.0 deg` IQ error at `28 GHz` creates `99 fs` deterministic Even-Odd Jitter (`0.011 UI`)**. |
| Clock-chain JTF peaking per buffer | `<= 0.3 – 0.8 dB` (`total chain JTF <= 2–3 dB`) | `8` under-bandwidth inverter stages can amplify VCO/buffer white phase noise by **`+6..10 dB` (`2–3x` RJ explosion)**. |

## Key equations

- **Why a divider CP-PLL struggles at tens of fs & how an `SSPLL` solves it:**
  - In a divider PLL (`N = f_out / f_ref`), PFD/CP phase-detector gain is `I_cp / (2*pi)`, and feedback divides phase by `N` → **CP & divider noise power are multiplied by `N^2` (`+45 dB` at `N = 180`)**.
  - In an **SSPLL**, `f_ref` directly samples the undivided VCO sinewave `V_sw * sin(2*pi*f_vco*t)` at its steepest zero crossing (`slew rate SR = 2*pi * f_vco * V_sw`): effective phase-to-current gain is **`K_sspd = g_m,sam * V_sw * (t_pul / T_ref)` (`N` times larger phase slope)** → **SSCP noise is NOT multiplied by `N^2`.**
  - **Fundamental SSPLL in-band floor (`two terms — NEVER forget term 1!`):**
    `L_inband,SSPLL = 10*log10( N^2 * 10^(L_ref / 10) + 2*kT / (C_sam * V_sw^2 * f_ref) )`.
    *Crucial insight:* SSPLL eliminates `N^2 * (CP + divider)` noise, **but it STILL multiplies the input reference crystal/XO phase noise `L_ref` by `N^2`.** With an ultra-clean `-165 dBc/Hz` `156.25 MHz` XO, `N^2` (`28 GHz`) puts `L_ref,out` at `-120 dBc/Hz`, which allows widening `f_c` to `3–6 MHz` to suppress VCO `1/f^3` & thermal noise down to **tens of fs rms**.
- **Sampler kickback reference spur:** periodic sampling dumps `dQ` / modulates `dC_sam` on the VCO tank every `T_ref` → `spur_dBc ~= 20*log10( (f_vco / (2*f_ref)) * (dC_eff / C_tank) )`. **Never attach `SSPD` switches directly to the LC VCO tank.** Always insert a buffer with high reverse isolation (`S12 < -35 dB`) and an always-clocked dummy sampler so the buffer load is the same on sampled and unsampled edges.
- **Cascaded Clock-Buffer Jitter Transfer & Peaking:**
  `sigma_out^2 = integral [ S_PLL(f) * prod_{k=1..K} |JTF_k(f)|^2 + sum_k S_buf,k(f) * prod_{m>k} |JTF_m(f)|^2 ] * |1 - H_CDR(f)|^2 df`.
  When buffer `-3 dB` bandwidth `< 1.2 * f_clk`, ISI between consecutive clock edges causes **jitter amplification (`|JTF| > 1`)**. Resonant tank / series-shunt inductive peaking centers gain at `f_clk`, providing **bandpass phase-noise filtering (`|JTF| < 1` out-of-band) AND `2–3x` lower clock power**.
- **Quadrature Error → Even-Odd Jitter (`EOJ`):** at quarter-rate `f_clk = f_baud / 4`, phase error `delta_phi [deg]` on `CK_Q` shifts every odd/2nd UI boundary by **`EOJ = (delta_phi / 360) * T_clk = (delta_phi / 90) * UI`**.

## Sizing procedure

1. **Run `serdes_calc.py sspll` to partition XO reference, `C_sam`, loop `f_c`, VCO `L(1 MHz)`, buffer `JTF`, and `QEC`:**
   ```text
   python <skill>/scripts/serdes_calc.py sspll --fout 25e9 --fref 200e6 --fc 3e6 --vco-pn-1m -112 --csam 80f --vsw 0.8 --ref-pn -162 --buf-stages 4 --jtf-peak-db 0.8 --cdr-bw 4e6 --iq-err-deg 0.5 --power 15m
   ```
2. **Design the Dual-Path `FLL + SSPD` Architecture (`mandatory harmonic-lock protection`):**
   - An SSPD alone is periodic every `T_vco` and **will happily lock to ANY harmonic `k * f_ref` (`e.g. 178 * f_ref` or `181 * f_ref` instead of `180 * f_ref`)**.
   - Add a conventional divider + PFD **with an intentional dead zone `+-t_DZ` (`e.g. +-0.25 * T_vco`, dead-zone PD)**: during frequency acquisition (`|dt| > t_DZ`), the dead-zone PD overpowers the `SSPD` and steers the VCO to the exact `N * f_ref` harmonic; once locked inside `|dt| < t_DZ`, **dead-zone PD + divider CP turn completely OFF (`zero current, zero noise!`)**, handing clean phase control to `SSPD`.
   - Power down or gate the high-speed divider buffer path after lock if dead-zone PD monitors divided-down edges only outside a window, or keep a low-power `C2MOS/TSPC` monitor active.
3. **Size `SSPD` (`C_sam = 50–120 fF`), Pulser (`d_pul = t_pul / T_ref ~= 0.02..0.05`), and Loop Filter:**
   - Using a short pulser `t_pul` (`100–300 ps`) gating `SSCP` reduces `K_sspd = g_m,sam * V_sw * d_pul` to a manageable value so the loop-filter integration capacitor `C_1` fits on chip (`5–30 pF` instead of `500 pF` — or use a **hybrid analog-proportional + digital-integral ΔΣ DAC path** to eliminate large `C_1` completely).
4. **Design `DCC` and `QEC` (`< 30–50 fs` deterministic clock accuracy):**
   - **Sense right at the point of use (`final 4:1 TX MUX or Rank-1 ADC T/H`).** Sensing IQ error back at the PLL misses `1–2 ps` of P/N and I/Q wire skew along the clock spine.
   - **Replica-MUX / XOR low-pass sensor:** feed `CK_I, CK_Q, CK_IB, CK_QB` into a replica `4:1` pulse generator + RC low-pass filter + chopped/auto-zeroed low-noise comparator (`< 80 uV` offset → `< 25 fs` phase accuracy), adjusting `6–8 bit` fine `C-DAC` (`QEC`) and AC-coupled bias (`DCC`).

## Device-by-device tuning

| Block / Element | Mainly sets | Larger / More | Side effect / other move | Stop when |
|---|---|---|---|---|
| `C_sam` (`SSPD` sampling cap) | `kT/C_sam` sampled phase noise & kickback | `L_sam ↓` (`3 dB` per `2x`) | loads isolation buffer (`V_sw ↓` if too big → net `C_sam * V_sw^2` peaks near `C_sam ~ C_buf_load`) | `2*kT/(C_sam*V_sw^2*f_ref)` is `>= 6 dB` below `N^2 * S_ref`. |
| Isolation buffer (`VCO -> SSPD`) | reference spur (`S12` isolation) & `V_sw` | stronger drive → larger `V_sw` | VCO tank loading (`f_max ↓`) | reference spur **`<= -65 dBc`** |
| Pulser width `t_pul` (`SSCP` gate) | `K_sspd` (`loop BW f_c`) & `C_1` size | wider `t_pul` → `K_sspd ↑`, `f_c ↑` | requires proportionally larger `C_1` (`or lower g_m,sam`), lets more `SSCP` `1/f` noise in | `t_pul = 1.5..3 * T_vco` (`stable across PVT`) |
| dead-zone PD dead-zone width `+-t_DZ` | clean handoff between `FLL` and `SSPD` | safer against dead-zone PD chattering in lock. | **if `t_DZ > 0.40 * T_vco`, cycle-slip near harmonic boundary can lock to `(N +- 1)*f_ref`.** | `t_DZ = 0.20..0.30 * T_vco` across all corners. |
| Clock-spine `L_shunt / L_series` | buffer BW, `|JTF|` peaking (`<= 0.5 dB`), power | resonates `C_mux + C_wire` at `f_clk` (`power ↓ 50 %!`) | narrowband (`disable shunt L via switch below 0.6 * f_clk` for multi-rate legacy modes) | `|JTF(f)| <= 1.05` & full swing at `SS_hot` |
| `QEC` fine `C-DAC` (`LSB <= 25 fs`) | residual `EOJ` (`4-phase` spacing) | finer step → smaller limit-cycle `EOJ` | parasitic cap reduces max buffer BW (split into a coarse current-starved stage + a fine capacitor DAC) | `EOJ <= 35–50 fs pk` across temperature. |

**Tuning order**
1. Reference XO buffer first (`steep slew rate at ref input`. A slow sinusoidal `156 MHz` reference into a noisy CMOS inverter adds `-145 dBc/Hz` jitter right at the input, which **gets multiplied by `N^2` even in an SSPLL**).
2. VCO + isolation buffer + dummy-balanced `SSPD` (`pss + pnoise` & `pxf` kickback): verify `V_sw >= 0.6 V`, VCO `FoM <= -186 dBc/Hz`, and open-loop kickback spur `<= -65 dBc`.
3. dead-zone PD dead-zone window (`+-0.25 * T_vco`) vs `SSPD` capture range: run transient frequency acquisition from `+-5 %` initial VCO frequency error across `SS_hot` and `FF_cold` (`confirm exact N * f_ref harmonic every time, and zero dead-zone PD pulses once locked!`).
4. Clock spine + injection-locked quadrature generator or `PPF` + `DCC/QEC`: verify cascaded `pnoise` from PLL output to final `4:1 MUX` / `Rank-1 T/H` (`total added distribution RJ <= 15–25 fs rms`).

**Recipes**
- **SSPLL jitter looks fine in `pnoise`, yet the transient spectrum shows strong reference spurs (hundreds of fs of DJ):** `SSPD` switch charge injection is leaking backward through `C_gd` of the VCO buffer and modulating the VCO tank. Add a **2-stage neutralized CML/inverter buffer** + **complementary dummy sampler clocked by `REF_B`** so load impedance seen by the buffer is identical on sampled and unsampled edges.
- **SSPLL occasionally locks to `(N - 1) * f_ref` after supply droop:** dead-zone PD dead-zone widened past `+-0.5 * T_vco` at `SS_cold`. Track `t_DZ` using a **VCO-period-referenced delay cell (`1/4` of a replica VCO/divider UI)** instead of an uncalibrated RC inverter chain.
- **Injection-locked quadrature generator / `PPF` quadrature error drifts by degrees over temperature:** passive `RC-PPF` shifts as `R*C` varies with temperature, and the injection-locked generator shifts as its free-running frequency drifts. Run **periodic background replica-MUX + chopped-ADC `QEC` tracking** (`1 ms` burst every `100 ms` costs `< 0.1 %` power).

## Testbench and measurements

Bench A — **SSPLL (`pss` at `f_ref`? NO: `N` is large — characterize VCO (`pss` at `f_vco`), `SSPD/SSCP` (`pss` at `f_ref` / beat), and phase-domain noise model) + Clock Spine (`pss` at `f_clk` + `pnoise`):**
| Metric | How |
|---|---|
| VCO + Buffer + Spine `RJ` | Spectre `pss` + `pnoise` (`timeaverage` / `pm` jitter mode) on each block → combine in `serdes_calc.py sspll` with CDR high-pass filter. |
| `SSPD` gain `K_sspd` & dead-zone PD dead zone | Sweep `REF`-to-`VCO` phase `-T_vco .. +T_vco`: plot average `I_out(dt)` → check linear slope at `0`, zero dead-zone PD current inside `+-t_DZ`, strong dead-zone PD current outside `+-t_DZ`. |
| Reference spur (`dBc` -> `fs`) | Beat-frequency / settled transient DFT on VCO output over `32 * T_ref` cycles (`spur -> DJ_pp ~= (T_vco / pi) * 10^(spur_dBc/20)`) |
| `DCC` & `QEC` accuracy | Measure `cross()` intervals of all `4` (`or 8`) phases at the final MUX/sampler pins (`max |dt_k - T_baud| = EOJ`) across `mc`. |

## Sanity ranges

- Claiming tens-of-fs SSPLL jitter while using a standard `-145 dBc/Hz` crystal/board reference at `100 MHz` (`N = 280 -> +49 dB -> -96 dBc/Hz` in-band, which integrates to **`> 250 fs` by itself.**) → **forgot `N^2` multiplication of `S_ref`.** (`serdes_calc.py sspll` catches this via `--ref-pn`).
- Clock distribution power exceeds `50 %` of total transceiver power at `224G` → distributing `56 GHz` half-rate CMOS clocks over `1 mm` wires instead of `14/28 GHz` resonant CML/peaked quarter/eighth-rate clocks.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Locks to wrong harmonic `(N +- 1)*f_ref` | dead-zone PD dead-zone `2 * t_DZ` vs `T_vco` | Shrink `t_DZ` to `0.25 * T_vco` (`lock-aid active outside +-90 deg of VCO!`) | — |
| High in-band plateau (`-102 dBc/Hz`) in SSPLL | dead-zone PD still pulsing slightly in lock, OR noisy `REF` slicer. | Widen `t_DZ` slightly (`check zero dead-zone PD current in lock!`) and steepen `REF` input buffer (`low-noise differential slicer`) | `1–2 mW` in REF buffer |
| `RJ` doubles from PLL output (`30 fs`) to TX output (`65 fs`) | Clock spine `|JTF(f)|` peaking & supply noise (`PSIJ`) | Add series/shunt peaking `L` (`flattens JTF & cuts stages`), put clock spine on dedicated high-PSRR FVF LDO | Inductor area |
| Alternating wide-narrow-wide-narrow `4-UI` eye pattern | `QEC` / `DCC` residual error on `CK_I / CK_Q` | Calibrate `DCC` (`0 vs 180`) first, then `QEC` (`0 vs 90`) using replica `4:1` MUX sensor right at the driver/ADC. | Calibration loop |

## Trade-offs

`SSPLL` eliminates `N^2` CP/divider noise (typically `10–20 dB` lower in-band phase noise), **at the cost of a mandatory parallel dead-zone PD frequency-acquisition path and strict VCO-to-sampler kickback isolation (`for low spurs`)**. Quarter/eighth-rate clocking slashes distribution `JTF` amplification and power, **transferring the burden to `< 0.4 deg` multi-phase `QEC` calibration**.

## Worked example

**Target:** `25 GHz` quarter-rate clock for a `100 GBd` PAM4 transceiver (`UI = 10 ps`) from a `200 MHz` low-noise XO (`L_ref = -162 dBc/Hz`, `N = 125`), `VCO L(1 MHz) = -112 dBc/Hz`, `4` distribution stages, `4 MHz` CDR weighting, `P_PLL = 15 mW`.
1. Run `python <skill>/scripts/serdes_calc.py sspll --fout 25e9 --fref 200e6 --fc 3e6 --vco-pn-1m -112 --csam 80f --vsw 0.8 --ref-pn -162 --buf-stages 4 --jtf-peak-db 0.8 --cdr-bw 4e6 --iq-err-deg 0.5 --power 15m`:
   - Classic divider CP-PLL would hit about `-100 dBc/Hz` in-band (about `200 fs rms`, too much for a 100 GBd PAM4 budget).
   - **`SSPLL`** (`C_sam = 80 fF`, `V_sw = 0.8 V`, `f_c = 3 MHz`) reaches about `-120 dBc/Hz` in-band (limited by the XO `N^2` floor) and about `34 fs rms` raw (`FoM` about `-258 dB`).
   - After `4` clock buffers (about `39.5 fs rms`) and the `4 MHz` CDR high-pass filter, untracked effective `RJ_eff` is about `35 fs rms`; a `0.5 deg` quadrature residual gives about `56 fs pk` `EOJ`, slightly above a 50 fs budget, so tighten `QEC` to `<= 0.4 deg`.
