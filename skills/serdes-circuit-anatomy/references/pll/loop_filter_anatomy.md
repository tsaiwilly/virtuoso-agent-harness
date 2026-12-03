# Loop filter anatomy: passive filter, switched resistor, open-loop preset

Device-level map of a common loop-filter topology for the clock generator of a half-rate CMOS SerDes, with the circuit that holds the control voltage during band selection. Counts and code widths are illustrative ranges. Equations (zero, poles, phase margin, resistor noise): `analog-design-methodology` (card `pll.md`, tool `serdes_calc.py pll`).

## Role in the link

Turns the charge-pump current into the control voltage of the VCO. In the passive form the same node is the charge-pump output, the filter top and the varactor input, with no buffer in between. In open loop the filter is preset to a fixed voltage so that the band can be chosen.

**Common alternatives:**
- **Passive second-order filter (this card)**: C_p in parallel with R_s + C_s; simplest and quietest; the control range is limited by the charge-pump headroom.
- **Passive third-order filter**: an extra R_3 C_3 pole between the charge pump and the varactor filters the reference spur further, at some phase margin.
- **Active filter or capacitance multiplier**: an amplifier integrator widens the usable control range or shrinks C_s, at the cost of amplifier noise and offset. Dual-path filters split the proportional and integral paths for the same reason.

## Devices and connections

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| C_p | capacitor units (MOS capacitor + metal capacitor in parallel) | control voltage → ground | N_p units | Ripple capacitor. |
| R_s | poly resistor, K equal segments in series (K = 2–8) | control voltage → zero node | from the loop design | Sets the zero and the damping. |
| R_s switches | K − 1 transmission gates | from the joints between segments to the zero node | — | Short segments at the zero-node end; a 2–3-bit select picks how many segments are in use. |
| C_s | MOS capacitors + metal capacitors in parallel | zero node → ground | C_s / C_p ≥ 10 (10–40 typical) | Integrating capacitor. |
| Preset reference | bias current into a resistor ladder (pattern P11); capacitor on the tap | ladder → buffer input | preset = a ladder fraction of the reference | The voltage for band selection. Ratio-defined: same unit resistor as the current reference, so the preset tracks it. |
| Preset buffer | unity-gain amplifier | output → switch → the zero node or the control voltage | — | Drives the filter to the preset in open loop; powered down in closed loop. At the zero node, C_s is held directly and no DC current is left in R_s once settled; at the control voltage, the buffer also sees C_p and R_s carries current until C_s has charged. |
| Preset switches | transmission gates | one in the buffer output, one in the ladder current | — | Both open in closed loop: no load and no current on the filter. |
| Discharge | small switch device | control voltage → ground, on when the VCO is off | small | Defined filter state when off, including while the supply is not valid. |
| Switch-driver supply (optional) | an RC-filtered local supply | supply of the switch drivers that touch the filter | — | Quiet gate levels: a supply step on a switch gate couples into the resistor joints. |
| Probe | one long resistor | control voltage → test bus | — | Observation without loading. |

Write the series resistance and plate capacitance of each capacitor group into the schematic (pattern P15).

## Critical nodes

1. **Control voltage.** Highest sensitivity in the whole clock generator: every volt here is K_VCO in hertz. Leakage, switch charge and coupled noise all appear as jitter or spurs. The input gates of the charge-pump amplifiers also sit on this node: their leakage and capacitance count as filter load.
2. **Zero node (top of C_s).** Holds the loop state. When the preset drives this node with the pump off and nothing else on the control voltage, C_p charges through R_s and the resistor then carries no current.
3. **Switch gates.** A step on a switch gate couples into the resistor joints: keep their drive quiet (a filtered local supply is one way).
4. **Preset reference tap.** Must be inside the range where the charge pump and the varactor both work: it becomes the centre of the lock range.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| R_s up (more segments) | Zero moves down, damping up | More resistor noise (inside the loop bandwidth it is VCO control noise); larger ripple step per charge pulse. |
| C_s up | Zero moves down, more phase margin | Area; slower lock; MOS capacitor leakage grows with area. |
| C_p up | Less ripple, lower spur | Third pole moves down: phase margin drops. Keep C_s / C_p well above 10. |
| MOS share of the capacitors up | Less area | Capacitance changes with the control voltage: loop dynamics depend on the lock voltage. |
| Switch on-resistance | Adds to R_s for the selected setting | Depends on the control voltage: transmission gates, not single devices, limit this. |
| Preset voltage changed | Different band chosen for the same target | Lock voltage after closing the loop sits near this value: check charge-pump match and varactor gain there. |
| Charge-pump current code changed | Loop gain changes | Re-select R_s to keep the damping (current × R_s roughly constant for a constant bandwidth-to-zero ratio). |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Resistor select (2–3 b) | switch decode | number of R_s segments in use |
| Open-loop signal (a derived enable, see below) | preset buffer, preset switches, ladder current | holds the filter at the preset |
| VCO disabled | discharge device | control voltage at ground |

### Derived enables: three filter states

Write the truth table of every derived enable (here the open-loop signal and the pump enable, decoded from the enables you have) and make each state safe. The filter needs three states: **off** (VCO disabled: preset and pump off, the discharge device holds the control voltage, whatever the other enables say); **open loop** (preset drives the filter, pump off: band selection); **closed loop** (preset released, pump on). No combination may run the preset buffer or the pump against the discharge device, or DC current flows through R_s.

**Usage order** (kept by the digital side or by a sequencer): VCO on with track off → filter held at the preset → a divided clock is counted while the band code is stepped → track on → preset released, charge pump enabled → lock.

## Build order for a new design

1. From the methodology card: choose bandwidth and phase margin; get R_s, C_s, C_p for the nominal charge-pump current and VCO gain.
2. Build C_s and C_p from one capacitor unit; write the series resistance and plate parasitics of the group.
3. Build R_s from unit resistors with taps; add the transmission-gate switches. AC: impedance of the filter against frequency for each setting; compare zero and pole with step 1.
4. Leakage: DC current into the control node over the voltage range and at high temperature, with every switch off.
5. Add the preset ladder, buffer and switches. Transient: enable the preset, check settling of the zero node; release it, check the step on the control voltage (switch charge).
6. Write the truth table of every derived enable signal and simulate every state.
7. Closed-loop behavioural check with the real filter: lock transient and phase margin for the slowest and fastest loop settings.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Lock voltage creeps, static phase offset grows with temperature | leakage of MOS capacitors or off switches | step 4 |
| Control voltage jumps when the loop closes | preset switch charge, or preset voltage far from the lock voltage of the chosen band | step 5 transient |
| Supply current with the VCO off | an enable combination that turns on the preset or the pump against the discharge device | step 6 |
| Peaking in jitter transfer | too few resistor segments for the present current code | closed-loop AC or step response |
| Band selection picks different codes run to run | preset reference not settled before counting | settling time of the zero node |
| Spur at the reference frequency | C_p too small for the charge error per cycle | ripple on the control voltage |

## Evidence level

- **Standard** (well established for this topology): C_p in parallel with R_s + C_s; C_s / C_p well above 10; switched resistor segments to follow the charge-pump code; open-loop preset for band selection; discharge device when disabled.
- **Inferred** (follows from the structure; confirm for your design): which preset node suits your filter (zero node or control voltage); whether the switch drivers need a filtered supply; the preset as a ladder fraction of the reference; a safe decode of every derived enable.
- **Measure first** (depends on process, sizing and rate): zero and pole frequencies per setting, leakage, preset settling and release step, phase margin over current code and resistor setting.
