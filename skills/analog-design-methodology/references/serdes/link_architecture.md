# SerDes link architecture and budgets (read first for any SerDes / DDR / UCIe block)

A SerDes block is never designed alone. Its specs come from four link budgets: **equalization, amplitude/noise (BER), jitter, timing**. Do the budgets first, then open the block card.

Transistor-level structure of a complete TX and RX lane (which device does what, how devices affect each other, what each code moves): `serdes-circuit-anatomy`. Use it together with the block card: this skill gives the numbers, that skill gives the wiring.

## Signal chain and block cards

```text
TX: data -> serializer (N:1 mux) -> FFE -> driver -> [T-coil + ESD] -> pad ====channel====
RX: pad -> [ESD + T-coil + termination] -> (AC coupling / Vref) -> CTLE -> VGA -> DFE summer -> slicers -> deserializer
Clock: reference -> PLL -> clock distribution -> (PI) -> sampling phases ; CDR closes the loop from slicer outputs to the PI
Power: bandgap -> current references -> LDOs for analog, clock and driver supplies
```

| Block | Card |
|---|---|
| Termination, ESD, T-coil, AC coupling, passive EQ | [references/serdes/rx_frontend_passive.md](rx_frontend_passive.md) |
| CTLE (tunable R/C, negative-C, inductive peaking, linearity) | [references/serdes/ctle.md](ctle.md) |
| VGA (gain control, linearity, offset) | [references/serdes/vga.md](vga.md) |
| DFE summer, tap partition (h1 vs h2..hN), half/quarter rate | [references/serdes/dfe_summer.md](dfe_summer.md) |
| Slicer sensitivity, noise, offset, BER | [references/serdes/slicer_ber.md](slicer_ber.md) |
| TX FFE and driver (SST / CML), serializer output | [references/serdes/tx_ffe_driver.md](tx_ffe_driver.md) |
| PLL (Kvco, Icp, R/C, Kp/Ki, jitter) | [references/serdes/pll.md](pll.md) |
| CDR loop (PD, Kp/Ki, latency, jitter tolerance) | [references/serdes/cdr.md](cdr.md) |
| Phase interpolator (uniform steps over codes and corners) | [references/serdes/phase_interpolator.md](phase_interpolator.md) |
| Clock distribution, duty cycle, multi-phase, datapath timing | [references/serdes/clocking_datapath_timing.md](clocking_datapath_timing.md) |
| Single-ended RX (DDR, UCIe): Vref, S2D, bias, Vref DAC | [references/serdes/single_ended_rx.md](single_ended_rx.md) |
| **112G/224G PAM4/PAM6 ADC-DSP RX: wideband AFE, time-interleaved SAR ADC, DSP equalization & sequence detection** | [references/serdes/adc_dsp_receiver.md](adc_dsp_receiver.md) |
| **Low-jitter clocking: sub-sampling PLL (SSPLL), quadrature QEC/DCC & JTF peaking** | [references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md) |
| **Fractional-N & low-jitter PLLs: XO and reference buffer, double-edge or reference sampling, DTC with background calibration & cascaded** | [references/serdes/fractional_pll_dtc_cascaded.md](fractional_pll_dtc_cascaded.md) |
| **MDLL, injection-locked clock multipliers (ILCM) & false-lock-free QDLL/DLL** | [references/serdes/mdll_ilcm_dll_clocking.md](mdll_ilcm_dll_clocking.md) |
| **Chiplet D2D (UCIe 1.0–3.0 / XSR), 4:1 mux-driver TX & linear-drive / co-packaged optics (LPO/CPO)** | [references/serdes/ucie_d2d_optical_lpo.md](ucie_d2d_optical_lpo.md) |
| **Joint SS-LMS adaptation, baud-rate CDR without dead zones & IEEE COM** | [references/serdes/adaptive_loops_com.md](adaptive_loops_com.md) |
| Current DACs with P/N outputs: DFE tap weights, dLev / eye-height (SS-LMS), offset trims | [references/blocks/current_dac.md](../blocks/current_dac.md) |
| Current references, mirrors, DC mismatch | [references/blocks/bias_current_reference.md](../blocks/bias_current_reference.md) |
| Bandgap, LDO | [references/blocks/bandgap.md](../blocks/bandgap.md), [references/blocks/ldo.md](../blocks/ldo.md) |
| Track-and-hold / sampling switch (ADC-based receivers, SAR front ends) | [references/blocks/sample_hold_switch.md](../blocks/sample_hold_switch.md) |
| How to resize any transistor; sensitivity matrix | [references/foundations/sizing_tuning_rules.md](../foundations/sizing_tuning_rules.md) |
| Measurement details (channel S-parameters, eye, ADC/slicer timing) | [references/verification/channel_and_ctle.md](../verification/channel_and_ctle.md), [references/verification/phy_converter_paths.md](../verification/phy_converter_paths.md) |

All commands below: `python <skill>/scripts/serdes_calc.py <cmd> -h`.

## Budget 1 — equalization partition

Input: channel insertion loss at Nyquist (`f_N = baud/2`; PAM4: baud = bit rate/2) and the pulse response.

| Loss at Nyquist | Typical partition |
|---|---|
| ≤ 10 dB | TX FFE 0–3.5 dB + CTLE ≤ 6 dB, no DFE (or 1 tap) |
| 10–20 dB | TX FFE 3.5–6 dB + CTLE 6–12 dB + DFE 1–3 taps |
| 20–35 dB | TX FFE 6–9 dB + CTLE 10–15 dB (often 2 stages + mid-band zero) + VGA + DFE 4–10+ taps |
| > 35 dB | ADC + digital FFE/DFE or `(1+αD)` reduced-state MLSD receiver (`serdes_calc.py mmse --cursors <h> --alpha 0.75`, `serdes_calc.py tiadc`, [references/serdes/adc_dsp_receiver.md](adc_dsp_receiver.md)) |

What each equalizer can and cannot do:

| Equalizer | Removes | Cost / limit |
|---|---|---|
| TX FFE | pre- and post-cursor ISI | lowers the low-frequency swing (peak is fixed): −6 dB boost = half the received LF amplitude |
| Passive EQ / T-coil | pad-capacitance bandwidth loss, reflections | attenuation (passive EQ), inductor area |
| CTLE | pre- and post-cursor ISI | amplifies noise and crosstalk at high frequency; linearity; boost limited by the load pole |
| VGA | nothing (sets amplitude) | noise, linearity, bandwidth |
| DFE | post-cursor ISI only, no noise amplification | feedback timing (h1 within 1 UI), error propagation, summer loading |

Rules: pre-cursor ISI must be handled by FFE pre-tap or CTLE (DFE cannot). Keep `h1/h0 ≤ 0.5–0.7` after linear EQ. Check the plan with cursors from the simulated pulse response:
`serdes_calc.py eye --cursors <h-1,h0,h1,...> --ffe <c-1,c0,c1> --dfe <N> --sigma <noise> --offset <residual>`.

## Budget 2 — amplitude and noise (BER)

At the slicer input: `Q = (inner eye height/2 − residual offset) / σ_total`, `BER = ½·erfc(Q/√2)`.

| Target BER | Q | Half-eye needed |
|---|---|---|
| 1e-12 | 7.03 | 7.03·σ + offset |
| 1e-15 | 7.94 | 7.94·σ + offset |
| 1e-6 (with FEC, PAM4) | 4.75 (NRZ) | PAM4: each of 3 eyes, factor 0.75 |

`σ_total² = σ_slicer² + σ_frontend²(CTLE, VGA, summer, integrated to their bandwidth) + σ_crosstalk² + (Vref noise for single-ended)²`. Deterministic terms (residual ISI, slicer hysteresis, DFE tap quantization) subtract from the eye linearly. Example: eye 40 mV, σ 2 mV, residual offset 3 mV → Q = 8.5; 1e-12 needs 34 mV → margin 5.9 mV (`serdes_calc.py ber --eye-h 40m --sigma 2m --offset 3m --ber 1e-12`).

Transient simulation cannot count 1e-12 errors (needs 3e12 bits). Method: deterministic eye from a PRBS transient (noise off) + σ from noise analysis → Q → BER.

## Budget 3 — jitter

`TJ(BER) = DJ_pp + 2·Q·RJ_rms` (14.07·RJ at 1e-12). RJ sources add as RSS, DJ sources add linearly.

| Source | Type | Owner |
|---|---|---|
| PLL/VCO phase noise, clock-buffer thermal noise | RJ | [references/serdes/pll.md](pll.md) |
| Supply-induced jitter of clock buffers and VCO | DJ (bounded) or RJ-like | LDO, [references/serdes/clocking_datapath_timing.md](clocking_datapath_timing.md) |
| Duty-cycle distortion, quadrature/phase-spacing error | DJ | DCC / phase correction |
| PI nonlinearity, CDR dither | DJ | [references/serdes/cdr.md](cdr.md) |
| Residual ISI (data-dependent jitter) | DJ | equalizers |

Example at 32 Gb/s (UI 31.25 ps): RJ 0.25/0.3/0.2 ps (TX PLL, RX PLL, buffers), DJ 3 + 2.5 + 1.5 ps → TJ = 13.2 ps = 0.42 UI → horizontal opening 0.58 UI (`serdes_calc.py tj --rj 0.25p,0.3p,0.2p --dj 3p,2.5p,1.5p --ui 31.25p`).

## Budget 4 — timing (rate architecture)

| Architecture | Clock frequency | Slicers per data path | Needs | Critical path |
|---|---|---|---|---|
| Full-rate | baud | 1 | clock buffers at the highest frequency | DFE h1: clk→Q + summer settle + setup ≤ 1 UI |
| Half-rate | baud/2, 2 phases (0°, 180°) | 2 (even/odd) | 50 % duty cycle (DCD makes even/odd eyes unequal) | h1 for the even slicer comes from the odd slicer: still 1 UI |
| Quarter-rate | baud/4, 4 phases (0/90/180/270°) | 4 | accurate 90° spacing, 25 % pulse or multi-phase mux | h1 from the previous phase: 1 UI; each slicer has 4 UI to regenerate and reset |

Edge samplers (2× oversampling CDR) double the slicer count; error samplers (baud-rate CDR, adaptation) add 1–2 per phase; loop-unrolled h1 doubles data slicers. Every slicer adds clock load and summer load. Lower-rate clocking saves clock power but multiplies offsets, phase-mismatch and area. Detailed budgets: [references/serdes/clocking_datapath_timing.md](clocking_datapath_timing.md).

## Differential signalling is the default (PCIe, DisplayPort / eDP, USB, SATA/SAS, Ethernet)

Every SerDes card assumes a **differential** link unless it says otherwise. Design rules that follow from that:

| Topic | What to design for |
|---|---|
| Impedance | 100 Ω differential (PCIe channels: 85 Ω nominal) = 50 Ω per side to a common-mode node. Differential **and** common-mode return loss are both specified |
| Common mode (CM) | AC coupling separates TX and RX CM. The RX input CM is whatever the RX termination CM voltage is: choose it for the first stage's input pair (NMOS pair: 0.6–0.8 × VDD; PMOS pair: near ground). TX CM follows the driver type (SST: VDD_drv/2) |
| CM of each analog stage | resistor-loaded stages: `CM = VDD − I·RD`, no CM feedback needed → bias I ∝ V_bg/R so the CM is PVT-stable. AC-coupled or high-gain stages need self-bias or CMFB |
| CM noise and CMRR | supply/ground noise and crosstalk arrive as CM; the first stage's CMRR (tail impedance) and the **matching of the two halves** (termination, pad C, T-coil, input pair) decide how much converts to differential. Budget CM-to-differential conversion as noise in Budget 2 |
| Intra-pair skew | P/N skew converts signal to CM and closes the eye: keep pad, T-coil, routing and driver P/N paths matched; total skew ≤ 0.05–0.1 UI including package and board |
| Offset | every stage's differential offset adds at the slicer and eats eye height 1:1 → offset DACs (VGA/summer and per slicer) |
| Even-order distortion | cancels only as far as the halves match → HD2 or duty-cycle distortion is the symptom of mismatch or CM problems |
| TX CM spec | AC common-mode voltage at the TX pins: from rise/fall asymmetry and P/N delay mismatch → balance pull-up/pull-down ([references/serdes/tx_ffe_driver.md](tx_ffe_driver.md)) |
| Link housekeeping | receiver detect, electrical-idle / squelch detect and low-frequency signalling use the termination and CM → keep the termination switchable and the CM defined in every power state |

### Orientation values for common differential standards

Take limits from the specification revision the project targets; these numbers only show the scale of the problem.

| Standard | Rate per lane | Coding / coupling | TX equalization | Reference RX equalization | Remarks |
|---|---|---|---|---|---|
| PCIe Gen1 / Gen2 | 2.5 / 5 GT/s | NRZ, 8b/10b, AC-coupled | de-emphasis −3.5 dB / −3.5 or −6 dB | none / CTLE | BER 1e-12; SSC down-spread 0.5 % |
| PCIe Gen3 / 4 / 5 | 8 / 16 / 32 GT/s | NRZ, 128b/130b, AC-coupled | 3-tap FFE presets P0–P10 (de-emphasis 0…−6 dB, preshoot 0…3.5 dB), set by link equalization training | CTLE + DFE with 1 / 2 / 3 taps | channel loss ≈ 22 / 28 / 36 dB at Nyquist; BER 1e-12 |
| PCIe Gen6 | 64 GT/s | PAM4, FEC, AC-coupled | FFE with two pre-cursor taps | CTLE + multi-tap DFE or ADC-based | ≈ 32 dB at 16 GHz; pre-FEC BER ≈ 1e-6; linearity (RLM) matters |
| DisplayPort / eDP (8b/10b link) | 1.62, 2.7, 5.4, 8.1 Gb/s (eDP adds intermediate rates) | NRZ, AC-coupled | 4 voltage-swing × 4 pre-emphasis levels (0 / 3.5 / 6 / 9.5 dB) chosen by link training | CTLE; DFE optional at 8.1 Gb/s | BER 1e-9; SSC 0.5 %; eDP: short panel channels → power and EMI dominate, low swing options |
| DisplayPort UHBR | 10 / 13.5 / 20 Gb/s | NRZ, 128b/132b | FFE presets | CTLE + DFE | long passive cables at 10 G |
| USB 3.x | 5 / 10 Gb/s per lane | NRZ, AC-coupled | de-emphasis; 3-tap at 10 G | CTLE (+ 1-tap DFE) | SSC; low-frequency periodic signalling |
| Ethernet (backplane / copper) | 10–25 Gb/s NRZ; 50–112 Gb/s PAM4 (802.3ck); 224 Gb/s PAM4 (802.3dj / CEI-224G) | DC or AC-coupled | 4–8 tap DAC-FFE / 4:1 mux-driver | wideband AFE + time-interleaved 6–7b SAR ADC + DSP FFE (+ optional `(1+αD)` MLSD) | KP4 / concatenated FEC; `COM ≥ 3 dB`; clock RJ of tens of fs |
| PCIe Gen7 | 128 GT/s (64 GBd PAM4) | PAM4, Flit/FEC, AC-coupled | Multi-tap FFE | Low-latency CTLE+DFE or ADC-DSP | ≈ 36 dB at 32 GHz; strict latency & power |
| UCIe 1.0 / 2.0 / 3.0 (Chiplet D2D) | 16 / 32 / 48–64 GT/s per wire | Single-ended NRZ, forwarded strobe | Low-swing N-over-N SST | Vref S2D + FEXT canceller (`C_xtc`), matched-delay deskew | Adv. pkg `< 0.5 pJ/b`, `> 10 Tb/s/mm`, raw BER `1e-15..1e-27` |
| Optical LPO / CPO (100G / 200G/λ) | 53 / 106 GBd PAM4 | Electro-optical linear drive (no module DSP) | Host FFE + 2–4 Vppd linear MZM/TFLN/MRM driver | Linear optical TIA (`THD ≤ −40 dB`) → host SerDes RX | Eliminates `6–8 pJ/b` retimer DSP; end-to-end RLM critical |

Consequences for the analog blocks: SSC (0.5 % = 5000 ppm) → the CDR needs the integral (Ki) path ([references/serdes/cdr.md](cdr.md)); link training → every equalizer needs a monotonic, wide enough code range; 1e-12 without FEC → Q ≥ 7; PAM4 → linear front end.

## Single-ended links (DDR, LPDDR, UCIe, HBM)

Less common in SerDes work but different in kind: the reference is a **Vref**, not the complementary signal, so Vref error/noise/bandwidth eat margin directly; supply and ground noise are not rejected unless Vref tracks the same rail; the input CM is fixed by the termination scheme (near VDDQ or near ground) and picks the input-pair type; clocking is forwarded (strobe) with per-bit deskew. Use [references/serdes/single_ended_rx.md](single_ended_rx.md).

## Linearity requirement by modulation

- NRZ: the chain before the DFE summer must be linear enough that ISI stays a linear sum (DFE subtracts a fixed tap). Rule: signal peak ≤ 1 dB compression point of each stage.
- PAM4: linear up to the slicers. Targets: RLM ≥ 0.95 (`serdes_calc.py rlm`), THD ≤ −30 to −35 dB at the maximum signal amplitude (`serdes_calc.py lin`).
- Check linearity at maximum input swing with minimum VGA/CTLE gain codes, and at high frequency (source degeneration is shorted by CS there).

## High-speed device defaults (override the general gm/ID table)

Signal-path devices in CTLE, VGA, summer, CML buffers, drivers: L = Lmin, gm/ID 6–12 (speed and linear range; Vov ≥ 150 mV for PAM4). Bias them with a current ∝ V_bandgap/R of the same resistor type as their loads, so `I·R` drops, swings and common-mode levels stay constant over process and temperature ([references/blocks/bias_current_reference.md](../blocks/bias_current_reference.md)).

## SerDes design order

1. Channel loss and pulse response → Budget 1 → peaking, tap count, FFE range.
2. Budget 2 → amplitude at each node, gain of CTLE/VGA/summer, noise and offset specs of each stage.
3. Budget 3 → PLL jitter, CDR bandwidth, clock-path specs.
4. Budget 4 → rate architecture, slicer count, loading of summer and clock.
5. Per block: open its card, follow stages S1–S9 of SKILL.md with the specs derived here; resize devices with the card's device-by-device tuning table.
6. Integration checks: CTLE+VGA+summer cascade bandwidth and linearity; closed-loop DFE eye with PRBS; CDR lock with the real PI; supply noise → jitter.
