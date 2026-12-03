# On-chip LDO anatomy: error amplifier, PMOS pass device, compensation, internal load capacitor

Device-level map of a common on-chip LDO topology for the low supplies of a half-rate CMOS SerDes lane and its clock generator. Counts and code widths are illustrative ranges. Equations and stability recipe: `analog-design-methodology` (card `ldo.md`).

## Role in the link

Gives noisy and sensitive loads their own regulated supply from the high supply, so they do not share supply noise. Separate domains for clock and data path are the usual minimum; finer splits (per block, per lane, per clock buffer) or a coarser one (one shared lane regulator) are design choices set by the noise budget. Size each regulator for its own load. All devices here are IO devices; the load capacitor is on chip.

**Common alternatives (pass stage):**
- **PMOS pass driven directly by the error amplifier (this card)**: the classic low-dropout form; the amplifier drives the large pass gate, so the gate pole is low at high load and needs a dominant pole elsewhere or a large compensation capacitor.
- **PMOS pass driven from a low-impedance node**: a buffer, or a diode-connected PMOS that mirrors 1 : N into the pass device (N ≈ 10–50) and is driven by a transconductor from the amplifier. The gate pole moves far out; the cost is buffer headroom, or a quiescent current of about I_load / N.
- **NMOS source-follower pass**: low output impedance and good supply rejection at high frequency without a large capacitor; needs the gate above the output (a higher supply or a charge pump) and gives a larger dropout.

## Devices and connections

| Device | Type | Connection (D / G / S) | Relative size | Function |
|---|---|---|---|---|
| M_in± | IO pair, long L (several × IO Lmin) | G = filtered reference / feedback tap; S = tail | wide | Error-amplifier input. Long L: low offset and low 1/f noise. |
| I_tail | IO mirror, long L | → pair sources | — | Pair current. |
| Amplifier load | current-mirror load (single stage), or a folded cascode for more gain at low headroom | → EA output | — | Sets the gain and the output resistance of the amplifier. |
| EA output node | single-ended amplifier output | → gate of M_pass (or of the gate driver, see alternatives) | — | Error voltage. Usually made the **dominant pole**. |
| M_pass | IO PMOS, short L | S = high supply; D = output; G = EA output | widest device: full load at minimum dropout | Pass device. |
| Compensation | one of: R_z + C_p from the EA output to ground; a Miller capacitor from the output to the pass gate; C_c from the output into a low-impedance node inside the amplifier (cascode compensation) | — | the largest internal capacitor | Places the dominant pole and adds a zero. |
| R_fb string | resistor string, output → ground, 2^k taps with switches (3–4-bit decode) | tap → feedback input | — | Output voltage trim. |
| Reference filter | long resistor + MOS capacitor | → reference input | — | Removes reference noise. |
| Minimum load (optional) | resistor + switch, output → ground | — | — | Keeps M_pass and the loop alive when the load sleeps. |
| Load capacitor | on-chip MOS and metal capacitance with a small series resistance | output → ground | sized per domain load | The series resistance damps the output (a zero) instead of a high-Q resonance with the bond / route inductance. |
| Enable devices | bias nets parked, pass gate pulled to the supply | — | — | Off = pass device off, no static current (pattern P14). |
| Bias | one reference current → mirrors for the tail and the cascode biases | — | — | All bias from one current. |

## Critical nodes

1. **EA output** (= the pass gate in the direct-drive form). With an on-chip load capacitor this node is usually made the dominant pole, `1/(2π·Rout_EA·C_node)`, where C_node includes the compensation and the pass-gate capacitance (Miller-multiplied if a Miller capacitor is used). An R_z in series with C_p adds a zero at `1/(2π·R_z·C_p)`.
2. **Regulator output.** Second pole ≈ `(gm_pass + 1/R_load) / C_load`; it moves with load current and is lowest at light load.
3. **Pass gate in a buffered or mirror-driven form.** Pole at `gm(driver) / Cgate(M_pass)`; must stay above the unity-gain frequency at minimum load. The minimum load guarantees a minimum gm.
4. **Reference filter node.** High impedance: slow start-up; sensitive to leakage.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| M_pass wider | Lower dropout | Larger gate capacitance: gate pole down; the amplifier needs more current to slew it. |
| Pass gate driven from a low-impedance node | Gate pole far out | Buffer headroom, or extra quiescent current. |
| Mirror ratio N up (mirror-driven form) | Less quiescent current in the driver | Pass-gate pole down (same gate C, less gm in the diode): phase margin down at light load. |
| C_p (or C_c) up | Lower dominant pole: more phase margin | Slower line and load transient; PSRR bandwidth down. |
| R_z up | Zero moves down: can cancel the output pole | Zero too low lifts the gain again at high frequency. |
| Load capacitor up | Smaller droop on a load step | Output pole down: needs a lower dominant pole. Check both light and full load. |
| Series resistance in the load capacitor up | More damping | Less effective decoupling at very high frequency: keep some metal capacitance directly in parallel. |
| Minimum load on | Stable at zero load | Wasted current. |
| M_in longer / wider | Lower offset and noise | More input capacitance on the reference filter and on the feedback tap. |
| Feedback tap changed | Output voltage | Loop gain changes with the divider ratio: re-check stability at the lowest and highest tap. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Enable | bias parking, pass gate pulled up | on / off |
| Trim (3–4 b) | feedback tap | output voltage |
| Minimum-load enable (optional) | load switch | minimum load |

## Build order for a new design

1. Size M_pass for full load at the lowest high supply and slow corner with `Vds ≥ 150 mV`.
2. Choose the gate drive: direct from the amplifier, through a buffer, or as a 1 : N mirror (N 10–50: a higher N saves quiescent current but lowers the pass-gate pole).
3. Build the error amplifier (mirror-loaded pair, or a folded cascode for gain at low headroom); check the DC operating point of every stack.
4. Add the load capacitor with its series resistance and the real load model (current steps of the block it feeds).
5. Add the compensation; run the stability analysis (`stb`) at zero, 10 % and 100 % load, at all corners. Target: phase margin above 50°, gain margin above 10 dB.
6. Add a minimum load if the zero-load case fails.
7. Transient: load step and enable ramp; check overshoot against the core-device voltage limit.
8. PSRR from the high supply at 1 MHz, 100 MHz and the clock frequency.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Oscillation only when the load block is asleep | pass-gate pole and output pole too low at light load | `stb` at zero load, minimum load off / on |
| Overshoot at enable | reference filter slow relative to the loop, or pass gate released before the amplifier is biased | enable transient |
| Output voltage depends on which domain is busy | shared reference or shared ground return | PSRR and cross-domain transient |
| Ringing at a few hundred MHz | load capacitor without series damping against route inductance | transient with package / route L |
| Trim step uneven | switch resistance in the tap path carrying current | DC per code |

## Evidence level

- **Standard** (well established for this topology): error amplifier with a dominant pole; PMOS pass with direct, buffered or mirror gate drive; on-chip load capacitor with series damping; a minimum load; tap trim on the feedback string.
- **Inferred** (follows from the structure; confirm for your design): which pole is dominant at each load; the damping role of the series resistance; the trade between gate-drive impedance and quiescent current.
- **Measure first** (depends on process, sizing and rate): loop gain and margins over load and corner, PSRR, load and enable transients, output noise.
