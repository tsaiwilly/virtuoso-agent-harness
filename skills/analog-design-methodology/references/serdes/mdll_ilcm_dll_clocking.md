# Block card: MDLL, injection-locked clock multipliers (ILCM) and false-lock-free DLLs

Devices: **multiplying delay-locked loop (`MDLL`)**: `N`-stage muxed ring VCO in which a clean `CK_REF` edge **replaces** every `N`-th VCO edge (`beta = 1.0`), gating logic and an offset-free frequency-tracking loop (`FTL`); **sub-harmonic injection-locked clock multiplier (`ILCM`)**: ring VCO with pulse injection, or LC VCO with a tank-shorting injector (`0.25 <= beta <= 0.85`), plus a background `FTL` (offset-cancelled period comparator); **multi-phase / quadrature DLL (`QDLL` / `DLL`)**: `M`-stage `VCDL / DCDL` (no cycle-to-cycle jitter accumulation) + `PD/CP` + start-up false-lock protection, optionally followed by an injection-locked ring for 8 phases. Classic CP-PLL: [references/serdes/pll.md](pll.md); SSPLL: [references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| **Inductorless, compact clock multiplier** needing sub-ps (about 100 fs class) RMS jitter from a clean crystal (a ring PLL with `f_c <= f_ref/10` leaves most ring VCO noise unsuppressed) → **ring `MDLL` or pulse-injection `ILCM` (`f_inj ~ f_ref / 4`)** | Input reference clock is dirty (recovered CDR clock or jittery board clock) → narrowband LC jitter-cleaner PLL (an `MDLL/ILCM` passes input reference jitter `x N^2` wide open up to `f_ref/4`) |
| Lowest-power integer LC clock multiplier at high `N` (`60..128`) → **LC sub-harmonic `ILCM`**, optionally with a sub-sampling PLL that sets the VCO frequency | Fractional-N synthesis with a tight near-integer spur spec and wide frequency agility → DTC-based fractional-N LC PLL ([references/serdes/fractional_pll_dtc_cascaded.md](fractional_pll_dtc_cascaded.md)) |
| Generating **`4` or `8` accurate multi-phase clocks** from an existing clean `f_clk`, without VCO phase-noise accumulation → **`QDLL` (quadrature DLL) or a `QDLL`-tuned multi-phase injection-locked ring** | Frequency multiplication (`f_out = N * f_in`, `N > 1`) is needed → `PLL` or `MDLL/ILCM` (a plain `DLL` only delays `1 * f_in`, never multiplies frequency unless edge-combined) |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| Effective VCO noise-suppression BW `f_inj` | **`f_ref / 6` to `f_ref / 3.2`** (`beta ≈ 0.7–1`, from the `f_inj` equation below) | Several times wider than the `f_ref / 10` Gardner stability ceiling of a feedback PLL: suppresses ring VCO `1/f³` and thermal noise. |
| Ring `MDLL / ILCM` RMS jitter & area | about 100 fs class (tens to a few hundred fs) in a small fraction of an LC PLL's area | Spurs are set by `FTL` accuracy (next rows); estimate both with `serdes_calc.py ilcm`. |
| LC `ILCM` RMS jitter & power | lower jitter than a ring multiplier at a few mW | Report jitter including the reference spur (`FoM_J+spur`). |
| Reference spur vs `FTL` error `|df / f_0|` | **`Spur (dBc) ~= 20 * log10(c_inj * N * |df_free / f_0|)`** | At `N = 100`, a `0.1 %` (`1000 ppm`) free-running VCO error gives a `-20 dBc` reference spur: hold `|df / f_0|` to tens of ppm or less. |
| `DLL` phase accuracy & false-lock window | ≤ `1 %` UI after calibration (`QDLL`); **unconditional lock ONLY if `0.5 * T_clk < T_VCDL(init) < 1.5 * T_clk`.** | Without a start-up reset / harmonic detector, a wide-range `DLL` **will false-lock to `2 * T_clk` or rail at `T_min`.** |

## Key equations

- **Discrete-time `MDLL / ILCM` noise transfer:**
  Every `T_ref`, the injector scales the accumulated VCO phase error by `(1 - beta)` (`0 < beta <= 1`; `beta = 1` for ideal `MDLL` edge replacement) and injects `beta * N * phi_ref`:
  - **VCO high-pass suppression (`f < f_ref / 2`):**
    **`|H_VCO(f)|^2 = 4 * sin^2(pi * f / f_ref) / (1 + (1 - beta)^2 - 2*(1 - beta)*cos(2*pi*f / f_ref))`**,
    giving a `-3 dB` suppression bandwidth **`f_inj ~= (f_ref / (2*pi)) * beta / (1 - 0.5 * beta)`** (`= 0.318 * f_ref` at `beta = 1`). Because the phase is reset in the time domain rather than integrated through a 2-pole loop filter, **`beta = 1` is unconditionally stable with no jitter peaking.**
- **Main `MDLL / ILCM` limit: free-running frequency error → sawtooth reference spur:**
  Suppose the `FTL` leaves a small free-running VCO frequency error `df_free = f_free - N * f_ref`. Over `(N - 1)` un-injected cycles, VCO timing drifts linearly by **`dt_drift = T_ref * (df_free / f_0)`**; on the `N`-th cycle, the reference edge snaps the phase back by `dt_drift`.
  - This periodic sawtooth phase jump at `f_ref` creates an output reference spur:
    **`Spur_ref (dBc) ~= 20 * log10( c_inj * N * |df_free / f_0| )`** (`c_inj = 1` for a single narrow pulse; `c_inj ~= 0.35` when the injection is shaped to cancel part of the phase step, `--comp-inj`).
  - **Lock limit:** if `|df_free / f_0| >= beta / (pi * N)`, injection **loses lock completely (cycle slipping)**.
- **Why an LC `ILCM` needs an energy-restoring injection:**
  In a square-wave ring `MDLL`, edge replacement barely changes the amplitude. In a **sinusoidal LC VCO**, hard-shorting the tank (`beta -> 1`) collapses `V_tank -> 0`; the slow ring-back over several cycles converts AM to PM and shows up as a large reference spur. Short the tank only briefly at the zero crossing (`beta -> 1` jitter reset), then restore the tank energy with a calibrated complementary step within about half a VCO period.
- **`DLL` first-order stability & false-lock physics:**
  A `DLL` controls **delay `t_D = K_VCDL * V_ctrl` (s/V)** rather than frequency (no `1/s` VCO pole): `L_DLL(s) = I_cp * K_VCDL * f_clk / (s * C_loop)` — **pure first order (`PM = 90°`, `C_loop = 1–5 pF`, no jitter accumulation)**.
  *Trap:* the `PD` is periodic mod `T_clk`. Starting at `1.7 * T_clk` harmonic-locks to **`2 * T_clk`** (`90°` taps become `180°`); starting `< 0.5 * T_clk` rails `V_ctrl` at `T_min`.

## Sizing procedure

1. **Run `serdes_calc.py ilcm` to size `beta`, `f_inj`, suppressed ring/LC jitter, `FTL` accuracy, `DLL` false-lock window, and spine `PSIJ`:**
   ```text
   python <skill>/scripts/serdes_calc.py ilcm --fout 10e9 --fref 80e6 --beta 0.85 --ftl-err-ppm 20 --comp-inj --vco-pn-1m -96 --power 4.5m --dll-stages 8 --td-min 10p --td-max 22p --spine-delay 80p --vdd-ripple 15m --psij-cancel-db 15
   ```
2. **Design an offset-free background frequency-tracking loop (`FTL`, residual of tens of ppm or less):**
   - **Never** rely on a mismatched replica VCO alone (`1 %` device mismatch = `10,000 ppm`, far outside the lock range `beta / (pi * N)` of a few thousand ppm → loss of lock).
   - Common offset-free background `FTL` options (pick one):
     1. **Period comparator:** compare the `(N - 1)`-th VCO edge just before injection with the reference edge using a bang-bang PD whose own offset is cancelled by chopping or auto-zeroing.
     2. **Pulse-shape control:** combine a narrow injection pulse (high `beta`) with an opposite-sign wider pulse that cancels part of the phase step, plus a loop that holds the pulse width over PVT.
     3. **Sub-sampling frequency loop:** a sub-sampling PLL holds the VCO frequency, and the same kind of sampling detector aligns the injection pulse with the VCO zero crossing so no static phase step remains.
3. **Design the `MDLL` edge-replacement mux timing (gating window):**
   - In a ring `MDLL`, the `SEL` signal that switches the ring mux from VCO feedback to `CK_REF` **must change inside the flat high or low half-period (`+-0.25 * T_VCO` margin) BEFORE the edge arrives**. Use a synchronous `÷N` counter retimed on the **opposite VCO phase (`180°`)**, with window centering, so `SEL` never glitches at the fast-cold or slow-hot corner.
4. **Design a false-lock-free `DLL` / `QDLL` (`4` or `8` phases):**
   - Size `N_st` delay cells (`4` differential cells for `8` phases at `45°`) so `N_st * t_d,min(FF_cold) <= 0.75 * T_clk` and `N_st * t_d,max(SS_hot) >= 1.30 * T_clk`.
   - **Start-up / harmonic-lock protection (required):** (a) on `RST`, preset `V_ctrl` so `T_VCDL = T_min` (below `1.0 * T_clk`, so it cannot lock to `2 * T_clk`); (b) keep the PFD disabled until the first clean `CK_IN` rising edge has propagated, then enable it on that first delayed edge (locks uniquely to `1.000 * T_clk`); (c) add a 2-FF digital window monitor checking `0.65 * T_clk < T_VCDL < 1.35 * T_clk` during operation (re-triggers the preset after a sudden frequency change).

## Device-by-device tuning

| Device / Loop | Role | Stronger / Larger | Side effect / other move | Stop when |
|---|---|---|---|---|
| Injection transistor `W_inj` & pulse width `t_pw` (`ILCM`) | sets `beta` (`0.3 .. 0.9`) & `f_inj` | wider `f_inj` → **more ring/LC VCO jitter suppression** | too wide (`t_pw > 0.5 * T_VCO`) shorts the opposite swing & **raises the AM-to-PM spur.** Keep `t_pw` around a third of `T_VCO`. | `beta ~= 0.6–0.85` across PVT (adaptive `t_pw`) |
| `FTL` comparator / sub-sampling PD offset cancellation (chopped / auto-zeroed) | sets the steady `|df_free / f_0|` → **directly sets the `f_ref` spur.** | smaller residual offset → lower spur | at `f_ref = 100 MHz`, `1 ps` of uncalibrated comparator offset looks like a `100 ppm` error (about `-40 dBc` at `N = 100`) | `Spur_ref <= -60 dBc` in MC mismatch |
| `FTL` digital integral gain `Ki_FTL` | tracks VCO temperature drift (`MHz/°C`) | tracks fast thermal transients | if `f_BW,FTL > f_ref / 100`, the `FTL` dithers `V_ctrl` and adds low-frequency RJ. Keep `f_BW,FTL ~ 10–100 kHz`. | no spur drift under a fast temperature ramp |
| `QDLL` delay-cell dummy loads & buffer symmetry | sets `45°` / `90°` multi-phase spacing accuracy | matched fan-out (`tap 0 == tap 1..7`, **including the `PD` load on dummy taps**) | loading only tap `0` and tap `N` with `PD` input capacitance skews those two taps by a few degrees | worst-case phase error ≤ `1 %` UI |
| `DLL` charge pump UP/DN match (at the locked `V_ctrl`) | sets the static phase error `dt_stat = T_clk * (dI_cp / I_cp) * (t_rst / T_clk)` | — | appears directly as a `0°/360°` boundary step in an 8-phase `QDLL`; use a replica-servoed `CP` (`pfd_charge_pump_anatomy.md`). | `0°->360°` boundary error `<= 0.4°` |

**Tuning order**
1. Sweep the **open-loop injection phase-reset curve `Delta_phi_out(Delta_phi_in)`** in Spectre `tran` (inject a single reference pulse across `0..360°` of the VCO cycle): measure the actual **`beta = 1 - d(phi_after)/d(phi_before)`** around the zero crossing (do NOT guess `beta`) and tune `W_inj` + `t_pw` until `beta = 0.65..0.90` with `< 3 %` amplitude perturbation after `1 * T_VCO`.
2. Inject an intentional `+500 ppm` VCO offset with the `FTL` frozen in `tran` (`FFT` of VCO zero crossings over `64 * T_ref`): verify the spur matches `20*log10(c_inj * N * df/f_0)`, then turn ON the offset-cancelled `FTL` with a deliberate `+5 mV` comparator offset (`MC`) and confirm `Spur_ref` drops below **`-60 dBc`**.
3. For `DLL / QDLL`, test start-up from **both rails (`V_ctrl(0) = 0 V` and `V_ctrl(0) = VDD`)** at `FF_cold` (`f_max`) and `SS_hot` (`f_min`) — confirm the reset sequence forces `1.000 * T_clk` lock every time.

**Recipes**
- **Ring `ILCM` RJ looks fine with spurs omitted, but the total jitter is several times higher:** a reference spur from `FTL` comparator offset dominates the total jitter (`FoM_J+spur` trap). Use a single-path offset-cancelled `FTL` that senses the main VCO's `(N-1)`-th vs `N`-th period.
- **`MDLL` locks at room temperature, then cycle-slips hot:** the `÷N` `SEL` mux edge drifted into the VCO transition (setup/hold fail inside the ring). Re-center `SEL` on the opposite `180°` ring phase.
- **`8`-phase `DLL` has small errors on phases `1..7` and a large jump at `7 -> 0`:** either taps `1..7` lack dummy `PFD` input loads, or the `DLL` harmonic-locked to `2 * T_clk`. Add identical dummy `PFD` gates on every tap and verify `t(tap_8) - t(tap_0) == 1.000 * T_clk`.

## Testbench and measurements

Bench A — **Spectre `pss` + `pnoise` (driven periodic steady state at `f_ref`) + `MC` mismatch spur check:**
| Metric | How |
|---|---:|
| Driven `ILCM / MDLL` PN & `RJ_rms` | **Driven `pss` with fundamental `= f_ref` (`maxacfreq >= 5 * f_out`, `nharm >= 3 * N`)** + `pnoise`. (*Note: an injection-locked VCO is a **driven** periodic circuit at `f_ref`, NOT an autonomous oscillator.*) |
| Reference spur `Spur_ref` (incl. `MC`) | `pss` spectrum sidebands at `N * f_ref +- f_ref` (`dBc` vs carrier at `N * f_ref`) across `MC` mismatch of `FTL` comparator + injector switches. |
| `QDLL` multi-phase DNL/INL & false lock | `tran` startup from rail extremes across PVT → `cross()` of all `8` phases → `analog_calc.py dnl` |

## Sanity ranges

- Running **autonomous** oscillator `pss` on an `MDLL / ILCM` while `CK_REF` is pulsing → convergence failure or meaningless numbers. Because `CK_REF` locks the period to `T_ref`, **always run driven `pss` at fundamental `f_ref`**.
- Reporting `ILCM` jitter with `omit spurs` enabled while `Spur_ref` is around `-35 dBc` → hides hundreds of fs of deterministic timing bounce seen by every SerDes/ADC sampler. Always report **both `RJ_rms` and `RJ+spur` (`serdes_calc.py ilcm`)**.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Ring `ILCM` close-in PN (`< 1 MHz`) several dB above `N^2 * L_ref` | `beta` too weak (pulse width shrunk at `SS_hot`) | Enable an adaptive pulse-width tracker (`beta >= 0.7`) | Few gates |
| LC `ILCM` has a large spur despite near-zero `FTL` error | Tank amplitude collapses during the reset (AM-to-PM ring-back) | Add a **restore (charge-recovery) pulse** right after the short | 2 recovery switches + DAC |
| `DLL` control voltage sticks at `VDD` or `0 V` on power-up | `T_VCDL(init)` started `< 0.5 * T_clk` or `> 1.5 * T_clk` | Add the start-up `T_min` preset + first-edge PFD release | a few tens of standard cells |
| `MDLL` output has bimodal even/odd period jitter at `f_out` | Injection pulse asymmetric on differential ring nodes | Use a fully symmetric complementary differential injector (transmission gates or an H-bridge) | Balanced routing |

## Trade-offs

**Ring `MDLL / ILCM`** can approach LC-class jitter in a much smaller area, by giving up input-jitter filtering (it needs a clean crystal) and by requiring an offset-free background `FTL` (tens of ppm) to keep spurs low. **`QDLL`** gives **no accumulated VCO jitter and `90°` loop phase margin** for multi-phase generation, at the cost of a `1x` frequency ratio (no multiplication) and mandatory start-up false-lock protection.

## Worked example

**Target:** inductorless `10 GHz` pulse-injection ring `ILCM` with partial phase-step cancellation (`--comp-inj`) from an `80 MHz` crystal (`N = 125`), free-running 4-stage ring VCO `L(1 MHz) = -96 dBc/Hz`, `beta = 0.85`, offset-cancelled `FTL` residual error `= 20 ppm`, `P = 4.5 mW`, driving an `8`-stage `QDLL` (`t_d = 10..22 ps/stage`) and an `80 ps` clock spine (`15 mVpp` supply ripple, `15 dB` feedforward `PSIJ` cancellation).
1. Run `python <skill>/scripts/serdes_calc.py ilcm --fout 10e9 --fref 80e6 --beta 0.85 --ftl-err-ppm 20 --comp-inj --vco-pn-1m -96 --power 4.5m --dll-stages 8 --td-min 10p --td-max 22p --spine-delay 80p --vdd-ripple 15m --psij-cancel-db 15`:
   - Effective VCO suppression corner `18.82 MHz` (`f_ref / 4.3`, about `2x` wider than a `10 MHz` PLL), suppressed VCO jitter `171.7 fs`, reference jitter `76.6 fs`, total `RJ = 188 fs rms` (vs `> 1 ps` in a `5 MHz` ring PLL).
   - With `20 ppm` `FTL` accuracy: `Spur_ref = -61.2 dBc` (`RJ+spur = 189 fs rms`, `FoM_J+spur = -247.9 dB`); holding `-60 dBc` needs `|df_free / f_0| <= 22.9 ppm`.
   - `QDLL` total delay `[80 ps, 176 ps]` covers `T_clk = 100 ps`, but the range crosses the `[50 ps, 150 ps]` harmonic-safe window edge, so the start-up reset and harmonic-lock detector are mandatory; feedforward `PSIJ` cancellation shrinks spine jitter from `2.18 ps pp` to `388 fs pp`.
