# TX clock path anatomy: clock receiver, rate divider, duty-cycle corrector and its sense loop

Device-level map of a common clock path for a half-rate CMOS SerDes transmitter: how the half-rate clock reaches the serializer and the driver muxes. Jitter and duty budgets: `analog-design-methodology` (card `clocking_datapath_timing.md`, `pll.md`).

## Role in the link

Receives a low-swing differential half-rate clock from the shared clock generator, turns it into a rail-to-rail CMOS clock on its own regulated supply, optionally divides it for lower data rates, corrects its duty cycle, and fans it out to its consumers: serializer, final muxes, synchroniser.

**Common alternatives:**
- **CML distribution to the slices**: the clock stays current-mode up to a CML final mux; less supply-sensitive, more static power.
- **Local clock source**: a divider from a full-rate clock, or a per-lane PLL; no shared line to receive, more area and power per lane.
- **Analog duty correction**: a DC offset at a CML buffer input, or current-starved inverter edges, set by an integrating loop instead of a digital code.

## Devices and connections

**1. Shared clock line.** Each lane either taps the shared I/Q clock line with a high-impedance receiver input or terminates it; choose by line length and the number of taps. Put the line model (series R, or an RLC or transmission-line model) in the test bench.

**2. Clock receiver (low swing → CMOS): three common forms.**

| Form | Core devices | Strength | Cost |
|---|---|---|---|
| CML buffer + CML-to-CMOS converter | resistively loaded differential pair with a tail current; then a converter (differential-to-single-ended amplifier, or AC-coupled inverters) | works at very low swing; good supply rejection | static power; the converter adds duty error |
| AC-coupled self-biased inverter | series capacitor, then an inverter whose feedback resistor sets its own bias | smallest; no bias circuit | delay and gain follow the supply: needs a quiet clock supply |
| gm stage + inverter TIA (pattern P1) | inverter-like pseudo-differential gm stage, then an inverter with a feedback resistor RF | high gain at low swing; self-biased output, no AC coupling | two stages of current; the TIA needs `gm_inv × RF > 3` |

Bias style, any form (pattern P2): bias from the regulated supply (simple; gain and delay follow that supply), or current sources from a higher supply (gain set by the current and independent of the supply; needs headroom).

Common to every form:

| Element | Function |
|---|---|
| Phase alignment | coupling between the two phases, for example small cross-coupled inverters (pattern P9): holds them 180° apart and removes input skew; too strong becomes a latch. |
| Enable | defined output level when disabled; bias parked (pattern P14). |
| Output buffer | tapered inverters to the rate divider and the duty corrector. |

**3. Rate divider and selector.**

| Device | Function |
|---|---|
| Quadrature divide-by-2 cells in series | Divided clocks for lower data rates. |
| Differential selectors (tri-state inverter pairs + output inverter) | Choose the rate. Every choice passes the same number of selector stages: equal delay. |

**4. Duty-cycle corrector (actuator), one per phase.** A duty corrector delays one edge (rising or falling) against the other. It needs an edge slow enough to shift: correction gain (ps per code) ≈ edge time × relative strength step. Common actuator forms (pick one):

| Form | How the duty moves | Watch |
|---|---|---|
| Unequal pull strengths | switchable pull-up or pull-down units in parallel on one stage, after a stage whose edge rate is set (fixed, or by a slew code) | gain depends on the edge rate: slow the edge first |
| Current-starved inverter | separate rise and fall currents set by a DAC | noise on the slow edge becomes jitter |
| Offset at a linear stage | a DC offset at a CML or AC-coupled stage moves the crossing on a finite edge | gain varies with amplitude |

The correction code is usually sign + magnitude. The two phases receive mirrored codes, so their crossing point stays centred (differential duty correction).

**Buffer tree:** tapered stages, a separate final buffer per consumer sized to its load, optional cross-coupling between the phases at each stage (pattern P9). Consumers then do not interact.

**5. Duty-cycle sense loop.**

| Block | Structure | Function |
|---|---|---|
| Duty sense | low-pass filter of a clock pattern, switched in during calibration; at the output pads, or on a replica after the last buffer | DC value = duty cycle. Sensing after the last buffer (at the pads) corrects every error in the path. |
| Target and offset trim | small DAC with sign around the comparator's common-mode reference | Trims comparator offset and sets the target. |
| Comparator | clocked comparator run from a slow clock | 1-bit answer: "duty above or below target". |
| Loop closure | digital (counter or successive approximation) | Steps the duty code until the comparator output dithers. |

## Critical nodes

1. **Receiver bias point** (tail, self-bias point, or current-fed node). Sets amplitude and supply rejection.
2. **Edge into the duty actuator.** Correction gain = edge time × strength step. Too fast an edge = no range; too slow = jitter from noise on a slow edge.
3. **Buffer-tree nodes with cross-coupling.** Hold the two phases complementary.
4. **Filtered duty-sense voltages.** High impedance; leakage of the calibration switch shifts the measured duty.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Receiver bias current up | More gain and swing | More power; in a current-fed form the fed-node voltage rises: core-device stress. |
| Receiver load or feedback resistor up | More gain | Bandwidth down: amplitude-dependent delay (AM-to-PM from the low-swing input). |
| Edge into the actuator slower | More duty range per code step | More jitter (noise on a slow edge) and more delay. |
| Correction step on one phase | Duty moves | Delay of that phase also moves: the two phases need mirrored codes so their crossing stays centred. |
| Cross-coupling stronger | Less phase skew | Fights the duty correction; too strong becomes a latch. |
| Divider path selected | Lower rate | Different duty error: re-run calibration after every rate change. |
| Sense filter RC larger | Less ripple at the comparator | Slower calibration; more sensitivity to leakage. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Receiver enable | bias parking, output level | power-down |
| Rate select | selectors | data rate |
| Slew (edge-rate) code, optional (2–4 b) | stage before the actuator | correction gain and range |
| Duty code (sign + 3–5 b magnitude), enable | actuator | duty cycle |
| Calibration enable, target / offset trim (sign + a few bits), comparator enable | sense loop | calibration |

## Build order for a new design

1. Receiver: pick the form for the input swing and the supply noise; size it for rail-to-rail output at the slow corner; check the bias point in power-down (core-device voltage limits in a current-fed form).
2. Add phase alignment and the output buffer; test with a deliberate input skew of a few ps.
3. Build one duty-correction chain; sweep the code; record ps per step and total range (target range: ±5 % of the period).
4. Mirror the codes on the other phase; check that the crossing point stays within 1–2 % of the UI over the range.
5. Build the buffer tree with equal fan-out per stage (3 to 4); add dummy loads for unequal consumers.
6. Build the sense path; with an ideal 50 % clock at the sense point check that the comparator flips at trim code zero ± offset.
7. Close the loop in a behavioural test: confirm convergence from both extremes.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Duty code has no effect | edge into the actuator too fast | slew code sweep, or edge-rate check |
| Even-odd jitter at the pad after calibration | comparator offset not trimmed, or leakage on the filter | trim sweep with the driver output held static |
| Clock amplitude or delay follows the regulated supply | receiver biased from that supply (expected for a self-biased form) | supply step; use a quieter supply or a current-biased form |
| Different skew per lane | shared clock line loaded differently | compare tap loads |
| Calibration result changes with rate | expected | recalibrate per rate |

## Evidence level

- **Standard** (well established for this topology): CML, AC-coupled inverter and gm-TIA receivers; duty correction by moving one edge on a controlled edge rate; mirrored codes on the two phases; low-pass duty sensing after the last buffer with a clocked comparator; digital loop closure.
- **Inferred** (follows from the structure; confirm for your design): the direction of duty change per code; which receiver form and bias style fit the swing and the supply noise; how much each consumer's final buffer must drive.
- **Measure first** (depends on process, sizing and rate): correction gain and range, receiver gain and supply rejection, residual duty error after calibration.
