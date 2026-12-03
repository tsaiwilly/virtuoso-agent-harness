# Phase interpolator anatomy: current-steering mixer with a thermometer weight DAC, and its CMOS output buffer

Device-level map of a common phase interpolator (PI) topology for a half-rate CMOS SerDes clock path: a current-steering (CML) mixer weighted by a thermometer current DAC, followed by a buffer that restores CMOS levels. Equations and linearity recipe: `analog-design-methodology` (card `phase_interpolator.md`).

## Role in the link

The PIs take the quadrature half-rate clocks (I, Q and complements) from the clock receiver and produce the sampling clocks for the slicers: typically one PI for the data (and error) samples and one for the edge samples, or one PI plus a fixed 90° offset. The CDR moves the phase code.

**Common alternatives:**
- **CML current-steering mixer** (this card): weighted tail currents into differential pairs that share one load; good linearity when the input edges are slowed to near-sine; static current, and a buffer must restore CMOS levels.
- **CMOS mixer**: two groups of weighted tri-state (or NAND-based) inverters driven by the two phases, outputs tied together; no static current and small area, but linearity depends on the input edge rate against the phase spacing and varies more with PVT.
- **Phase selection plus fine interpolation**: a multiplexer picks one of many phases (from a delay line or a multi-phase oscillator) and a small interpolator fills the step between neighbours; fits when many phases already exist.

## Devices and connections

The mixer can be NMOS (load to the supply, weight currents to ground) or PMOS (the mirror image). Bias style: the weight currents come from a mirror on the regulated supply or from current sources on a higher supply (pattern P2); either works.

| Stage | Device | Connection | Relative size | Function |
|---|---|---|---|---|
| Phase code input | binary-to-thermometer decoder (or a thermometer code straight from the CDR), retimed so all units switch on one edge | code → DAC unit switches | one line per thermometer unit | Each code step moves one unit: small glitch, monotonic phase. |
| Weight DAC | current units (mirror device + cascode); `2^k` steps per quadrant, 16–64 typical | each unit steers to the I-weight node `w_I` or the Q-weight node `w_Q` | thermometer | Splits a constant total current between I and Q. |
| Leak units | small always-on current per pair source node | one per pair source node | a small fraction of one unit | Keep-alive current for the pair that is not selected (pattern P6). |
| Quadrant switches | core devices, L slightly above Lmin: `w_I` → source node of pair I+ or pair I−; same for Q | gates = quadrant select | sized with the pair | Chooses the sign of I and of Q (4 quadrants). Alternative: swap the input clock polarities with a mux ahead of the mixer. |
| Mixer pairs (4) | core devices, L slightly above Lmin: I+, I− (inputs swapped), Q+, Q− | drains on the two common outputs `mix±` | — | Convert clock to current with weight = tail current. |
| Mixer load | resistor pair with a defined common mode (common-mode feedback or a replica bias) | `mix±` → supply rail | — | Sets the bias; the differential R and the node capacitance set gain and bandwidth = the interpolation filter. |
| Output buffer | one of the options below | `mix±` → CMOS clock | — | Restores CMOS levels. |
| Output | 2 inverter stages, small cross-coupled inverters between the phases | — | — | CMOS clock, phases held complementary (pattern P9). |

**Output buffer options** (pick one):
- **CML-to-CMOS converter** (differential amplifier + inverters): simplest; its balance sets the duty cycle.
- **gm-TIA stage** (pattern P1): high gain turns the small near-sine into a near-rail swing.
- **AC-coupled self-biased inverter** (pattern P21): removes the common-mode and duty error of the analog part; put the high-pass corner well below the lowest clock frequency.

Pattern numbers refer to [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md) and, for P21, [references/patterns/clock_generator_patterns.md](../patterns/clock_generator_patterns.md).

## Critical nodes

1. **Mixer outputs `mix±`.** Their time constant is the interpolation filter: too fast = the output is a staircase of the two inputs (non-linear phase step); too slow = amplitude loss. Start with bandwidth ≈ 0.7 × clock frequency.
2. **Pair source nodes.** They swing at twice the clock frequency; with leak current they stay biased when the quadrant changes.
3. **Weight nodes `w_I`, `w_Q`.** Capacitance here delays a code change; thermometer code keeps each step to one unit, so the glitch stays small.
4. **Inverter input after an AC-coupling capacitor** (if that buffer is used). High impedance, self-biased: sensitive to coupling from the output.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Input clock edges slower (more sine-like) | Better phase linearity | Lower amplitude into the mixer: more jitter. |
| Mixer load resistance up | More gain | Lower bandwidth at `mix±`: better linearity, less amplitude at full rate. |
| Unit current up | More amplitude | Headroom of the stack (DAC cascode, quadrant switch, pair) down. |
| Leak current up | No dead zone at quadrant change | The off pair still contributes: the phase step near the quadrant boundary shrinks and INL changes shape. |
| Buffer gain up (TIA RF, converter load) | More swing | Bandwidth down: delay varies with amplitude (AM-to-PM). |
| Coupling C down (AC-coupled buffer) | Faster recovery | High-pass corner up: duty error at low rates. Keep the corner below 1/100 of the clock frequency. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Phase code (thermometer, `2^k` steps per quadrant) | DAC unit steering | phase inside a quadrant |
| Quadrant select (2 bits, true and complement) | quadrant switches | which pair polarity is used |
| Bias enable | weight-DAC mirror parking | power-down |

## Build order for a new design

1. Choose steps per quadrant (16–64) and total current from the amplitude needed at `mix±`. With quadrature half-rate inputs one quadrant is 0.5 UI, so the phase step is 0.5 UI / steps per quadrant.
2. Size the pair for full switching at the available clock swing; use L above Lmin for matching.
3. Set the mixer load for the bandwidth target; add its common-mode control.
4. Add leak units: start with a small fraction of one unit per pair; trade the dead zone against the INL shape it causes.
5. Sweep the code over all 4 quadrants in transient; measure the output phase; compute DNL and INL.
6. Add the output buffer (one of the options); check duty cycle and that the delay does not change with code (amplitude changes with code: AM-to-PM).
7. Add dummy loads so the I and Q inputs and every PI see equal loads (pattern P16).

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Large phase jump at every quadrant boundary | no leak current, or quadrant switch timing | code sweep across the boundary |
| S-shaped INL inside a quadrant | inputs too square or `mix±` too fast | AC bandwidth at `mix±` |
| Duty cycle changes with code | amplitude variation into a DC-coupled buffer | try an AC-coupled buffer; check the converter balance |
| Jitter peaks at certain codes | glitch when DAC units switch | transient on `w_I` and `w_Q` |

## Evidence level

- **Standard** (well established for this topology): thermometer current split between I and Q pairs with quadrant sign switches; leak current against the dead zone at quadrant changes; mixer-load bandwidth as the interpolation filter; a buffer that restores CMOS levels.
- **Inferred** (follows from the structure; confirm for your design): the load bandwidth your input edge rate needs; how much leak current to use against the INL shape it causes; which buffer option your duty-cycle budget needs.
- **Measure first** (depends on process, sizing and rate): INL/DNL over all quadrants, jitter per code, AM-to-PM, duty cycle per code.
