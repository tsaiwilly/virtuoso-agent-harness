# Recurring circuit patterns in a SerDes lane

These patterns appear again and again in the TX, RX and clock generator cards and in many CMOS SerDes designs. Learn them once; then every block card is a combination of them. Each pattern is a common design choice, not the only one; it lists how to recognise it in a netlist, why it is used, what it costs, and the first check.

Terms: **core device** = thin-oxide transistor on the regulated low supply. **IO device** = thick-oxide transistor on the high supply. **Lmin** = minimum core channel length. **Unit** = one identical cell that is repeated to set a ratio.

## P1. Gm stage + inverter TIA ("gm-TIA") instead of a resistor-loaded stage

| Item | Content |
|---|---|
| Recognise | A differential pair (either polarity) whose drains go to two nodes with no load resistor, only current sources; each of those nodes drives the input of a CMOS inverter; a resistor joins that inverter's input and output. |
| Typical uses | One option wherever several currents are summed at high bandwidth, for example a summer with many taps. The alternatives are a resistor-loaded stage (simpler and more common, but every added current shifts the output and loads it), a peaked load, or a Cherry-Hooper stage (the same gm-into-transimpedance idea with a resistor-loaded amplifier). |
| Why | The inverter input is a virtual ground (low impedance): the pole at the high-capacitance summing node moves up. Gain = `Gm × RF`. Extra currents (taps, a trim current, an equaliser branch) add at the same node without loading the output. |
| Cost | The inverter TIA is a feedback loop: its own gm must be large enough (`gm_inv × RF > 3`) or the gain is less than `Gm × RF` and peaking appears. |
| First check | AC: gain from pair gate to TIA output; then the impedance at the TIA input (must be much lower than `RF`). |

## P2. Bias style: bias from the regulated supply, or current sources from a higher supply

| Item | Content |
|---|---|
| Recognise | Where the tail (or the source node) of a signal stage gets its current: a mirror on the regulated supply, or cascoded current-source units (IO devices) on a higher supply. |
| Options | **Bias from the regulated supply** (core mirror or tail): simple, fewest devices and supplies; gain and common mode follow the supply and its trim. **Current sources from a higher supply**: the current, not the supply, sets the bias, so gain is supply-independent and a degeneration resistor gets headroom; it costs the extra supply, IO devices and voltage checks on every core device. Both are common; choose per block from the supply-noise and headroom budget. |
| Cost | Higher-supply form: the fed node floats (its capacitance sets common-mode settling), and thin devices can sit near the high supply at power-up, so the sinks must start with the sources. Regulated-supply form: supply noise and trim reach the gain directly. |
| First check | Higher-supply form: DC, every core-device terminal inside its limit in every state, power-down included. Regulated-supply form: gain against supply (PSRR AC). |

## P3. Every injected current has an equal sink at the same node

| Item | Content |
|---|---|
| Recognise | For each current-source group that lands on a signal node there is a sink group on the same node, switched by the same enable or code. |
| Why | The load or TIA feedback resistor then carries no extra DC current, so output common mode stays at its bias point when a feature is switched on or off. |
| Cost | Source and sink come from different mirrors: their mismatch becomes an output common-mode error of `ΔI × RF`. A common-mode loop removes it where the injected current changes with code (DFE summer). |
| First check | Switch each feature on and off in DC: output common mode must move by less than 20 mV. |

## P4. Single tail at the centre of a split degeneration resistor

| Item | Content |
|---|---|
| Recognise | Degeneration resistor in two equal halves; the tail current enters at the middle node. |
| Why | Tail noise is common-mode (two separate tails would add differential noise and offset). The middle node is an AC ground for the differential signal, so capacitance there does not touch the peaking nodes; where the pair has its own well, tying the body to that node removes body effect at no cost to the zero. |
| Cost | Each half drops `Itail/2 × Rs/2`: headroom. A higher-supply tail (P2) or a lower-Vt pair frees it. |
| First check | DC: voltage across each half; pair still in saturation at maximum `Rs`. |

## P5. Unit-cell arrays for every ratio

| Item | Content |
|---|---|
| Recognise | Tens of identical small subcircuits (2 or 3 stacked devices) instead of one wide device; some units have gate tied off (spare) or all terminals tied (dummy). |
| Why | Ratios (stage currents, DAC weights, driver slices) are set by counting units: matching and easy re-spin. Spares allow a metal-only change. |
| First check | `netlist_anatomy.py count` on the unit master: the group sizes are the design ratios. |

## P6. Keep-alive (leak) current in every switched current branch

| Item | Content |
|---|---|
| Recognise | A small always-on current source lands on the node between a switch and its cascode (DFE tap, phase-interpolator pair). |
| Why | The cascode or pair never turns fully off: its source node does not collapse, so the next switching edge does not have to recharge it. Removes the dead zone at code boundaries and the data-dependent settling tail. |
| Cost | A fixed common-mode current that the sink (P3) or the common-mode loop must absorb. |
| First check | Transient: node between switch and cascode moves by less than 100 mV when the branch switches. |

## P7. Half-size dummy with opposite gate on a switched node

| Item | Content |
|---|---|
| Recognise | A device with drain = source on the switched node, gate driven by the complement signal, width = half of the switch. |
| Why | Cancels the charge injection and clock feedthrough of the switch. |
| First check | Transient with zero signal: glitch at the summing node with and without the dummy. |

## P8. Floating cap-bank switch with both terminals DC-biased through large resistors

| Item | Content |
|---|---|
| Recognise | Two equal caps with a series MOS switch in the middle; each switch terminal has a long resistor to the control signal; the gate gets the inverted control. |
| Why | ON: gate-source voltage = full supply (lowest series R, best Q). OFF: gate-source voltage = minus full supply and the junctions are reverse biased (smallest off capacitance, no leakage path). |
| First check | AC: capacitance between the two outer nodes for each code; the off value must be below 20 % of the on value. |

## P9. Cross-coupled small inverters between complementary clock phases

| Item | Content |
|---|---|
| Recognise | At each stage of a two-phase clock chain, two small inverters connect phase to anti-phase in both directions; size is 1/3 to 1/10 of the main inverter. |
| Why | Forces the two phases to stay 180° apart (removes skew between them) and sharpens the crossing. |
| Cost | Too strong: the pair becomes a latch and adds delay and power. Keep the ratio in the 1/3 to 1/10 window. |
| First check | Transient: skew between phase and anti-phase at 50 % crossing, with a deliberate 5 ps input skew. |

## P10. Shared tail impedance for the two halves of a differential voltage-mode driver

| Item | Content |
|---|---|
| Recognise | The two output inverters of a slice have their PMOS sources on one common node (pull-up rail `V_PU`) and their NMOS sources on another (pull-down rail `V_PD`); trimmed MOS arrays connect those nodes to the rails. |
| Why | In a differential driver exactly one PMOS and one NMOS conduct at any time, so one trim array serves both halves: half the area, and the trim current is constant (quiet supply). |
| First check | DC: pull-up and pull-down output resistance per code, each measured with the output forced to mid-supply. |

## P11. Reference made as I × R on a local resistor, then filtered

| Item | Content |
|---|---|
| Recognise | A bias current flows into a string of poly resistor segments to local ground; the node goes through a second long resistor and a MOS capacitor to an amplifier input. |
| Why | The voltage is referred to the local ground (no ground offset from a far bandgap), tracks the resistor type used in the load, and the RC removes bias noise. |
| First check | Startup transient: the RC sets the settling time; wait 5 time constants before measuring. |

## P12. Differential reference centred on the common mode

| Item | Content |
|---|---|
| Recognise | A reference DAC with two outputs `+V` and `−V` around the common-mode voltage, and a low-impedance drive for the lines: for example a resistor string whose midpoint a loop holds at the common mode, two complementary DACs, or a resistor DAC plus buffers. |
| Why | The reference pairs see the same common mode at every code, so only the differential part moves the threshold. |
| Cost | A loop or buffers to stabilise and decouple; their output impedance sets the ripple when slicers switch charge on the lines. |
| First check | DC sweep of the code: midpoint constant, both sides linear. |

## P13. Level shifting with supply-valid gating

| Item | Content |
|---|---|
| Recognise | Every control that crosses a supply domain passes a level shifter; the shifter has a series device and a pull device driven by a "supply valid" signal from the other domain. |
| Why | A defined output while the other supply is absent: no crowbar current and no unknown state at power-up. |
| First check | Transient power-up of each supply alone: every shifted control sits at its safe level. |

## P14. Enable = park every bias node, pull every output

| Item | Content |
|---|---|
| Recognise | Small devices from each bias net to its rail, pull-downs on outputs, a switch that shorts differential outputs (squelch). |
| Why | Zero static current when disabled, defined outputs for the next stage, no over-voltage on core devices. |
| First check | DC with enable off: supply current below the leakage budget; every core-device terminal inside its voltage limit. |

## P15. Wiring parasitics written into the schematic

| Item | Content |
|---|---|
| Recognise | Ideal capacitors of odd values (a few fF to tens of fF) from internal nodes to ground. |
| Why | Pre-layout simulation then already includes the estimated wire capacitance of each critical node; the list of annotated nodes is the designer's own list of critical nodes. |
| Use | When you study a netlist, sort these capacitors by value: the largest ones mark the nodes that limit bandwidth. When you build a new block, add your estimate (start with 1 fF per 5 µm of routed wire plus 0.3 fF per connected finger) before the first AC run. |

## P16. Dummy devices and matched dummy loads

| Item | Content |
|---|---|
| Recognise | Devices with all terminals on one rail next to every matched device; "dummy load" cells on clock branches that have fewer real loads. |
| Why | Equal etch and stress environment for matched devices; equal load on every clock phase so the phases stay aligned. |
| Rule | Every clock phase must see the same load; add a dummy copy of the missing load instead of resizing a buffer. |

Patterns P17 to P22 (clock generator: loops closed in the parent cell, steered currents, replica loops, ready flags, AC coupling, amplitude detection): [references/patterns/clock_generator_patterns.md](clock_generator_patterns.md).
