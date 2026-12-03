# Slicer anatomy: dynamic slicer with reference input pairs, the first DFE tap and the reference DACs

Device-level map of a common slicer topology for a half-rate CMOS SerDes: a dynamic slicer whose input stage sums the data pair with reference pairs (drawn as a double-tail), the common ways to close the first DFE tap, and the DACs that make the level, first-tap and offset voltages. Equations (regeneration time, BER): `analog-design-methodology` (cards `slicer_ber.md`, `comparator_strongarm.md`, `dynamic_comparators_senseamp.md`).

## Role in the link

Slicers hang on the two summer outputs: **data**, **edge** (for a CDR with edge samples) and **error** (for adaptation). Some designs share one roaming error slicer over the phases, and a baud-rate CDR needs no edge slicers. In a half-rate receiver the first-tap decision of one parity always comes from the other parity, so the first-tap loop runs between the even and odd slicers. Clock = half-rate true and complement.

**Common alternatives:**
- **StrongARM** (single stage): input pairs under a clocked cross-coupled latch with one tail. Fewest devices and lowest clock load; input pair and latch share one current, so offset, kickback and regeneration speed trade against each other, and four stacked devices need headroom.
- **Double-tail** (drawn below): an integrating input stage and a separate latch stage, each with its own clocked tail. Works at a lower supply, takes extra reference pairs easily and kicks back less; needs both clock phases and more clock load.
- **Preamplifier + latch**: a static (CML) preamplifier sums data and references continuously and a separate clocked latch resolves its output. Continuous input tracking and good sensitivity, at the cost of static current.

**First-tap options** (equal choices, see "First tap: three common forms" below): a **switched reference** on an auxiliary input pair of the slicer; a fast **current into the summer** steered by the previous decision; or **speculative** (loop-unrolled): two slicers per parity with fixed thresholds `+h1` and `−h1`, and the previous decision selects one result after the latch. Speculation removes the 1-UI feedback loop and doubles the slicers and their clock load.

## Devices and connections

**Stage 1: integrating input stage with reference pairs.** Two output nodes `int+`, `int−`, precharged high. Each pair is NMOS with a clocked tail:

| Device pair | Gates | Relative width | Function |
|---|---|---|---|
| M_d± | summer output | 1 (unit for the others) | Data input. |
| M_h0± | level reference ± (from a DAC) | ≈ 1 | Decision threshold shift: zero for the data slicer, ± target level for the error slicer. |
| M_h1± | first-tap reference, selected each bit (switched reference) or fixed at `±h1` (speculative); absent when the first tap is a summer current | ≈ 1 | First DFE tap. |
| M_os± | offset reference ± | a fraction (1/4–1/2) | Offset cancel. |

Polarity: the positive data device and the negative reference devices share a node, so each reference subtracts from the data in differential terms.

| Device | Connection | Function |
|---|---|---|
| M_t1 (NMOS, gate = clock), one per pair or shared | pair sources → ground | Starts the integration at the clock edge. Separate tails keep the data-pair current fixed when reference levels change. |
| M_pre± (PMOS, gate = clock) | supply → `int±` | Precharge high while the clock is low. |

**Stage 2: regeneration latch.**

| Device | Connection | Function |
|---|---|---|
| M_xp± / M_xn± (cross-coupled inverters) | on `out±` | Regeneration. |
| M_t2 (PMOS, gate = clock complement) | supply → latch PMOS sources | Turns the latch on during evaluation. |
| M_r± (NMOS, gate = `int±`) | `out±` → ground | Hold `out±` low while `int±` are high; as `int±` fall at different rates, the faster side is released first and the latch regenerates. |

**Output stage and decision feedback.**

| Device | Connection | Function |
|---|---|---|
| SR latch (NOR pair for outputs that reset low) | `out±` → `q`, `qb` | Holds the NRZ decision through the reset phase. |
| Feedback buffer, small | decision → the first-tap input of the other parity (select switches, a summer tap switch, or the selection mux) | Fast first-tap feedback: take the decision from the earliest node where it is valid. |

**First tap: three common forms** (pick one; each must act inside 1 UI minus the regeneration time and the sampling aperture):

| Form | How the previous decision acts | What must settle | Cost |
|---|---|---|---|
| Switched reference | selects `+Vh1` or `−Vh1` for the M_h1 gates through pass gates (NMOS or transmission gate, one per level and side) | the M_h1 gates | each slicer switches charge on the reference lines every bit: buffer and decouple them |
| Current into the summer | steers a tap current (as in a summer tap cell) into the summer output of the other parity | the summer output | the summing node must settle well inside 1 UI; one more cell loads it |
| Speculative (loop-unrolled) | selects the result of the `+h1` or the `−h1` slicer after the latch | only the selection mux | twice the slicers and their clock load; the selection adds output delay |

Switched-reference form: write the select-switch states for every latch phase, reset included. At most one switch per side may be on, or the two reference lines are joined; with both off, the M_h1 gate holds the selected level on its capacitance. A **settling aid** (equalise the two M_h1 gates, precharge them to the common mode, or use speculation instead) makes each selection start from the middle, so settling is half the step and does not depend on the previous bit.

| Device | Connection | Function |
|---|---|---|
| Enable switches | connect M_h0 / M_h1 gates to the DAC references, or to the common-mode voltage when the feature is off | Feature off = zero differential contribution, same common-mode current. |

**Reference DACs (level, first tap, offset).** Each reference comes from a DAC (4–8 bits typical) with a buffered differential output `+V`, `−V` centred on the common mode (pattern P12 in [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md)): for example a resistor string with a regulated midpoint, two complementary DACs, or a resistor DAC plus buffers. Its output impedance must be low enough for the charge that the slicers switch on the line each bit.

## Critical nodes

1. **Latch outputs `out±`.** Regeneration time constant = C(out) / gm(M_xn + M_xp). Loaded by: both cross-coupled pairs, M_r, SR-latch inputs, feedback buffer.
2. **Integration nodes `int±`.** Their discharge slope sets the gain into the latch. More capacitance = longer integration and lower noise, but more delay. Loaded by all input pairs, the precharge devices and M_r gates.
3. **The node where the first tap closes**: the M_h1 gates (switched reference), the summer output (current into the summer) or the selection mux (speculative). The loop is decision → buffer → that node → next decision; it must settle inside 1 UI minus the regeneration time and the sampling aperture.
4. **Reference lines `±Vh1`, `±Vh0`.** Every slicer switches charge on and off these lines each bit; they need a buffer and local decoupling.
5. **Clock and clock complement.** The evaluation edge is the sampling instant; skew between the two stage clocks adds delay or offset.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| M_d wider | More input gm, lower input-referred noise and offset | More load on the summer and more kickback; M_h0, M_h1, M_os must scale to keep the same reference-to-input ratio. |
| M_h1 : M_d width ratio | Tap gain ≈ ratio × `Vh1` | Ratio 1 means `Vh1` in volts equals the tap amplitude at the summer output. |
| Stage-1 tail wider | `int±` fall faster: less delay | Shorter integration: more noise, less gain into the latch. |
| Capacitance on `int±` up | Longer integration, lower noise | More delay; slower clock-to-output. |
| M_xn / M_xp wider | Faster regeneration | More capacitance on `out±` and more clock load on M_t2. |
| M_r wider | Passes the `int` difference more strongly | More capacitance on `int±`. |
| Select switches wider (switched reference) | Faster first-tap settling | More charge drawn from the `±Vh1` lines each bit: larger ripple on them. |
| Feedback buffer wider | Faster first-tap loop | More load on the latch outputs of the slicer that produces the decision. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| h1 DAC code | `±Vh1` (or the first-tap current) | first-tap weight |
| h0 DAC code | `±Vh0` | error-slicer level (data slicer: off) |
| Offset DAC code, one per slicer | `±Vos` | offset |
| h0 / h1 enable | reference switches | feature on, or gates tied to common mode |
| Slicer enable | clock gating (NAND / NOR on the two clock phases) + output pull devices | power-down with defined outputs |

## Build order for a new design

1. Size M_d from the input-referred noise and offset budget. Give M_h0 and M_h1 the same size and M_os a fraction of it.
2. Size the stage-1 tail and the `int` capacitance for the integration gain at the target rate; then size the latch for a regeneration time constant below 1/10 of the evaluation time.
3. Build the clocks: clock and complement with low skew.
4. Transient with a small DC input: find the input that gives a metastable output; that is the offset. Check kickback into a model of the summer output impedance.
5. Add the SR latch; check that `q` holds through the reset phase.
6. Build the even/odd pair with the chosen first-tap form. Close the first-tap loop with ideal references; measure the delay from the clock edge to the settled first-tap node. Target: below 0.7 UI.
7. Replace ideal references with the DAC + buffer; measure ripple on the `±Vh1` and `±Vh0` lines with PRBS data. Target: below 5 % of `Vh1`.
8. Add dummy clock loads so that every clock phase has the same load (pattern P16).

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| First tap weaker at full rate than at low rate | first-tap node not settled: select switch too small, reference impedance too high, or summing node too slow (current form) | transient of the first-tap node |
| Offset depends on the previous bit | M_h1 gate not reset between decisions (no settling aid, or one too small or badly timed) | two-bit pattern test |
| Reference lines dip at every clock edge | select switches overlap (both on) in some latch phase | transient of `±Vh1` through every latch phase |
| Decision errors only near 0101 patterns | regeneration too slow or SR latch too slow to flip | metastability sweep |
| Noise on the summer output at clock edges | kickback from the input-pair drains (M_d too wide, no isolation) | summer output transient |
| Error slicer level drifts | reference DAC output (midpoint loop or buffer) slow or under-decoupled | DAC code step |

## Evidence level

- **Standard** (well established for this topology): data and reference pairs summed in the first stage of a dynamic slicer; width ratio sets each reference's gain; double-tail split of integration and regeneration; SR latch for NRZ output; first tap as a switched reference, a current into the summer or a speculative pair; level, first-tap and offset voltages from DACs centred on the common mode (P12).
- **Inferred** (follows from the structure; confirm for your design): which first-tap form and settling aid your loop needs; the select-switch states in every latch phase; how much of 1 UI the first-tap loop may use in your clocking.
- **Measure first** (depends on process, sizing and rate): offset, sensitivity, noise, regeneration time, first-tap loop delay, kickback, reference ripple.
