# Supply monitor (power-on reset) anatomy: own reference, hysteresis comparators, cross-domain valid flags

Device-level map of a common supply monitor for a CMOS SerDes PHY with two supplies: the block that tells each supply domain whether the other one is present. Its two flags gate every level shifter that has a flag input (pattern P13). Counts are illustrative. Comparator and reference equations: `analog-design-methodology` (cards `bandgap.md`, and `ota_5t.md` for the comparator input stage).

## Role in the link

Two supplies arrive in any order: the high supply (IO devices) and the core digital supply. The monitor produces "core supply valid", as a signal in the high-supply domain, and "high supply valid", as a signal in the core domain. Until a flag is true, the level shifters that depend on it hold their safe state, so no bias or switch is driven by an undefined level.

**Common alternatives:**
- **Bandgap-based monitor (this card)**: its own small reference and comparators with hysteresis; accurate thresholds that hold on slow ramps and brown-outs; needs its own start-up.
- **Threshold-voltage-based monitor**: a diode or MOS stack plus a resistor sets the trip point; small and simple, but the threshold spreads with process and temperature by a few hundred millivolts.
- **RC delay only**: releases a fixed time after the supply starts to rise; works only for fast, monotonic ramps and does not catch a brown-out.

## Devices and connections

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| Monitor reference | small bandgap of its own (PNP pair, resistors, mirror) | high supply | small | Works without the main reference, which is enabled later by logic, and at a low supply. |
| Reference amplifier | small amplifier with a supply-referred bias (resistor into a diode) | output → mirror gate line | — | Alive before the reference. |
| Threshold ladder | reference current into a tapped resistor string | taps → RC filters → comparators | — | One threshold per comparator. |
| Start-up | forces current into the reference until it reaches a set level, then releases | start node → mirror gate line | — | Starts the reference; the start node also means "reference not ready". |
| Hold-off | small devices driven by the start node | comparator outputs → "not valid" | small | Both flags read "not valid" until the reference is alive. |
| Supply dividers | equal resistors, supply → ground, one per monitored supply | tap → comparator | ratio = reference level / wanted trip voltage | Scale each supply to the reference level. |
| Comparators (one per supply) | on the high supply; positive feedback in the load (for example a cross-coupled device beside each diode load) for hysteresis; input-pair type chosen for the input level | inputs: divider tap, threshold | — | Two trip points, clean switching on a slow ramp. Check the output polarity by connection. |
| Input protection | series resistor and clamp where a comparator input comes from another domain | — | — | Protects the gate; its leakage enters the trip point. |
| Flag logic | IO gates | "high supply valid" = high comparator; "core supply valid" = core comparator **and** high supply valid | — | The core flag can never be true before the high-supply flag. |
| Down shifter | high-supply flag → core domain | — | — | Crosses the domain; it must work without a valid flag of its own. |

The comparator bias currents come from the monitor's own reference, filtered. A test override that forces both flags valid is a common option.

## Critical nodes

1. **Start node.** Decides when the reference is declared alive. If it stays between the levels, the reference carries an extra current and both flags are held off.
2. **Reference ladder taps.** Thresholds. They are filtered, so they lag the supply ramp: the flags are late on a fast ramp, never early.
3. **Hysteresis element of each comparator.** With too much positive feedback the comparator latches: the trip points are then set by the feedback ratio and by the tail current, not by the input pair alone.
4. **Divider taps and comparator inputs.** High impedance: leakage of protection devices and switches shifts the trip point.
5. **Flag outputs.** They fan out to every flag-gated level shifter: a glitch here toggles every control once. Re-buffer them per consumer group and keep the wiring away from clocks.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Divider tap moved | High-supply trip voltage | Hysteresis in volts at the supply scales with the same ratio. |
| Positive feedback (hysteresis) up | More hysteresis | Too much and the comparator latches: it needs a larger overdrive to switch back; trip points spread with tail current. |
| Ladder current | Both thresholds together | The start-up release level moves with it when it is taken from the same ladder. |
| RC filter on a threshold larger | Less noise on the threshold | Flag later on a fast ramp; check the minimum ramp time that still orders the flags correctly. |
| Start-up pull-down stronger | Start node released earlier | Reference declared alive at a lower output: thresholds not yet settled. |
| Reference simplified for low headroom (fewer cascodes) | Starts at a lower supply | Trip points get a supply term. Acceptable for a monitor, not for a bias reference. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Test override (optional) | flag logic | both flags forced valid |
| (none else) | — | The block has no enable: it must run from the first moment the high supply exists. |

Make the thresholds, the start node and both flags observable for bring-up.

Safe state: while its flag is false, each flag-gated level shifter forces its output to a defined level. Choose each control's safe level so that it means off.

## Build order for a new design

1. Decide the two trip voltages (rising and falling) for each supply from the minimum voltage at which the level shifters and logic of that domain work.
2. Build the reference with a supply-referred amplifier bias and the start-up path. Slow and fast supply ramps, all corners: the reference must come up and the start node must release.
3. Comparator alone: DC sweep of one input up and down; read both trip points; adjust the positive feedback for the wanted hysteresis.
4. Add divider and thresholds; ramp each supply with the other present and absent (four orders); check the flag sequence.
5. Add the hold-off devices and the flag logic; repeat step 4 with a brown-out (supply dips and returns).
6. Monte Carlo on the trip points: the lowest rising trip must stay above the minimum working voltage of the domain.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Flags true while the reference is still rising | hold-off devices missing or start node released too early | ramp transient, start node and thresholds on one plot |
| Flag chatters on a slow ramp | hysteresis smaller than supply noise | DC sweep up and down |
| Flag never returns to false in a brown-out | comparator latched (too much positive feedback) or RC keeps the threshold up | brown-out transient |
| Core flag true with the high supply absent | flag logic powered from the wrong domain | supply-order matrix of step 4 |
| Trip point moves with temperature | monitor reference not temperature-flat (simplified mirror, resistor ratio) | temperature sweep of the thresholds |

## Evidence level

- **Standard** (well established for this topology): a monitor reference separate from the main one; comparators with hysteresis; each supply scaled to the reference by a divider; hold-off until the reference is alive; core flag gated by the high-supply flag; flag-gated level shifters with a defined safe state.
- **Inferred** (follows from the structure; confirm for your design): hysteresis size and the latching behaviour; comparator signs; the lag caused by the threshold filters.
- **Measure first** (depends on process, sizing and rate): rising and falling trip points over corners and mismatch, flag order for all supply sequences and ramp rates, brown-out behaviour, start-up of the monitor reference.
