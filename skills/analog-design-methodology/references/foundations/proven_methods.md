# Proven IC design methods — and 7 traps to reject

This guide lists proven engineering methods and maps each to the exact offline tool in these skills. Read [references/foundations/circuit_reasoning_engine.md](circuit_reasoning_engine.md) alongside it.

## 1. Methods integrated into your workflow

| Domain | Principle | How to execute it here |
|---|---|---|
| **Topology & role recognition** | Multi-pass DAG recognition: collapse parallel units & dummies first; match exclusive primitives (`diode`, `mos`, `R`, `C`), then composites (`mirror`, `cascode`, `diff pair`, `latch`, `t-gate`), then rank `input_pair` by external-port adjacency and follow signal drains/sources | `netlist_anatomy.py roles <input.scs> <subckt> --flatten` (`serdes-circuit-anatomy`) |
| **Symmetry & layout intent** | Extract symmetric pairs (common-centroid / matched orientation), same-unit groups (unit-ratioed mirrors) and differential nets, and audit asymmetric sizes or bulk ties directly from netlist connectivity | `netlist_anatomy.py constraints <input.scs> <subckt> --flatten` |
| **Hierarchical LVS equivalence** | When refactoring a flat circuit into clean functional subcells (or reusing a proven cell as a template), flatten both to primitive leaves, merge parallel units, and compare the two graphs with the ports as fixed anchors (iterative neighbour-label refinement) | `netlist_anatomy.py equiv <a.scs> <sub1> <b.scs> <sub2>` |
| **Quiescent `(Vds, Vsb)` & interface windows** | Separate `Knobs` (`gm/ID`, `L`, `I_D`, ratios) from solved `Unknowns` (node voltages) and `Derived` widths (`W = I_D / J_D`); verify Stage-1 cascode saturation window against Stage-2 `V_GS` pin and match `V_GS` across mirror-to-CS handoffs | `analog_calc.py dcpath`, `gmid_lut.py`, `analog_calc.py lut` |
| **Nodal AC & pole-pair damping** | Solve `(G + s·C)·v = b` across frequency; check all 0-dB crossings, closed-loop peaking and non-dominant pole-pair damping `ζ = −Re(p)/|p| ≥ 0.707` | `analog_calc.py nodal --mode miller2\|nmc\|rnmc\|tia` |
| **Global screening & Pareto sizing** | Screen `k > 3` grouped knobs with space-filling Morris elementary effects (`mu*` importance, `sigma` interaction); enforce all hard limits across corners before Pareto dominance | `spec_check.py morris`, `spec_check.py sens`, `spec_check.py compare` |
| **Datasheet & statistical signoff** | Bind each metric to an explicit bench, condition matrix, `measured − predicted` check, Clopper-Pearson binomial yield bound, `±3σ` sample-size confidence interval, and bimodal outlier detector | `spec_check.py check`, `spec_check.py pred`, `spec_check.py yield` |
| **Touchstone & link cascade** | Audit `.s2p`/`.s4p` passivity (`σ_max(S) ≤ 1`), reciprocity, and explicit port pairing before computing mixed-mode `Sdd21`/`Sdd11`/`Scd21` and cascading CTLE/FFE/DFE | `serdes_calc.py s4p`, `serdes_calc.py eye`, `serdes_calc.py ber` |
| **Publication-grade schematics** | Separate electrical connectivity from placement/routing; orient mirror gates inward and diff pairs symmetrically; route orthogonally with obstacle buffers, bend/crossing penalties, and **zero 4-way dot junctions** | `schematic_layout_check.py audit` & `route`, `audit_dut.py` (`virtuoso-design-sim`) |

## 2. Seven dangerous traps — NEVER copy these

These are recurring mistakes that pass toy SPICE decks but fail real silicon or corrupt Virtuoso libraries:

1. **Trap 1 — "Always connect MOSFET bulk to source":**
   - *Why it fails silicon:* In standard p-substrate bulk CMOS, all standard NMOS share the grounded p-substrate. Connecting an input-pair or cascode NMOS bulk to its elevated source shorts that node to substrate (or fails DRC/LVS) unless you explicitly instantiate a deep-N-well / triple-well / SOI device and bias its isolating well.
   - *Correct rule:* Standard NMOS bulk → `VSS`; standard PMOS bulk → local N-well (`VDD`, or `S` only if given its own separate N-well meeting well-spacing rules, which adds large well-to-substrate capacitance).
2. **Trap 2 — "If the schematic lacks GND or a voltage/current source, add one":**
   - *Why it fails IC design:* A physical DUT cell (`schematic` + `symbol`) must contain **only** manufacturable PDK transistors, resistors, and capacitors (plus subcells obeying the same rule). Ideal `vdc`, `idc`, `vpulse`, `gnd`, `port`, and `diffstbprobe` exist **exclusively** in `tb_<dut>`. The one exception is the wiring estimate: `analogLib/cap` instances named `CPAR_<net>` with `lvsIgnore = t` on dynamic nodes; they are no functional capacitor and LVS skips them.
3. **Trap 3 — Rebuilding schematics with `"w"` mode or `ddDeleteObj` on live designs:**
   - *Why it fails Virtuoso:* Opening an existing cellview in `"w"` mode wipes every instance and property if the script aborts midway, and breaks open sessions. Always confirm target `lib/cell`, use `create()` only for new cells, and `modify()` for authorized edits.
4. **Trap 4 — Putting external spec boundaries (`CL`, `RL`, `VDD`) inside the optimizer's free knob vector:**
   - *Why it fails verification:* The optimizer "improves" GBW or phase margin by shrinking `CL` or raising `VDD`. External loads, source impedances, supply tolerances, and temperatures are **fixed test conditions**, never tunable DUT knobs.
5. **Trap 5 — Optimizing a single scalar FoM (`GBW · CL / Power`) on DC/AC alone:**
   - *Why it fails:* Unconstrained FoM maximization pushes transistors into deep subthreshold or borderline triode, zeroes out slew rate, ruins settling/ringing, or fails at `SS_125` / `FF_m40`. Always require DC operating-point health + AC/STB + large-signal transient + noise/mismatch + worst-case PVT hard limits **before** comparing objectives.
6. **Trap 6 — Sizing cascodes and multi-stage amps from a single-`VDS` LUT without quiescent node levels:**
   - *Why it fails:* A device compressed to `|VDS| = 120 mV` under a cascode has `3–6×` higher `gds` than at `VDD/2` (`10–15 dB` gain error), and an unverified inter-stage `V_GS` pin pushes cascodes into triode at `.op`. Always check `gm_gds@<low VDS>` and `analog_calc.py dcpath`.
7. **Trap 7 — Assuming `.s4p` port order or claiming 3σ yield from 30 Monte Carlo runs:**
   - *Why it fails:* Touchstone `.s4p` files use both `(1,2)→(3,4)` and `(1,3)→(2,4)` conventions; guessing turns through-loss into crosstalk. And `0/30` Monte Carlo failures proves only `≥ 90.5 %` yield at 95 % confidence, **not** `99.73 %` (`spec_check.py yield`).
