# Bandgap and master bias anatomy: current-mode reference, tap trim, one current output per consumer

Device-level map of a common voltage reference, reference buffer and master current generator for a CMOS SerDes PHY. They usually sit in the clock-generator block and feed every lane. Counts and code widths are illustrative ranges. Equations (curvature, trim, noise, loop gain): `analog-design-methodology` (cards `bandgap.md`, `bias_current_reference.md`). What the lanes do with the currents: [references/common/bias_and_level_shift.md](bias_and_level_shift.md).

## Role in the link

One trimmed reference voltage and one reference resistor define every output of the master current generator. The chain is: bandgap core → trim ladder → RC filter → buffer → voltage-to-current converter → mirror outputs. The bandgap's own amplifier needs a bias that exists before the core does (a supply-referred current); the buffer and the converter can take their bias from the core once it runs, or from that same current. IO devices on the high supply throughout, except the level shifters to the core domain.

**Common alternatives:**
- **Current-mode (Banba-style) bandgap (this card)**: PTAT and CTAT currents summed and converted on a resistor; the output level is set by a resistor ratio, so it works below the 1.2 V bandgap voltage and trims by tap.
- **Voltage-mode bandgap (Brokaw cell, or an op-amp forcing two PNP branches)**: output near 1.2 V; fewer resistors, but needs more headroom and trims a resistor in the loop.
- **Subthreshold or resistor-less MOS references**: very low power and area; larger spread, so they need more trim. Fit monitors and always-on circuits better than precision bias.

## Devices and connections

### Bandgap core (current mode)

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| Q1, Q8 | vertical PNP | emitters on the two sense nodes; Q8 through R1 | 1 : 8 | ΔVBE across R1. |
| R1 | unit resistors | sense node → Q8 emitter | — | PTAT current = ΔVBE / R1. |
| R2 (×2) | same unit resistor | each sense node → ground | equal | CTAT current = VBE / R2 in each branch. |
| A1 | amplifier (folded cascode or two-stage) | inputs: the two sense nodes; output: the mirror gate line | — | Makes the two sense nodes equal. |
| Core mirror | cascoded PMOS unit cells | N_p units into each sense node | — | Each branch carries PTAT + CTAT current. |
| Output mirror | the same unit cell, on the same gate line | units → output ladder; → bias outputs; → ready detector | — | Temperature-flat current = PTAT + CTAT; the slope is set by R1 : R2. |
| Output ladder | the same unit resistor, a long chain with 2^k taps | output mirror → ground | — | Output voltage = flat current × R: only resistor **ratios** matter. |
| Trim switches | 2^k switches, one-hot from k bits (4–6) | tap → output node | — | Selects which tap is the output. The switch carries no DC current. |
| Output filter | long resistors + MOS capacitor | — | — | Removes noise before the buffer. |
| Start-up | resistor chain from the supply to a start node; a device driven from the output pulls the start node low; a device on the start node pulls the mirror gate line low | — | — | Forces current until the output exists, then releases. |
| Amplifier bias | resistor from the supply into a diode | — | — | Not derived from the core: it is alive before the core starts. |
| Ready flag | mirror copy into a resistor → RC → Schmitt trigger → level shifter | — | — | Pattern P20. |

**Common options:**
- **Separate PTAT and CTAT loops**: a second amplifier copies VBE onto its own resistor, and each output sums units of both mirrors; the temperature slope is then set per output by the PTAT : CTAT unit mix (keep the same mix on outputs that must track each other). Costs a second loop to stabilise and a second offset term.
- **Outputs with a deliberate temperature slope** (PTAT-only, or another mix) for consumers that need one.

### Reference buffer

Two-stage amplifier in unity gain (output tied to the inverting input), Miller-compensated with a series resistor. Bias as described under "Role in the link"; enabled with the bandgap. The buffered reference feeds the converter, the regulators and any block that needs the voltage.

### Master current generator (voltage to current)

| Device | Connection | Relative size | Function |
|---|---|---|---|
| Input filter | long resistors + MOS capacitor on the buffered reference | — | — |
| Amplifier | single-stage or folded cascode; inputs: filtered reference and the feedback node; output: gate of all units | — | Forces the feedback node to the reference. |
| Feedback branch | N_ref cascoded PMOS units into R_ref to ground (the same unit resistor as elsewhere) | N_ref units = I_ref | I_ref = V_ref / R_ref. |
| Outputs | groups of the same unit, each to **one** consumer | integer multiples of a unit current | One wire per consumer. |
| Dummies | units with the drain on the supply | — | Pattern P16. |
| Ready flag | a few units into a resistor → RC → Schmitt trigger → level shifter | — | Pattern P20. |

Typical consumers: VCO and charge-pump bias, loop and regulator amplifiers, bias ladders, and the bias inputs of each lane or lane group. Count the units of every output against its intended current.

## Critical nodes

1. **The two sense nodes.** High impedance, amplifier inputs: the amplifier offset adds to ΔVBE and is multiplied by the ratio of the output resistance to R1: the largest error term.
2. **The mirror gate line.** Amplifier output that drives many units: the dominant pole of the loop. Compensate to the supply so that the gate follows supply noise and the current does not.
3. **Ladder top.** Low current into a large resistor: sensitive to leakage of the trim switches.
4. **Start node.** Must release fully: a partly-on start-up device adds a current that depends on the supply.
5. **Converter feedback node.** Sets every current on the chip; ground noise between the resistor and the amplifier reference adds directly.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| R1 up | PTAT current down | Temperature slope of the output changes: retune R1 : R2. The ladder ratio keeps the level. |
| R1 : R2 ratio (or the unit mix in the two-loop option) | Temperature slope of the output | In the two-loop option, use the same mix on every output that must track the voltage, or the bias currents get a different slope from the voltage. |
| Trim tap moved | Output level | Slope does not change (same current, different resistance): level trim and slope are separate. |
| Mirror unit L or area up | Less mismatch, less 1/f noise | Larger gate-line capacitance: loop slower; start-up slower. |
| Amplifier input pair area up | Less offset (largest error term) | More input capacitance on high-impedance nodes. |
| Start-up devices stronger | Faster, safer start | More error if the start node does not go fully low. |
| Converter resistor type differs from the consumers' resistors | Currents are constant | Voltages made from them (I × R at the consumer) no longer cancel the resistor corner. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Reference trim (4–6 b) | one-hot tap switches | output level over ±5–10 % in equal steps; level only, not slope |
| Reference enable (through a flag-gated level shifter) | parks the gate line and the amplifier bias (pattern P14); also the reference buffer | off |
| Current-generator enable | parks the unit gate and cascode lines | off |
| Ready flags (outputs) | — | tell the digital side that reference and currents are up |

## Build order for a new design

1. PTAT loop alone (Q1, Q8, R1, ideal amplifier, two branches). Check ΔVBE and the branch current over temperature.
2. Add R2 (or the CTAT loop in the two-loop option); find the R1 : R2 ratio (or the unit mix) that puts the apex near the middle of the temperature range.
3. Replace the ideal amplifier; add the supply-referred bias. Stability of the loop, over temperature and supply.
4. Start-up: ramp the supply slowly and fast, from zero and from a brown-out; all samples of a Monte Carlo run must start.
5. Add the ladder and trim switches; check every tap; leakage at high temperature.
6. Mismatch: `dcmatch` first, then Monte Carlo; the amplifier pair and the mirror units should lead the list.
7. Buffer, then the converter; check that each output current equals its units / N_ref × I_ref.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Output stuck near zero or near VBE | did not start | start-up transient |
| A few Monte Carlo samples far from the rest | second operating point | start-up circuit strength |
| Output moves with supply | amplifier bias is supply-referred and loop gain is low; gate-line compensation to the wrong rail | PSRR, loop gain |
| Level right, slope wrong | R1 : R2 ratio (or PTAT : CTAT mix) | temperature sweep at two trim codes |
| Bias currents drift although the voltage is flat | converter resistor temperature coefficient | current output over temperature |
| Ready flag before the output has settled | flag threshold or RC too small | supply ramp transient |

## Evidence level

- **Standard** (well established for this topology): 1 : 8 PNP pair; PTAT and CTAT currents summed and converted on a ladder of the same unit resistor; one-hot tap trim that moves the level and not the slope; start-up that pulls the mirror gate line; voltage-to-current converter with one output per consumer; ready flags.
- **Inferred** (follows from the structure; confirm for your design): that the output is temperature-flat for the chosen ratio or mix; the noise and PSRR reasons for compensating to the supply; which helper biases must exist before the core starts.
- **Measure first** (depends on process, sizing and rate): output over temperature, supply and trim code; start-up over corners and mismatch; loop stability; output noise; each mirror output.
