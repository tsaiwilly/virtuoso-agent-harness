# Block card: StrongARM latch comparator (clocked)

Devices: M1/M2 NMOS input pair; M7 NMOS clock tail (gate = CLK); M3/M4 NMOS and M5/M6 PMOS cross-coupled latch; reset PMOS switches (gate = CLK) on both outputs (OUTP/OUTN) and on both internal nodes (drains of M1/M2). Outputs precharged to VDD during reset (CLK low); in evaluation (CLK high) one output falls. Follow with an SR latch or buffers so the load seen by the latch is small and symmetric.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Clocked decision, zero static power: SAR ADC, SerDes slicer, flash ADC | asynchronous/continuous-time decision → continuous-time comparator (preamp + hysteresis) |
| Offset ≥ a few mV acceptable or calibrated | offset / kickback must be very small without calibration → preamp + latch (preamp gain divides latch offset and isolates input) |
| Input CM in the upper half of the supply (NMOS input) | input CM near ground → PMOS-input StrongARM |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Offset (3σ) | 5–30 mV uncalibrated; < 1 mV calibrated |
| Input-referred noise (1σ) | 0.2–1 mV |
| Delay CLK → output | 30–200 ps (advanced nodes) to ns (older nodes), grows as ln(1/Vin) |
| Energy per decision | 10–200 fJ |
| Kickback at input | mV-level glitch, depends on source impedance |

## Key equations

- Integration phase: the internal nodes discharge with current ≈ ID7/2 each until the latch NMOS turn on; differential gain during integration `Av ≈ (gm/ID)1·VTH,n` (≈ 5–10). This gain divides latch mismatch: `σVos² ≈ σVT1² + (σVT,latch/Av)²`.
- Regeneration: `τ ≈ C_out/(gm_n + gm_p)` of the latch; decision time `t_d ≈ t_integ + τ·ln(ΔV_final/ΔV_0)`, ΔV_0 ≈ Av·Vin → delay grows logarithmically as Vin → 0 (metastability).
- Metastability error probability at a deadline T: `P ≈ exp(−(T − t_integ)/τ)`-shaped → small τ matters most.
- Noise: dominated by input pair and integration-phase kT/C: larger internal-node capacitance and larger (gm/ID)1 reduce noise but slow the comparator.
- Energy ≈ C_total_switched · VDD² per decision.

## Sizing procedure

1. Offset budget → input-pair W·L with Pelgrom (`analog_calc.py pelgrom`); gm/ID1 15–20; L1 1–2 × Lmin.
2. Tail M7: sets integration current; size for the delay target (larger → faster, less integration gain, more noise).
3. Latch M3–M6: Lmin, gm/ID 8–12; keep them small relative to the input pair to limit capacitance but strong enough for τ.
4. Reset switches: minimum size that fully precharges within the reset half-period at the slowest corner.
5. Output load: symmetric minimum-size buffers / SR latch; any asymmetry becomes offset.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Smaller / other | Stop when |
|---|---|---|---|---|
| M1/M2 input pair | offset (dominant), noise, input C, kickback | offset ↓ (∝ 1/√WL), noise ↓ (more gm and more internal-node C to integrate on), kickback ↑ (Cgd, Cgs), input C ↑ | L slightly above minimum (1.2–2 × Lmin) improves matching per area | noise and offset budgets met; summer/driver can drive the input C |
| M7 clocked tail | integration current → speed **and** the input pair's inversion level during integration | faster integration; pair pushed into strong inversion → gm/ID ↓ → integration gain ↓ → latch offset and noise count more; kickback ↑; supply spike ↑ | **narrower M7: pair stays in weak/moderate inversion longer → lower noise and offset, slower decision** | this is the main speed-vs-noise knob: set it last, at the slow corner, for the required clk→Q |
| M3/M4 NMOS latch (cross-coupled) | regeneration gm (first to turn on); their mismatch divided by integration gain | regeneration faster until their own C dominates; internal + output C ↑ (integration slower); their offset contribution ↑ if integration gain is low | Lmin | regeneration τ meets the deadline at small overdrive |
| M5/M6 PMOS latch | regeneration gm (second), output high level | τ ↓ until self-loaded; output C ↑ | P/N width ratio 1–2 | — |
| Reset switches on outputs | reset time, output C, clock load | faster and more complete reset (less hysteresis) | too small: residual from the previous decision → hysteresis | outputs within a few mV of VDD at the end of reset, slow corner, max clock rate |
| Reset switches on internal nodes (drains of M1/M2) | memory of previous decision; initial condition of integration | hysteresis ↓, clock load ↑ | omitting them saves clock power but adds hysteresis | hysteresis ≤ budget |
| Output buffers / SR latch | load on the latch; symmetry | — | minimum size, identical on both sides, identical wiring | any asymmetry shows as offset with ideal devices |

**Tuning order**
1. Function at the slow corner at full clock rate: complete reset, valid decision at 1 mV overdrive.
2. Noise: M1/M2 width and internal-node capacitance; then M7 width.
3. Speed: clk→Q vs overdrive; extract τ; adjust M7, latch sizes, load.
4. Offset: MC; decide between area and calibration range.
5. Kickback and hysteresis.
6. Energy per decision and clock load.

**Recipes**
- Faster without more noise: cut output-node capacitance (smaller buffers, smaller PMOS latch, shorter wires) — regeneration τ = C_out/gm depends on output C, noise depends on internal-node C.
- Lower noise without slowing regeneration: add capacitance only on the internal nodes (drains of M1/M2), or narrow M7; do not add C on the outputs.
- Both noise and speed short: double-tail latch (separate integration and regeneration currents) or a preamplifier.
- Kickback too large: smaller M1/M2 with calibration, cascode/isolation switches above the input pair, or a preamp; neutralization capacitors (cross-coupled dummy devices) cancel Cgd feedthrough.
- Offset mean ≠ 0 without mismatch: fix load symmetry before anything else.

## Testbench and measurements

1. Transient with CLK at the operating frequency, differential DC input at fixed CM; sweep overdrive (e.g. ±1 mV … ±100 mV) → CLK→output delay vs overdrive (`cross()` on CLK and output at VDD/2). Check correct polarity for each sign.
2. Offset: input as a slow ramp across many clock cycles (e.g. ±20 mV over 1000 cycles); offset = input level where the decision flips. Run under Monte Carlo (classic spectre) → σVos. Alternative: per-sample bisection of a DC input (more runs, more accurate).
3. Noise: transient noise (`trannoise`) with a fixed small input; repeat many decisions at several input levels; fit the probability of "1" vs input to a Gaussian CDF → σ_noise. Or Spectre `pss` + `pnoise` with sampled/strobed noise at the decision instant.
4. Energy per decision: average supply current over many cycles × VDD / f_clk.
5. Kickback: input from the specified source impedance; measure input glitch amplitude.
6. Metastability: delay at the smallest specified overdrive must be < deadline at the slow corner.

## Sanity ranges (bench bug if outside)

- Delay does not increase as overdrive decreases → output not regenerating (latch not cross-coupled) or the measured edge is the reset edge.
- Both outputs fall → latch broken or both sides discharging (no regeneration); outputs stay high → tail clock not reaching M7 or input CM too low.
- Offset ≫ Pelgrom estimate with nominal (no mismatch) devices → asymmetric load or layout-like asymmetry in the schematic.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Too slow at small overdrive | τ = C/gm of latch; integration time | latch gm ↑ (W ↑), output load ↓, tail ↑ | power, offset (less Av) |
| Offset too large | input pair vs latch contributions | input W·L ↑; integration gain ↑ (higher gm/ID1) | input cap, kickback, speed |
| Noise too large | integration-phase capacitance | add C at internal nodes; gm/ID1 ↑ | speed, energy |
| Kickback too large | input-pair Cgd, source impedance | smaller input devices, preamp, or neutralization caps | offset |
| Fails at slow corner | reset completeness and delay vs deadline | reset switches ↑; tail ↑ | energy |

## Trade-offs

Offset/noise vs speed vs energy: bigger input pair and integration capacitance lower offset and noise but slow the decision and raise energy and kickback. A preamp improves offset and kickback at the cost of static power.

## Worked example (procedure only)

SAR ADC 10 bit, VFS = 1 V, LSB ≈ 1 mV → comparator noise σ ≤ LSB/4 ≈ 0.25 mV; offset is a static shift tolerable up to a few LSB unless the architecture needs it smaller. Delay at 0.5 LSB overdrive must be < the bit-cycle budget minus DAC settling and logic delay (see [references/verification/phy_converter_paths.md](../verification/phy_converter_paths.md)).
