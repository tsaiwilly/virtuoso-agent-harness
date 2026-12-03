# Recurring circuit patterns in the clock generator (P17 to P22)

Continuation of [references/patterns/recurring_circuit_patterns.md](recurring_circuit_patterns.md) (P1 to P16, same terms). These six are common in an LC PLL, its reference and master current generator, and a supply monitor. Each is a design choice, not the only one; it lists how to recognise it in a netlist, why it is used, what it costs, and the first check.

## P17. Feedback loop closed in the parent cell (a reading hint)

| Item | Content |
|---|---|
| Recognise | An amplifier's output and the gate line it should drive are two separate pins of the cell (also: a feedback node and the amplifier input); the parent ties them together with a wire. |
| Where to expect it | Any cell with an amplifier loop may be drawn this way; check before you call an amplifier open-loop. |
| Why | A stability probe goes in at the parent level without editing the cell. The alternative is a loop closed inside the cell with a probe instance left in place (or inserted for the analysis). |
| Cost | The cell alone looks open-loop: reading it without its parent gives a wrong function. |
| First check | In the parent, list the nets that join two pins of the same instance: these are **candidates**. A loop joins an amplifier output (or a feedback node) to an input or a gate line. A net on two inputs (one control on two pins) or on two outputs (the up and down outputs of a charge pump) is not a loop. Run `stb` on the real ones. |

## P18. Unused steered current is parked on a buffered copy of the output node

| Item | Content |
|---|---|
| Recognise | A current source has two switches: one to the output, one to a "dummy" node; a unity-gain amplifier copies the output voltage onto the dummy node, which also has a large capacitor. |
| Why | Charge pump: the source never turns off and its drain stays at the output voltage: no charge is shared when it is steered back. |
| Cost | The buffer must follow the output over its whole range (both input types) and settle between pulses. |
| First check | Transient: source drain node moves by less than 20 mV when steering; net charge per cycle with equal pulses is zero. |

## P19. Replica branch plus amplifier makes a source equal a sink at the present voltage

| Item | Content |
|---|---|
| Recognise | A scaled copy of the source and of the sink, joined through switches that are on whenever the pump is enabled; an amplifier compares that joint with the real output and drives the gate of **all** sources of one type. |
| Why | Charge pump: removes the up / down mismatch caused by finite output resistance at every output voltage, so the static phase offset and the spur stop depending on the lock voltage. |
| Cost | A second loop on the output node with its own compensation; replica-to-main mismatch remains. With a programmable main branch, scale the replica with the code or check the residual mismatch at every code. |
| First check | DC sweep of the output voltage: up and down currents against voltage, with the loop on and off. |

## P20. Ready flag made from a mirror copy

| Item | Content |
|---|---|
| Recognise | A few units of a bias mirror feed a resistor to ground; the node goes through an RC filter to a Schmitt trigger and a level shifter. |
| Why | Reference and master current generator: the start order can wait for the analog bias instead of a fixed delay; the RC makes the flag later than the bias, never earlier. The flag can be polled by the digital side or gate the next enable directly (a self-timed start). |
| First check | Supply ramp: flag edge must come after the bias has settled, at every corner. |

## P21. AC coupling with a local DC bias at every change of bias style

| Item | Content |
|---|---|
| Recognise | A metal capacitor in the signal path followed by a resistor network to a locally made bias voltage, or by an inverter with a feedback resistor. |
| Typical uses | VCO to first divider; CML divider to CMOS conversion; any change from current-mode to CMOS levels. |
| Why | Each stage sets its own common mode: the oscillator's level, the divider's level and the inverter threshold do not have to agree over corners. |
| Cost | A high-pass corner and a start-up time after enable; the capacitor loads the driving node. |
| First check | DC bias point after the capacitor at all corners; duty of the first CMOS edge. |

## P22. Amplitude measured as the difference between a detector and its replica

| Item | Content |
|---|---|
| Recognise | Two source followers with joined sources and a capacitor, gates on the two clock phases (a full-wave peak detector); next to them the same followers with gates on the DC common mode (the replica). The threshold is derived from the replica level. |
| Why | VCO amplitude flag: the follower's own `VGS` appears in detector and replica, so it cancels in their difference. Threshold forms differ in how well they cancel `VGS`: check the flag amplitude over temperature. |
| Where to sense | At the tank (simplest; adds tank load) or at a buffered copy of it (less tank load; the buffer's gain then enters the threshold). |
| Cost | Loads the sensed node; ripple on the detector node needs an RC before the comparator. |
| First check | Sweep the clock amplitude: detector node, replica node and threshold against amplitude, at two temperatures; read the amplitude at which the flag changes. |
