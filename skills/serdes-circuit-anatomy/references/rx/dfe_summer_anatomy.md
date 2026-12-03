# DFE summer anatomy: tap currents summed at a resistor or TIA load

Device-level map of a common half-rate DFE summer topology for a CMOS SerDes: a gm stage for the CTLE signal plus one switched current per tap (taps 2 to N) and one for the offset, all summed at a common load, either a resistor pair or the virtual ground of an inverter TIA (pattern P1). The first tap needs the shortest loop and has its own forms (a switched reference at the slicer, a fast current into this summer, or speculative), see [references/rx/slicer_first_tap_anatomy.md](slicer_first_tap_anatomy.md). Equations: `analog-design-methodology` (card `dfe_summer.md`).

## Role in the link

Two identical summers work in parallel (even and odd data). Each takes the CTLE output, subtracts the tap currents selected by earlier decisions, adds an offset current, and drives the slicers of its parity (data, edge, error). It is often also the variable-gain stage of the RX. The number of taps N is typically 3–10; long-reach designs add floating taps (a few taps with a selectable position) for reflections.

Half-rate bookkeeping (general rule): tap k uses the decision made k UI earlier, so for the summer of one parity the even-numbered taps come from the same parity and the odd-numbered taps from the other parity. A retimer aligns the decisions before they reach the tap switches.

**Common alternatives:**
- **Current summer with a resistive load** (CML, load A below, the textbook form): the simplest; the tap currents flow in the load resistors, so output common mode and headroom move with the total tap current unless a common-mode loop holds them.
- **Current summation at a TIA virtual ground** (load B below): low-impedance summing node, so tap settling is fast and the taps do not load the output.
- **Integrating (charge-domain) summer**: tap currents discharge precharged nodes for a fixed time each UI; no static current and high gain at low power, but it needs a reset phase and more clock phases. Common in quarter-rate receivers.

For the first tap see the slicer card.

## Devices and connections

Polarity as in the CTLE card (NMOS or PMOS pair; terminals named by role). Bias style: the tail and the tap currents can come from mirrors on the regulated supply (simple) or from current sources on a higher supply (supply-independent gain, needs headroom); see pattern P2.

| Device | Type | Connection (D / G / S) | Relative size | Function |
|---|---|---|---|---|
| M_in± | core device, Lmin or slightly above | D → summing node `sum±`; G = CTLE output; S = `src±` | sized for linearity at the CTLE output swing | Gm stage. |
| R_g (split in two) | resistor made variable: a triode device in parallel driven by an analog voltage, or switched segments | `src±` — `cm` | triode device a few × M_in width | Gain control. Analog form: the gate voltage comes from a gain DAC or a loop; stronger gate drive = lower resistance = more gain. |
| I_tail | current source, long L | → `cm` | `N_tail` units | Pair current. |
| **Load A:** R_L± | resistor pair | supply rail → `sum±`; `sum±` are the outputs | — | Tap and signal currents become voltage here. |
| **Load B:** inverter + RF± | CMOS inverter, RF from its output back to its input | in = `sum±`, out = `out∓` | wider than the CTLE TIA when it drives several slicers | TIA: `sum±` is its virtual ground. |
| I_tia (load B) | supply of the inverters: direct or a current source | — | `I_tia ≈ 1–2 × I_tail` | TIA current. |
| I_sink_fix± (load B) | current sink | `sum±` → rail, gates = fixed bias | a fixed share of the sink units | Fixed part of the sink current (P3). |
| I_sink_cm± (load B) | current sink | `sum±` → rail, gates = common-mode loop output | the rest, with range for all taps at maximum | Controlled part: absorbs tap and offset common-mode current. |
| A_cm | small OTA | inputs: midpoint of two sense resistors on the outputs, and the common-mode reference; output → the controlled sink gates (load A: a compensating current or the load bias) | small | Common-mode feedback; compensate it at the controlled gate. |
| Tap cell (one per tap 2..N) | see below | → `sum+` or `sum−` | tap 2 largest; later taps smaller full scale | Subtract ISI of one earlier bit. |
| Offset cell | static current DAC with a sign | → `sum+` or `sum−` | — | Slicer + summer offset. |

**Tap cell, from the current source to the summing node:**

| Stage | Device | Function |
|---|---|---|
| 1. Current DAC output | mirror units + cascode; gate = the tap-magnitude DAC's mirror voltage; one device disables the tap | Sets tap weight. |
| 2. Switch pair | two small devices (a few percent of M_in), gates = decision `d` and `db`, sources joined on the DAC output | Steers the whole tap current left or right (tap sign follows the data). |
| 3. Cascode pair | gate = cascode bias, between each switch drain and `sum±` | Hides the switch drains from the summing node; blocks decision-edge kickback. |
| 4. Leak sources | small current into each switch-drain node, a small fraction of the tap current | Keep both cascodes conducting all the time (pattern P6). |
| 5. Dummies | half-size device, drain = source = switch-drain node, gate = opposite decision | Cancel charge injection (pattern P7). |

Rule: leak sources and dummies belong only where a switch toggles at the data rate. A static current (the offset, a fixed sign) needs neither, and a DC code sweep checks it instead of settling inside one UI.

**Common options:**
- **Tail degeneration** (a resistor under the tail source) to lower current-source noise.
- **Bandwidth extension** on the outputs (negative capacitance or peaking), as in the CTLE card.
- **Output short (squelch)** across the outputs, for offset calibration.
- **Floating taps**: tap cells whose decision source (tap position) is selectable, for reflections.

## Critical nodes

1. **`sum±` (summing nodes).** Everything adds here. Its settling inside one UI is the DFE timing limit for tap 2. Low impedance (TIA input, or a small load R) is what makes it fast.
2. **Switch-drain nodes of each tap.** If they move by a large voltage each bit, the tap current arrives late. Leak current and cascode keep the swing small.
3. **Controlled gate of the common-mode loop.** The compensation capacitance here usually sets the dominant pole of the loop (confirm with a loop-gain simulation); too little = common-mode ringing after a tap-code change.
4. **Outputs.** Loaded by the slicers of their parity (data, edge, error), the sense resistors and any option on the output.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Tap current up | Larger correction | More common-mode current: the CM loop must absorb it (load B: I_sink_cm moves, headroom of the sink stack down; load A: CM drop on R_L). Check the range with all taps at maximum together. |
| Leak current up | Faster tap settling | More fixed common-mode current; slightly more noise. |
| Switch pair wider | Lower on-resistance | More kickback and gate load on the decision feedback path (slower tap-2 loop). Keep it small: it only steers current. |
| Gain control towards more gain | Gm up | Linearity down: large CTLE output compresses; tap weights referred to the input change, so adaptation must re-converge. |
| R_L or RF up | Gain up | Summing-node impedance up: slower tap settling. |
| I_tia up | Faster summing node | Power; output CM unchanged. |
| A_cm gain or bandwidth up | Faster CM recovery | Loop stability: check phase margin with all taps at maximum. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Tap magnitude (one current DAC per tap, 4–6 bits) | mirror gate of the tap cell | tap weight |
| Tap sign / decision | switch pair gates | polarity each bit |
| Tap enable | disable device on the mirror gate | removes the tap and its leak |
| Offset code + sign | offset cell | offset |
| Gain control (analog or coded) | R_g | VGA gain |
| Option codes, squelch, enables | as in the CTLE card | bandwidth, calibration, power-down |

## Build order for a new design

1. Build the gm stage with its load, without taps (same steps as the CTLE card). Fix output swing and common mode.
2. Close the common-mode loop (load B: split the sinks into a fixed and a controlled part); check loop phase margin above 60°.
3. Add one tap cell with ideal decision sources. Check DC: tap current reaches `sum`; output CM returns to target.
4. Transient: toggle the decision; measure the 10–90 % settling of the output step. Target: below 0.5 UI for tap 2.
5. Add leak sources and dummies; repeat step 4; compare.
6. Add the other taps and the offset cell; set all to maximum; repeat DC headroom and step 2.
7. Add gain control; sweep it; check that output swing stays inside the linear range of the slicer input.

## Checks and failure signs

| Sign | Likely device | Check |
|---|---|---|
| Eye closes when a tap is enabled even at small weight | switch-drain node slewing (no leak) or decision timing | transient of tap current at `sum` |
| Output CM shifts with tap codes | common-mode loop range exhausted (controlled sink at zero or in triode) | DC at max taps |
| CM ringing after code change | compensation at the controlled gate too small | step on tap code |
| Tap weight not monotonic | DAC mirror units leaving saturation at high code | DC sweep of tap code |
| Kickback on the CTLE output | no cascode between switch and `sum`, or switch too wide | transient at CTLE output with decisions toggling |

## Evidence level

- **Standard** (well established for this topology): taps as switched currents summed at a common load; switch + cascode + leak + half-size dummy in each data-rate tap cell; a common-mode loop that absorbs the tap current; the half-rate parity rule for taps.
- **Inferred** (follows from the structure; confirm for your design): whether the gain control is driven by a loop; which node sets the dominant pole of the common-mode loop; how much tail degeneration helps noise.
- **Measure first** (depends on process, sizing and rate): tap ranges in mV, tap-2 settling time, loop gain and phase margin of the common-mode loop with all taps at maximum; offset by static code sweep, separately from tap settling.
