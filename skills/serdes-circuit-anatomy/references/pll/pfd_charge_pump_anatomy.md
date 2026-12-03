# PFD and charge pump anatomy: steered currents, buffered dummy node, replica-matched source

Device-level map of a common phase-frequency detector and charge-pump topology for the clock generator of a half-rate CMOS SerDes. Supply for the detector and the pump, a two-way choice: the core supply (no level shift from the dividers; fits when the varactor needs only a narrow control range) or a higher supply with IO devices (wider control-voltage range; needs level shifts into the detector domain). Counts and code widths are illustrative ranges. Equations (loop gain, noise, spurs): `analog-design-methodology` (card `pll.md`).

## Role in the link

Compares the reference clock with the divided VCO clock and sends a net charge per cycle to the loop filter (see [references/pll/loop_filter_anatomy.md](loop_filter_anatomy.md)). In lock both currents are on together for a short, programmable time every cycle; only their difference reaches the filter.

**Common alternatives:**
- **Drain-switched pump** (switch between the current source and the output): simplest and fast, but the source drain collapses when off, so each pulse starts with charge sharing. Fits relaxed spur budgets.
- **Current-steering pump with a buffered dummy node (this card)**: the sources never turn off, the dummy node tracks the output; best up / down match over the control range, at the cost of the buffer.
- **Differential pump** with a common-mode loop and a differential filter: rejects common-mode charge and doubles the swing; needs twice the filter. The detector itself can also be a dynamic (TSPC-style) PFD for high reference rates.

## Devices and connections

### Clock gating and level shifting into the detector

| Stage | Devices | Function |
|---|---|---|
| Clock gating | a gate in each detector input path | Open loop: both clocks stopped, the detector sees no edge. |
| Level shift (only when the detector runs on another supply than the dividers) | the same cell in both paths | Brings both clocks into the detector domain. Keep the two paths matched, gates included: any delay difference between them is a static phase offset. |

### Loop polarity: how to establish it

| Step | Question | How to answer |
|---|---|---|
| 1 | Which clock reaches which detector input? | trace each clock from its source in the parent; instance pin names can be swapped |
| 2 | Which input sets "up"? | inside the detector, follow the input to the latch it sets |
| 3 | Which current does "up" connect? | follow "up" to the steering switch: normally the PMOS (source) current, control voltage rises |
| 4 | Which way does the VCO move? | one tuning curve of the VCO (see [references/pll/lc_vco_anatomy.md](lc_vco_anatomy.md)) |

The loop is negative feedback when an early feedback edge ends up lowering the VCO frequency. With negative K_VCO that means an early feedback edge must give "up"; with positive K_VCO, a late one.

### Phase-frequency detector

| Stage | Devices | Function |
|---|---|---|
| State part | two resettable latches (cross-coupled NAND pairs), one per input | One output per input, set by that input's edge. |
| Reset | NAND (or AND) of the two outputs → delay line → back to both latches | Clears both outputs after the delay. |
| Delay line | inverter chain with 2–4 taps, one selected by tri-state inverters | Sets how long both outputs overlap in lock: the dead-zone control. |
| True / complement split | per output, a delay-matched complement: an inverter path against a matched pass-gate path, or a differential stage | Complement with the same delay. |
| Edge alignment | small cross-coupled inverters between true and complement (pattern P9) | Keeps the two crossing at mid-level. |
| Drivers | inverters | Drive the four switch gates: up, up-bar, down, down-bar. |

Write small capacitors on the signal nodes that the layout will load (pattern P15).

### Charge pump

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| Sink sources | NMOS, long L (several × Lmin) | drains → enable / code switches → common sink node | binary- or thermometer-weighted units, with or without an always-on unit | Down current set by a 2–4-bit code. With the pump off, no branch may conduct. |
| Sink reference | NMOS diode | fed by the bias input; its gate reaches the mirror gates through an RC filter (series resistors + MOS capacitor) | 1 unit | Filtered mirror gate. One unit = a simple multiple of the master reference current, so loop gain follows the reference trim. |
| Source sources | PMOS, long L | drains → enable / code switches → common source node | same weighting | Up current; gate driven by the replica amplifier, not by a diode. |
| Steering switches (x4) | transmission gates | common source node → output **or** dummy node; common sink node → output **or** dummy node | small | The current is never switched off: it is steered. |
| Dummy node | MOS capacitor + unity buffer amplifier | buffer input = output node, buffer output = dummy node | — | The dummy node is a copy of the output voltage (pattern P18). |
| Replica branch | one PMOS source and one NMOS sink joined through switches that are on whenever the pump is enabled | joint = replica node | a scaled copy | Shows the source / sink imbalance at the present voltage. With a programmable main branch, scale the replica with the code or check the residual mismatch at every code. |
| Replica amplifier | folded cascode, both input types | inputs: replica node and output node; output → gates of all PMOS sources | — | Makes source = sink at the present output voltage (pattern P19). |
| Compensation | MOS capacitor in series with a resistor | replica node ↔ PMOS gate line | — | Stabilises the replica loop. |

### The two amplifiers

The dummy-node buffer and the replica amplifier both need an input range over most of the supply, because the output node moves that far: for example a single-stage folded cascode with an NMOS and a PMOS input pair in parallel, long input devices. Check the sign and phase margin of each loop with a stability probe in the loop. The replica loop needs a compensation network; the buffer loop is usually stabilised by the dummy-node capacitor.

## Critical nodes

1. **Charge-pump output = control voltage.** Any charge that is not from the two matched currents is a spur: switch charge, leakage, mismatch between up and down pulses.
2. **Common source node and common sink node.** They must not move when the switches steer: the dummy node at the output voltage keeps the source drain voltages constant.
3. **Dummy node.** If the buffer is too slow, the node drifts during the steering time and the next pulse starts with a charge error.
4. **PMOS gate line.** Output of the replica loop: its noise is up-current noise inside the loop bandwidth.
5. **NMOS mirror gate.** The filtered copy of the bias input sets both currents (the PMOS side follows through the replica loop). Probe it behind its filter, through a resistor.
6. **Reset delay node.** Sets the on-time of both currents in lock, so it sets charge-pump noise and spur level.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Current code up | Loop gain and bandwidth up | Replica match changes unless the replica scales with the code. Phase margin changes: re-select the filter resistor. |
| Reset delay longer | No dead zone | Both currents on longer each cycle: more noise, larger mismatch spur. |
| Reset delay shorter | Less noise | Switches may not turn on fully: gain drops near zero phase error. |
| Source / sink L longer | Higher output resistance, better up / down match over voltage | Less voltage range at the output for the same current. |
| Switch wider | Lower drop, faster | More charge injection and clock feedthrough to the output. |
| Buffer amplifier faster | Dummy node tracks during steering | More power; its noise only matters through the dummy capacitor. |
| Replica amplifier bandwidth up | Faster tracking when the control voltage moves | Less phase margin of the replica loop: re-check with the compensation network. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Current code (2–4 b, binary or thermometer) | switches in series with the weighted sources | pump current |
| Reset delay (2 b) | tap of the delay line | overlap time in lock; code up = longer |
| Pump (track) enable | charge pump, both amplifiers, clock gating into the detector | off: no current reaches the output, bias lines parked (pattern P14), amplifiers off, no detector edges. On: closed loop. |

## Build order for a new design

1. Sink sources and reference with the filtered gate. Check the output resistance over the control-voltage range.
2. Source sources driven from an ideal voltage; add the four transmission-gate switches and an ideal voltage source on the dummy node equal to the output voltage.
3. DC: sweep the output voltage, plot up and down currents. Note the range where they differ by less than the target.
4. Add the replica branch and the replica amplifier; repeat step 3: the usable range should widen. Check loop stability with a probe in the loop.
5. Replace the ideal dummy source by the buffer amplifier; transient with both pulses equal: net charge per cycle and ripple on the output.
6. Add the detector. Sweep the phase error through zero: the charge per cycle must be linear through zero for every delay tap.
7. Noise: `pss` + `pnoise` at the lock condition, output current noise; contributors by device.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Control voltage runs to one end and stays there | loop sign taken from pin names or from an assumed K_VCO sign | trace both clocks to the charge-pump switches; open-loop frequency against control voltage |
| Static phase offset in lock | up / down mismatch at the lock voltage; replica loop out of range; unequal delay of the two clock paths | DC currents against output voltage; replica amplifier output; path delays |
| Reference spur | charge injection, dummy node not at the output voltage, leakage on the filter | one-cycle transient of the output charge |
| Flat region around zero phase error | reset delay too short | charge per cycle against phase error |
| In-band noise high | long overlap time, short source L, noisy PMOS gate line | `pnoise` contributors |
| Loop gain changes with control voltage | sources leaving saturation at the range ends | step 3 curves |
| Slow oscillation of the control voltage | replica loop or buffer loop poorly damped | stability at both ends of the voltage range |

## Evidence level

- **Standard** (well established for this topology): tri-state NAND detector with a programmable reset delay; matched true / complement paths; current steering to a buffered dummy node; replica branch plus amplifier to match the source to the sink; a code-weighted pump current.
- **Inferred** (follows from the structure; confirm for your design): which amplifier input type is active at which voltage; the effect of each delay tap on spurs and noise; the sign of the two amplifier loops; how the replica match varies with code.
- **Measure first** (depends on process, sizing and rate): closed-loop polarity and lock, delay match of the two clock paths into the detector, up / down match over voltage and code, charge per cycle through zero phase error, stability of both loops, output current noise, leakage.
