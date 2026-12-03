# Clock distribution driver anatomy: unit-sliced, series-resistor I/Q line driver

Device-level map of a common clock distribution driver for a half-rate CMOS SerDes: the block that sends the four half-rate clock phases from the clock generator to the lanes. Counts are illustrative ranges. Swing, impedance and jitter budgets: `analog-design-methodology` (cards `clocking_datapath_timing.md`, `tx_ffe_driver.md` for the resistance split).

## Role in the link

Takes the four CMOS phases from the output divider (see [references/pll/pll_dividers_anatomy.md](pll_dividers_anatomy.md)) and drives long I/Q line pairs, typically one per group of lanes. Each lane taps the line with its clock receiver, high-impedance or terminated (see [references/tx/tx_clock_path_dcc.md](../tx/tx_clock_path_dcc.md)). The driver sets the source impedance and the swing on the line.

**Common alternatives:**
- **CMOS unit drivers with series resistors (this card)**: source-terminated, rail-to-rail swing, easy high-impedance state; supply noise on the driver becomes jitter.
- **CML drivers with resistive loads**: constant current, low swing, little supply sensitivity; the lane needs a CML or AC-coupled receiver and the static power is higher.
- **Repeated inverter chains or a buffered tree**: no line termination; fits short distances and few lanes. Very high rates can use resonant (inductively tuned) or injection-locked distribution instead.

## Devices and connections

### Organisation

| Level | Content |
|---|---|
| Driver blocks | one per lane group (or per side), each with its own enable; all take the same four input phases |
| Inside a block | N unit drivers per phase pair (N set by the source-impedance target), all in parallel on the line |
| Supply | a quiet, well-decoupled supply sized for the line current: a dedicated regulator is common; sharing one with the PLL needs a supply-noise budget |

### One unit driver (one phase pair)

| Stage | Device | Connection | Relative size | Function |
|---|---|---|---|---|
| Input inverter (x2) | core, low-Vt flavour, Lmin | phase → internal node | small | Isolates the unit from the shared input wire. |
| Split gates | separate pull-up and pull-down gate lines per phase: through transmission gates, or from a NAND / NOR pre-driver (a tri-state stage) | internal node → pull-up gate line and pull-down gate line | — | Each output device can be turned off on its own. |
| Park devices | minimum devices | pull-up gate line → supply; pull-down gate line → ground, when disabled | — | Both output devices off: the unit is high impedance (pattern P14). Give all four gate lines the same load (pattern P16). |
| Output stage (x2) | PMOS group and NMOS group on one node | drains → series resistor | sized so the switch is the smaller share of the source impedance | Switch. |
| Series resistor (x2) | poly, one group element per output stage | output node → line | the larger share of the source impedance | Most of the source impedance; isolates the switch from the line. |

Count the inversions from the input phase to the line, so the phase labels at the lanes are right.

### Line model

A series metal resistor per phase between the driver output and the line pin, and written capacitors on each output (pattern P15). The line itself and the lane taps are outside this block: add their model before judging edge rate and I/Q spacing.

## Critical nodes

1. **Driver outputs / line.** The N units in parallel and their series resistors set the source impedance; the output capacitance and the line set the edge rate that every lane receives.
2. **Pull-up and pull-down gate lines.** Driven through the split gates: their RC and the park devices' off-capacitance set the delay of the unit, and it must be equal for the four phases.
3. **Shared input wires.** Blocks × units hang on every phase: the load that the output divider sees, enabled or not.
4. **Driver supply.** The full line current is drawn at the clock rate: ripple here is jitter for all lanes, and anything else on this supply couples into the lane clocks.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Unit count N | Source impedance and swing | Every unit adds an input inverter to the shared input wire, enabled or not: a disabled block still costs input capacitance. |
| Series resistor larger share | More linear, less dependence on supply and corner | Output devices must be wider for the same total: more gate load on the split gates. |
| Output device wider | Lower switch resistance | Slower gate lines unless the input inverter and the split gates grow too; more crowbar current. |
| Split-gate width up | Faster gate lines | More load on the input inverter; more feedthrough when parked. |
| One block disabled | That lane group gets no clock | Line of the other group unchanged; the shared input wire load stays. |
| Driver supply level | Swing on the line | Delay of the driver changes with it: supply noise becomes jitter. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Driver enable, one per block | split gates and park devices of all units of the block | 1 = block on; 0 = high impedance |
| Driver supply enable and trim (if regulated) | supply level | swing and delay |
| Impedance code (optional) | enables of unit groups | source impedance and swing; each code changes the delay, so recheck the lane phase |

The enable crosses from the core supply into the driver domain through a level shifter with a safe state (pattern P13). A fixed unit count with no impedance code is the simplest choice: the impedance is then set by N and the resistor.

## Build order for a new design

1. Decide the line impedance and the swing the lane receivers need; get the source impedance target.
2. Split it between series resistor and switch (start with the resistor as the larger share), then divide by the unit count.
3. Build one unit; DC: output resistance for pull-up and pull-down separately, at mid-swing.
4. Add split gates and park devices; check the disabled unit is high impedance and leaks nothing into the line.
5. Assemble a block; add the line model and one tap load per lane; transient: swing, edge rate, duty and I/Q spacing at the first and the last tap.
6. Supply ripple with the real supply (regulator or shared rail) and decoupling; jitter from supply noise.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Duty error on the line | pull-up and pull-down resistance unequal | step 3 |
| I/Q spacing differs between lanes | unequal tap loads or line segments | compare first and last tap |
| Reflections, ringing at the taps | source impedance far from the line impedance | transient with the line model; vary the unit count |
| Clock present on a disabled group | park devices too weak against split-gate feedthrough | disabled-state transient |
| Jitter that follows data activity | driver supply shared with other circuits or weakly decoupled | supply ripple spectrum |

## Evidence level

- **Standard** (well established for this topology): unit drivers in parallel with series resistors as a source-terminated line driver; split gate lines with park devices for a high-impedance state; equal loads on the gate lines; a quiet, well-decoupled driver supply.
- **Inferred** (follows from the structure; confirm for your design): the impedance target and the resistor share; the number of lane groups per driver block.
- **Measure first** (depends on process, sizing and rate): output resistance (up and down), swing and edge rate at each tap, duty and I/Q spacing along the line, supply-induced jitter.
