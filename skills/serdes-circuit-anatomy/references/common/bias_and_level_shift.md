# Bias distribution and level shifter anatomy

Device-level map of a common local bias generator and of the level shifters that carry controls into the analog domains of a CMOS SerDes lane. Counts are illustrative. Reference and mirror design: `analog-design-methodology` (card `bias_current_reference.md`, `bandgap.md`).

## Role in the link

One reference current enters each macro. A local generator turns it into many equal currents, one per consumer. Every digital control crosses from the core digital supply to either a regulated analog supply or the high supply through a level shifter that stays safe when one supply is missing.

**Common alternatives:**
- **Local voltage-to-current regeneration (this card)**: the incoming current becomes a voltage on a local resistor, and a loop rebuilds the currents on a matched resistor; immune to ground offset and noise on the long wire.
- **Direct mirror of the incoming current**: an NMOS diode at the consumer and local PMOS or NMOS units; simplest, but the ground drop between macros and wire noise go straight into the currents.
- **Local reference per macro**: a small bandgap and converter in each macro; no long bias wires, more area and more trims.

## Devices and connections

**Local current generator (voltage-to-current loop).**

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| R_in | poly string of unit segments | incoming reference current → local ground | K_in segments | Converts the incoming current to a voltage referred to **local** ground. |
| Filter | long poly segments + MOS capacitor | R_in node → amplifier input | — | Removes noise picked up on the long bias wire. |
| A_vi | IO folded-cascode amplifier, PMOS input pair (long L) | inputs: filtered voltage and the sense node; output → gate of all PMOS units | — | Loop amplifier. |
| PMOS unit | IO PMOS: long-L device(s) + a shorter-L cascode | high supply → output | all units identical | One unit of output current. |
| R_set | the same unit segment | one unit branch → local ground; its top is the sense node (force and sense are separate ports) | K_set segments | Loop forces `I_unit × R_set = I_in × R_in`: I_unit = I_in × R_in / R_set. |
| Output groups | groups of units | one group per consumer (regulators, receivers, buffers, DACs, …) | units per group from the consumer's current | Every consumer has its own wire: no shared mirror gate across blocks. |
| Ready detector | one unit into a resistor string → RC filter → Schmitt buffer → level shifter | — | threshold at about 90 % of the final value | Flag: "bias is up". Used to sequence the enables (pattern P20). |
| Cascode bias | reference → long-L NMOS mirror → PMOS diode | — | — | Gate voltage for the unit cascodes. |

**Consumer side.** Each block mirrors its incoming current locally (a diode, then PMOS or NMOS units; its enable parks the gate line, pattern P14). See the bias rows of each block card.

**Level shifters.**

| Type | Structure | Safe-state devices |
|---|---|---|
| Core → high supply | two core inverters make true and complement; IO NMOS pull-downs several times stronger than a weak cross-coupled IO PMOS latch; output inverter | Devices driven by "core supply valid" cut the pull-down branches and force the output: with the core supply absent the output sits at a defined level. |
| High supply → core | an inverter on the core supply whose input device tolerates the high swing (IO device); then a core inverter | Gated by "high supply valid": output forced to a defined level. |
| Core → regulated supply | a first stage that still switches cleanly when the input high level is below the regulated supply (a weak pull-up, or a cross-coupled shifter as above); then a normal inverter | Needs a valid flag or a reset of its block if the regulated supply can come up before the core supply. |
| Common to all | an antenna / clamp diode on the input | — |

**Enable convention inside analog blocks (pattern P14 in [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md)).** PMOS bias nets pulled to the supply, NMOS bias nets pulled to ground, amplifier outputs pulled to the level that turns the next device off, differential outputs shorted or pulled down.

## Critical nodes

1. **Incoming reference wire.** Long, high impedance to noise: converted to voltage on a local resistor and filtered at once.
2. **Common gate of the PMOS units.** Amplifier output; capacitance of all units makes it the dominant pole of the loop.
3. **Sense node on R_set.** Any current taken from it is an error; that is why sense and force are separate pins.
4. **Cross-coupled nodes of the level shifter.** The NMOS must overpower the PMOS at the lowest core supply and slow NMOS corner.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| R_in : R_set segment ratio | Current gain of the generator | Both must be the same resistor type and orientation, or the gain drifts with temperature. |
| More output units | More consumers | More gate capacitance: loop slower; check stability. |
| Unit devices longer | Better matching between outputs, higher output resistance | More headroom; with the cascode it sets the minimum consumer voltage. |
| Filter RC larger | Quieter bias | Slower start: the ready flag must wait for it. |
| Level-shifter NMOS wider | Works at lower core supply | More load on the core inverters; more crowbar charge per transition. |
| Weak PMOS latch stronger | Better noise margin when static | Shifter fails to flip at the slow-NMOS, fast-PMOS corner. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Generator enable | amplifier bias, unit gate parking | all bias off |
| Ready flag (output) | — | tells the digital side that bias has settled |
| "Supply valid" signals (one per domain) | level-shifter safe-state devices | defined controls during power sequencing |

## Build order for a new design

1. List the consumers and their currents; give each one its own output group.
2. Choose the incoming current and the segment ratio; R_in and R_set from the same unit resistor.
3. Size the unit for matching (area) first, then for headroom at the lowest high supply.
4. Close the loop; check stability with all unit gates connected.
5. Add the ready detector with a threshold at about 90 % of the final value.
6. Level shifters: simulate at the lowest core supply with slow NMOS and fast PMOS, and at the highest core supply with the opposite corner.
7. Power sequencing: each supply alone, and both ramps in both orders; confirm every shifted control sits at its safe level.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| All analog currents shift together with temperature | R_in and R_set of different type or not matched | temperature sweep of the generator |
| One block disturbs another | shared bias wire or shared mirror gate | transient: toggle one consumer's enable |
| Random state after power-up | level shifter without valid gating, or valid signal late | supply ramp transient |
| Level shifter stuck at one corner | pull-down too weak against the latch | corner sweep at minimum core supply |
| Bias never "ready" | start-up of the generator loop (amplifier output parked at the wrong rail) | enable transient |

## Evidence level

- **Standard** (well established for this topology): current-to-voltage conversion on a local resistor and a loop that rebuilds the currents on a matched resistor; one output group per consumer; ready flag from a mirror copy; level shifters with supply-valid gating and a defined safe state.
- **Inferred** (follows from the structure; confirm for your design): the reason for converting to voltage locally (ground offset and noise); which crossings need a valid flag in your power sequence.
- **Measure first** (depends on process, sizing and rate): current accuracy, loop margin, shifter delay and minimum operating supply.
