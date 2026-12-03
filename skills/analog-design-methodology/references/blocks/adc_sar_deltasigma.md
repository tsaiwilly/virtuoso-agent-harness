# Data converters: SAR ADC and oversampling Delta-Sigma modulators

Devices: bootstrapped T/H switch `M_boot` ([references/blocks/sample_hold_switch.md](sample_hold_switch.md)), differential capacitive DAC (`CDAC`: binary, split-capacitor, or `B_T` thermometer MSB + `B_B` binary LSB unit caps `C_u`, bottom-plate switches `S_refp/S_refn/S_vcm`), dynamic/pre-amp comparator `CMP` ([references/blocks/comparator_strongarm.md](comparator_strongarm.md)), synchronous or asynchronous SAR logic, reference buffer; or for `Delta-Sigma` (`DSM`): loop-filter integrators (CT active-RC / Gm-C or DT switched-capacitor), quantizer, and feedback DAC with Dynamic Element Matching (`DEM` / `DWA`).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| `8–14 bits` (`ENOB 7.5–12.5`), `1 kS/s – 200 MS/s`, lowest energy per conversion (`Walden FoM 2–30 fJ/step`), digital-friendly scaling → **Charge-redistribution SAR ADC** | `ENOB >= 14–20 bits` at audio/sensor/IF bandwidths where `kT/C` and `0.1 %` cap matching limit Nyquist SAR → **Oversampling Delta-Sigma (`DSM`)** (`Schreier FoM > 172 dB`) |
| `> 12 bits` narrowband/sensor/audio or blocker-tolerant wireless RX with relaxed anti-aliasing filter → **CT or DT Delta-Sigma Modulator** (`OSR = 16–256`) | Multi-GS/s wideband (`>= 500 MS/s`, `6–10 bits` for SerDes DSP RX / radar) → **Time-interleaved SAR** or Flash/Pipelined-SAR |
| High-speed SAR (`>= 50 MS/s`) where external clock at `(B+2)*fs` is too power-hungry → **Asynchronous SAR** (internal self-timed comparator-done loop) | Ultra-low jitter deterministic bit timing with simple digital verification → **Synchronous SAR** |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| `SNDR` / `ENOB` | SAR: `48–78 dB` (`7.7–12.7 b`); DSM: `75–108 dB` | `ENOB = (SNDR - 1.76) / 6.02` (`analog_calc.py enob`) |
| `SFDR` | `60–95 dB` | Limited by T/H nonlinearity, CDAC MSB mismatch, or reference droop (`code-dependent`) |
| Static `DNL` / `INL` | `< +-0.5 LSB` / `< +-1.0 LSB` (at `3*sigma`) | Without calibration, MOM/MIM matching typically caps binary CDAC around `10–11 bits`; `>= 12 b` uses thermometer MSBs + foreground/background calibration |
| Reference settling error | `< 0.5 LSB` within each bit cycle `t_bit` (or absorbed by redundant bit cycles) | Unsettled MSB trial causes missing codes unless redundancy covers it. |
| Walden / Schreier FoM | SAR: `3–50 fJ/conv-step`; High-res DSM: `170–182 dB` | Check against the ADC regime: `<= 10 b` is matching/switching limited (Walden); `>= 12 b` is thermal-noise limited (`P ~ 4x` per extra bit, Schreier) |

## Key equations

- **Noise-power budget (`V_fs` differential pk-pk sine → `P_sig = V_fs^2 / 8`, `LSB = V_fs / 2^B`):**
  `sigma_tot^2 = LSB^2 / 12 + 2*kT / C_tot,side + sigma_cmp^2 + sigma_ref^2 + (2*pi*f_in * V_fs/(2*sqrt(2)) * t_j,rms)^2`.
  Notice differential top-plate sampling has **two** arrays → `v_n,ktc^2 = 2 * kT / C_tot,side`.
- **CDAC unit-capacitor matching (`sigma(dC/C) = k_C / sqrt(C_u[fF])` for pair difference → single unit `sigma_u = k_C / sqrt(2*C_u[fF])`):**
  - Pure binary `B`-bit worst major-carry (`011..1 -> 100..0`): `sigma(DNL_max) ~= sqrt(2^B - 1) * sigma_u`; `sigma(INL_max) ~= 0.5 * sqrt(2^B) * sigma_u`.
  - Segmented (`B_T` thermometer MSBs + `B_B` binary LSBs): `sigma(DNL_max) ~= sqrt(2^(B_B + 1) - 1) * sigma_u` (`2^(B_T/2)` reduction in DNL).
- **Switching energy & common-mode shift:**
  - `V_cm`-based / merged-capacitor switching (`MCS`): `87 %` lower switching energy than conventional trial-and-error, **constant comparator input common mode `V_cm`** (eliminating dynamic comparator `V_os(V_cm)` INL bow).
  - Monotonic (`set-and-down`) switching: simplest switches & fastest MSB cycle, **but comparator input common mode drops from `V_cm` toward `VSS` across bit trials** → shifts dynamic comparator `V_os` with code unless pre-amp isolates `V_cm`.
- **Bit-cycle settling & redundancy:** without redundancy, each bit needs `(B + 1)*ln(2) * tau_dac <= t_bit_settle`. Adding `1–2` sub-radix-2 / redundant caps (`weight_k` overlap `delta_C`) tolerates settling errors up to `+-delta_C` during fast early MSBs, requiring full accuracy only on the final cycles.
- **Delta-Sigma NTF, Lee OBG & CT-DSM ELD (`analog_calc.py dsm`):**
  Ideal in-band SQNR `~= 6.02*N_q + 1.76 - 5.17 + 10*(2*L + 1)*log10(OSR) - 20*L*log10(pi)` (clamped by Lee's rule `||H_inf|| <= 1.5` for 1-bit stability; optimal Chebyshev in-band zeros add `+3.5 / +8.0 / +13.0 dB` for `L = 2 / 3 / 4`). Multi-bit feedback DAC mismatch injects unshaped at the input → requires **DWA**. In Continuous-Time (`CT-DSM`), quantizer + DAC delay `tau_d` shifts loop poles toward instability unless compensated by a direct path **`k_0 = tau_d * f_s`** around the quantizer, and NRZ DAC clock jitter sets `SNR_jit` (`6 dB` better than RZ). **Noise-Shaping SAR (`NS-SAR`)** feeds the post-conversion CDAC residue into a passive/FIA FIR-IIR filter (`OSR = 4–16`), adding `2–3` extra ENOB without high-gain OTA power.

## Sizing procedure

1. **Run the converter budget first (`analog_calc.py sar` or `analog_calc.py dsm`, and diagnose output codes with `analog_calc.py adcdiag`):**
   ```text
   python <skill>/scripts/analog_calc.py sar --bits 10 --fs 50e6 --vfs 1.6 --differential --snr-loss-db 1.0 --thermo-bits 3 --kc-mismatch 0.01 --power 0.8m
   python <skill>/scripts/analog_calc.py dsm --order 3 --osr 64 --bits 1 --bw 20e3 --opt-zeros --ct --eld-ui 0.5 --jitter 2p
   python <skill>/scripts/analog_calc.py adcdiag adc_out.csv --fs 100e6
   ```
   (`adcdiag` performs IEEE-1241 4-parameter sine fitting, **Polar static-vs-dynamic harmonic phase decomposition** to separate CDAC mismatch from incomplete T&H/reference settling, and `--bit-cols` foreground radix calibration)
   Choose `C_u = max(C_u,ktc, C_u,matching, C_u,min_routing)` (never pick `C_u < 0.5–1 fF` without post-layout extraction: top-plate parasitic `C_par` attenuates input swing by `C_tot / (C_tot + C_par)` and bridge-cap parasitics ruin linearity).
2. **Choose CDAC topology:**
   - Avoid naive split-capacitor bridge arrays for `>= 10 bits` without calibration: the fractional bridge cap's bottom/top-plate parasitic directly skews the entire LSB subarray weight. Prefer **segmented `3–4` MSB thermometer + `6–8` binary LSB** with `V_cm`-based (`MCS`) switching.
   - Sample on **bottom plates** (or top-plate with `MCS` + bootstrapped switch and matched dummy switch) when `SFDR > 70 dB` is required so comparator input `C_gs(V)` nonlinearity does not distort the sampled input.
3. **Size the T/H switch** ([references/blocks/sample_hold_switch.md](sample_hold_switch.md)): `t_track = 0.2..0.3 / f_s`, `R_on * C_tot,side <= t_track / ((B + 2)*ln 2)` at `SS_cold` + `VDD_min`.
4. **Size the comparator** ([references/blocks/comparator_strongarm.md](comparator_strongarm.md)):
   - Input-referred thermal noise `sigma_v,cmp <= budget` from step 1 (`gm/ID = 16–20` on input pair, sufficient integration capacitance at pre-amp/diode node).
   - Regeneration `tau_reg = C_latch / gm_latch` small enough that metastability rate `P_meta = (T_0 / V_lsb) * exp(-t_lat / tau_reg) < 10^-12` at `SS_hot`.
   - Static offset `3*sigma_Vos` only shifts ADC DC offset (harmless in single-channel SAR, fatal in **time-interleaved** SAR where channel offset/gain/skew mismatch creates spurs at `k*fs/M` and `fs/M +- fin`).
5. **Size the reference buffer / decoupling:** peak charge drawn during MSB transitions is `Q_ref ~ C_tot * V_ref`. Either place on-chip decoupling `C_decap >= 2^B * C_u` (so single-conversion droop `< 0.5 LSB`) **or** size an active class-AB / source-follower reference buffer whose output impedance settles within `tau_ref` from step 1.

## Device-by-device tuning

| Block / Element | Bias / Type | Mainly sets | Size / Value ↑ | Side effect / other move | Stop when |
|---|---|---|---|---|---|
| `C_u` (CDAC unit cap) | passive MOM/MIM | `kT/C` SNR, `DNL`/`INL` matching, attenuation vs `C_par` | `SNR ↑`, `DNL/INL ↓` (`1/sqrt(C_u)`) | T/H `R_on` must shrink, ref power `↑ ∝ C_u`, `t_bit` DAC settling slows. | `C_u` exceeds both `kT/C` and `3*sigma` DNL needs |
| `M_boot` (input sampling switch) | voltage-overdriven | `THD` / `SFDR` at Nyquist `f_in` | `R_on ↓` → `HD3 ↓`, faster track | charge injection / clock feedthrough ↑, `C_db` nonlinear cap ↑ | `SFDR >= target + 6 dB` at `f_in ~= f_s/2` |
| `S_dac` (bottom-plate ref switches) | CMOS / N/P switches | `tau_dac = R_sw * C_bit` bit settling | faster MSB settling, fewer missing codes | switch driver dynamic power ↑ | `tau_dac <= 0.4 * tau_ref_budget` |
| `CMP` input pair (`M1/M2`) | dynamic / tail-pulsed | comparator thermal noise `sigma_cmp` & kickback | noise ↓ (`1/sqrt(C_int)` / larger `gm/ID`) | kickback onto CDAC top plate ↑. Add neutralization or pre-amp shield | `sigma_cmp <= 0.5 * LSB/sqrt(12)` |
| `CMP` latch (`M3–M6`) | regenerative | `tau_reg` (conversion speed & metastability) | `tau_reg ↓` until self-loaded | latch dynamic power ↑ | `t_cmp < 0.35 * t_bit` at `SS_hot` |
| `DSM` Stage-1 integrator (`OTA1`, `C_s1`/`R_1`) | closed-loop | **90 % of DSM thermal noise, 1/f noise & HD3.** | `C_s1 ↑` (DT) or `1/R_1 ↑` (CT) → noise ↓ (`6 dB` per `4x` power) | Stage-1 OTA current ↑ `4x`; Stages 2..L are noise-shaped — **scale down** Stages 2..L by `3–8x`. | Stage-1 noise = `70 %` of total noise budget |

**Tuning order**
1. Verify T/H alone (`coherent sine` sampled onto `C_tot`: check `SFDR >= target + 6 dB` before blaming CDAC/comparator).
2. Verify ideal-switch CDAC + real comparator + SAR logic withnoiseless transient (`SNDR ~= 6.02*B + 1.5 dB` proves bit weights, polarity, and timing).
3. Add real reference impedance / buffer and verify MSB transition settling at `SS_hot` (`no missing codes` near mid-scale `100..0` and quarter-scale).
4. Enable transient noise (`tran noise` on comparator/T/H, or separate `kT/C` + comparator pnoise) and `mc` cap/switch mismatch (`spec_check.py yield`).
5. Right-size LSB switches and DSM back-end stages (`Stages 2..L`) to save power.

**Recipes**
- **`HD2` / `INL` bow in monotonic SAR:** dynamic comparator `V_os` shifts by `5–15 mV` as input common mode drops from `VDD/2` to `0`. Switch to **`V_cm`-based (`MCS`) switching**, or insert a constant-current dynamic pre-amplifier ahead of the latch.
- **Wide code gap / missing codes at `511 -> 512` despite good cap matching:** MSB reference bounce or incomplete DAC settling during cycle 1. Add **one redundant cycle** near bit `B-2` (`sub-radix` or extra `4–8 LSB` cap), or lower reference source inductance/resistance.
- **CT-DSM loses `12 dB` SNDR with clock jitter:** NRZ feedback DAC edge jitter integrates directly into `Stage 1`. Switch feedback DAC to switched-capacitor-resistor (`SCR`) / FIR feedback DAC, or tighten PLL `RJ_rms`.

## Testbench and measurements

Bench A — **Coherent FFT dynamic bench** (`f_in = (J / N_fft) * f_s` with `J` odd prime, `N_fft = 64..512`, discard startup cycles, sample **only** after `output_valid` strobe):
| Metric | How |
|---|---|
| `SNDR`, `SFDR`, `THD`, `ENOB` | Coherent rectangular-window FFT on integer codes (`J` coprime to `N_fft`; Hann window only if non-coherent). `ENOB = (SNDR - 1.76)/6.02` (`analog_calc.py enob`). |
| `DNL`, `INL` | Slow ramp or histogram sine test (or static binary-search servo per code transition) → export `code,transition_v` → `analog_calc.py dnl codes.csv` |
| Comparator noise & offset | Overdrive sweep + transient noise `P(Q=1 | V_in)` Gaussian CDF fit (`sigma_cmp` = `84 % - 50 %` width), [references/verification/sampled_measurements.md](../verification/sampled_measurements.md) |
| FoM (`Walden` / `Schreier`) | Include **T/H + CDAC + comparator + SAR logic + on-chip ref buffer** power → `analog_calc.py fom walden` or `analog_calc.py fom schreier` |

## Sanity ranges

- FFT shows a huge `1/f`-like skirt across all bins → `f_in` was **not coherent** with `N_fft` (spectral leakage), or startup transient cycles were included in the FFT window.
- `SNDR` stops at `~ 6.02 * (B - 2)` with clean harmonics absent and ragged code errors → **bit-timing race** (SAR logic flips next DAC bit *before* comparator latch resolves, or latches wrong clock edge) or **inverted MSB polarity**.
- Gain `< 0.85 * V_fs` at CDAC top plate → large top-plate routing/comparator `C_par` attenuating `C_tot / (C_tot + C_par)` (normal `0.88–0.95` is fine if `V_ref` or input range accounts for it; just don't confuse attenuation with distortion).

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| `HD3` rises sharply above `f_in = 0.2 * f_s` | T/H switch `V_GS` constancy & bulk effect | Use bootstrapped NMOS switch ([references/blocks/sample_hold_switch.md](sample_hold_switch.md)); widen `M_boot` | `C_clock` ↑ |
| Spurs / missing codes at `1/4, 1/2, 3/4` full scale | Reference voltage waveform during MSB trials & kickback | Increase `C_decap` / ref buffer `gm`, or add 1 redundant SAR cycle | Area or 1 extra clock |
| Noise floor `4–6 dB` worse than `kT/C` | Comparator thermal noise (`sigma_cmp` dominates) | Increase comparator integration time/cap or input-pair `gm/ID` & `I_tail` | Energy/decision ↑ |
| Asynchronous SAR hangs at zero differential input | Metastability timeout missing when `V_in = 0`. | Add max-delay watchdog forcing a valid `0/1` before next sample edge | Few logic gates |
| Multi-bit DSM harmonic spurs (`HD2/HD3`) | Feedback unit-DAC mismatch (`unshaped`) | Enable Data-Weighted Averaging (`DWA`) rotation on thermometer DAC | Digital pointer logic |

## Trade-offs

Doubling `C_u` cuts `kT/C` voltage noise by `3 dB` and `DNL` by `sqrt(2)`, **at `2x` CDAC switching & reference energy and `2x` T/H switch conductance**. Thermometer segmentation fixes `DNL` and monotonicity at zero `C_u` penalty, **at routing complexity (`<= 3–4` MSBs practical)**. Redundant SAR cycles relax reference settling `5–10x` for only `~10 %` extra bit-clock speed.

## Worked example

**Target:** `10-bit`, `50 MS/s`, `1.6 V` differential pk-pk (`+-0.8 V`) SAR ADC, `< 1.0 dB` thermal/comparator SNR loss, `3*sigma DNL < 0.5 LSB`, MOM `k_C = 0.01` (`1 %*sqrt(fF)`), `3` thermometer MSBs + `7` binary LSBs, `P_target = 0.8 mW`.
1. Run `python <skill>/scripts/analog_calc.py sar --bits 10 --fs 50e6 --vfs 1.6 --differential --snr-loss-db 1.0 --thermo-bits 3 --kc-mismatch 0.01 --power 0.8m`:
   - `LSB = 1.562 mV`, quantization noise `451 uV rms` (`61.96 dB` ideal SNR).
   - Allowed `kT/C <= 162 uV rms`, `comparator+ref <= 162 uV rms` → `C_tot,side >= 316 fF` (`C_u,ktc >= 0.309 fF`).
   - Matching (`7` binary LSBs, `3*sigma < 0.5 LSB`): `sigma(C_u)/C_u <= 1.47 %` → `C_u,match >= 0.23 fF`; practical layout routing floor picks **`C_u = 1.0 fF`** (`C_tot = 1.024 pF` per side → plenty of `kT/C` and matching margin).
   - Bit cycle `t_bit = 1.25 ns` (`25 %` track = `5 ns`), `tau_ref <= 82 ps`, aperture jitter at Nyquist `<= 1.59 ps rms`, estimated `FoM_W = 19.1 fJ/step`, `FoM_S = 165.9 dB`.
