# Clock distribution, multi-phase clocks and datapath timing (SerDes)

Use this file to budget clock-path jitter and to close timing of the DFE loops, the RX deserializer and the TX serializer. Transistor-level setup/hold extraction: [references/verification/timing_bench.md](../verification/timing_bench.md). STA-style checks: [references/verification/power_and_timing.md](../verification/power_and_timing.md).

## UI reference

| Rate | Baud | UI | Half-rate clock | Quarter-rate clock |
|---|---|---|---|---|
| 10 Gb/s NRZ | 10 G | 100 ps | 5 GHz | 2.5 GHz |
| 16 Gb/s NRZ | 16 G | 62.5 ps | 8 GHz | 4 GHz |
| 32 Gb/s NRZ | 32 G | 31.25 ps | 16 GHz | 8 GHz |
| 56 Gb/s PAM4 | 28 G | 35.7 ps | 14 GHz | 7 GHz |
| 112 Gb/s PAM4 | 56 G | 17.9 ps | 28 GHz | 14 GHz |
| 224 Gb/s PAM4 | 112 G | 8.93 ps | 56 GHz | 28 GHz |

## Clock distribution

| Choice | Use it when | Watch |
|---|---|---|
| CMOS inverters | ≤ ~10–16 GHz in advanced nodes, short routes; lowest power at low rates | supply-induced jitter (PSIJ), duty-cycle distortion accumulates, power ∝ C·V²·f |
| CML buffers | long routes, highest frequencies, need supply rejection | static power, limited swing → CML-to-CMOS converter adds DCD |
| Resonant (LC) clock spine, standing- or traveling-wave | highest-rate multi-lane distribution (112G/224G PAM4 class) where the added jitter must stay in the tens of fs and jitter peaking must be avoided | narrowband (tune the spine capacitor bank with the PLL band); check the amplitude uniformity across tap positions |
| Local multi-phase generator (quadrature DLL or injection-locked ring) | 4 or 8 phases at the lane from a clean single-phase global clock; phase accuracy set by calibration ([references/serdes/mdll_ilcm_dll_clocking.md](mdll_ilcm_dll_clocking.md)) | needs a false-lock-safe start-up (initial delay between 0.5·T and 1.5·T) and identical dummy PD loads on all taps |

Rules:
1. **Supply-induced jitter (PSIJ) and feedforward cancellation:** CMOS delay sensitivity ≈ `Δt/t ≈ ΔVDD/(VDD − VT)`. Jitter = insertion delay × sensitivity × supply noise (`serdes_calc.py ilcm --fout 14e9 --spine-delay 80p --vdd-ripple 15m --psij-cancel-db 15`). Example: 80 ps of buffers, `VDD − VT = 0.55 V`, 15 mVpp supply noise → `2.18 ps pp` (`0.24 UI` at 224G PAM4: far too much). A regulator's PSRR falls off above its loop bandwidth (often tens of MHz), so pair a regulated clock supply and local decap with feedforward cancellation: high-pass sense `ΔVDD(t)` through `C_sense` into a small varactor or current-starved bias control on the clock buffer whose delay slope `+∂t_d/∂V_ff` matches `−∂t_d/∂VDD`. Budget on the order of 10 dB of PSIJ reduction in the band where the regulator no longer helps, and check the residual with `--psij-cancel-db`.
2. Keep fan-out ≤ 2–3 and edges fast (rise ≤ 0.2 × period): slow edges convert amplitude noise to jitter (`σ_t = v_n/slew`) and bandwidth-limited stages amplify jitter.
3. Match the delay of clock and data up to the sampling point when the clock is forwarded (DDR/UCIe): uncorrelated jitter fraction at frequency f for a path mismatch τ is `2·sin(π·f·τ)`.
4. AC-couple and self-bias (resistor-feedback inverter) when crossing from CML to CMOS or between supply domains; then correct duty cycle.

## Duty cycle and phase spacing

| Architecture | Error | Effect on the eye |
|---|---|---|
| Half-rate (2 phases) | duty-cycle error δ (fraction of the clock period) | even/odd UI differ: eye width loss = 2·δ UI (1 % duty error = 0.02 UI) |
| Quarter-rate (4 phases) | phase spacing error Δφ (degrees of the clock period) | timing error = Δφ/90 UI (1° = 0.011 UI) on that phase's eye |
| I/Q for PI and edge sampling | quadrature error | PI nonlinearity (DJ), edge samples off the crossing → CDR phase offset |

Budget ≤ 1–2 % UI for each after correction. Correction loops: duty-cycle corrector (sense = low-pass filtered clock vs its complement; adjust = edge delay or threshold skew), quadrature error corrector (phase detector between I and Q; adjust = delay trims). Measure after the last buffer, at the slicer/mux clock pins, with extracted routing.

## Device-level tuning of clock circuits

| Circuit / device | Mainly sets | Larger / stronger | Side effect | Stop when |
|---|---|---|---|---|
| CMOS clock inverter, P/N width ratio | duty cycle (trip point), rise/fall symmetry | more PMOS: trip point ↑, rise faster | ratio right at TT drifts at SF/FS corners → duty error per stage accumulates | rise = fall at TT; then count on a duty-cycle corrector, and use an **even** number of stages so errors alternate |
| CMOS buffer chain taper | edge rate, insertion delay, power | fan-out ↓ (2–3): sharper edges, less jitter from noise, more power | fan-out > 4: slow edges → noise-to-jitter and DCD sensitivity ↑ | edge ≤ 0.2 × period at the slow corner |
| AC-coupling capacitor + feedback resistor of a self-biased inverter | restores the trip point after CML or a domain crossing | C ↑: less attenuation (`C/(C+C_in)`), larger area | R sets the high-pass corner `1/(2π·R·C)`: keep ≤ f_clk/100; too large R → leakage-induced bias error | ≥ 80 % of the swing reaches the inverter |
| CML buffer pair | switching completeness, input load | wider: switches with less swing, more C on the previous stage | — | `√2·Vov ≤ 0.6 × input swing` |
| CML buffer load R (and inductor) | bandwidth, swing = I·R | R ↓ with I ↑: bandwidth ↑ at the same swing | power | bandwidth ≥ 1.5–2 × f_clk (or resonate at f_clk) |
| CML tail source | swing accuracy, CM noise rejection | lower Vdsat → headroom | tail-node C → 2·f_clk ripple | saturated at the lowest CM |
| CML-to-CMOS converter | duty-cycle error, PSIJ | more gain: squarer output | the main DCD source in the chain → follow it directly with duty-cycle correction | duty 50 ± 2 % before correction |
| Duty-cycle corrector: sense RC and adjust range | residual duty error, loop speed | larger range covers more error | loop bandwidth must be ≪ f_clk and ≫ temperature drift rate | residual ≤ 0.5–1 % |
| Divider (÷2 for I/Q) | quadrature accuracy | — | I/Q error = input duty error ÷ 2 in time → correct duty **before** the divider | I/Q error ≤ 1 % UI |
| Local decap on clock supply | supply ripple at f_clk and at pattern frequencies | ripple ↓ | area | ripple × sensitivity ≤ jitter budget |

Tuning order: (1) edge rates at the slow corner; (2) duty and phase spacing at skewed corners; (3) supply sensitivity (PSIJ) with the real supply impedance; (4) thermal jitter (`pss` + `pnoise`) of the whole chain; (5) power trim — remove stages before shrinking them.

### Measuring a clock path (each line is one command)

| Quantity | How |
|---|---|
| Frequency, duty-cycle error, rise/fall | transient, then `analog_calc.py clock out.csv --t-start <after start-up>` |
| Supply sensitivity (PSIJ) | the same transient at VDD ± 5 %: Δdelay/ΔVDD in ps/V × supply noise. Typical CMOS buffer delay sensitivity is 1–2 %/% of supply (the rule above gives about 1.6 %/%) |
| Duty error from P/N skew | the same at the SF and FS corners, or with the PMOS width ± 25 % (rule of thumb: about ∓ 1 % duty over three stages) |
| Thermal jitter added by the chain | `pss` at the clock frequency + `pnoise` on the output, then `results_to_csv.py pnoise` (`virtuoso-design-sim`): floor in dBc/Hz, RMS jitter, the stage that dominates (usually the first, smallest one) |

## DFE feedback timing

| Path | Budget | Sum of delays that must fit |
|---|---|---|
| h1 direct | 1 UI | slicer clk→Q (small overdrive) + routing + summer settling (2.3 τ) + slicer aperture/setup |
| h1 unrolled | 1 UI | slicer clk→Q + select mux + setup of the next mux/latch |
| h2 | 2 UI | clk→Q + latch + tap driver + summer settling |
| hk | k UI | same with more retiming |

Check at slow process, low VDD, high temperature with extracted parasitics; the slicer clk→Q must be taken at the smallest overdrive that still has to resolve (near-metastable inputs are the slowest). See [references/serdes/dfe_summer.md](dfe_summer.md).

## RX deserializer

- Order: slicers (per phase) → SR latches → retime all phases onto one clock phase → 2:1 demux stages down to the word width.
- All deserializer clocks are divided versions of the **sampling clock after the PI**. That clock's phase moves as the CDR tracks: the parallel word clock moves with it. Cross to the system clock domain with a FIFO/elastic buffer, not with plain flip-flops.
- Each retiming stage: `t_clk→Q + t_wire ≤ T_stage − t_setup − skew − jitter` and hold `t_clk→Q,min ≥ t_hold + skew`. Divided clocks arrive later than the fast clock by the divider delay: budget it or re-time the divided clock with the fast clock.
- Edge and error samples must be aligned to the same word boundary as the data samples before the CDR/adaptation logic uses them.

## TX serializer

- Chain: word → … → 4:2 → 2:1 (half-rate clock) or 4:1 (quarter-rate clocks) → pre-driver → driver.
- Each 2:1 mux needs its two inputs stable while selected: the classic 2:1 latch mux (one input delayed by half a period) gives half-cycle margin. Constraint per stage: `t_div (divided-clock delay) + t_clk→Q + t_mux ≤ T_sel/2 − t_setup − margin`, and the opposite inequality for hold at the fast corner.
- The final stage runs at the full rate: verify with transistor-level transient at fast and slow corners (hold and setup), with extracted parasitics, using [references/verification/timing_bench.md](../verification/timing_bench.md).
- Final-mux clock quality sets TX jitter directly: duty cycle (half-rate) or pulse width/phase spacing (quarter-rate); pattern-dependent supply droop on the mux/pre-driver supply becomes data-dependent jitter.
- FFE delays (pre/main/post data) are generated by retiming flip-flops in the serializer: each tap stream must reach its driver slices with equal delay.

## Timing sign-off checklist

1. Corners: setup at slow/low-VDD/hot, hold at fast/high-VDD/cold; both with extracted RC.
2. Include clock uncertainty: jitter (TJ at the BER of interest), DCD/phase error after correction, skew.
3. Record raw and derated margins side by side with the corner name; a missing probe or an unresolved (metastable) capture is `INVALID`, not zero margin.
4. Worst data patterns: lone pulses, long runs followed by a single transition, and patterns that maximize supply droop.
5. Re-check after layout: divided-clock routing and tap-feedback routing are the usual killers.
