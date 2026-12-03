# Drawing Publication-Grade Virtuoso Schematics from Paper Figures and Circuit Blueprints

Circuit figures from papers and circuit blueprints (such as a JSON schematic export with a top-level `documents` list) are a good **source of drawing layout and topology ideas**, but they are usually "paper blueprints": no sizes filled in, default three-terminal bulk, or ideal elements. This card says how to apply their best drawing rules, and how to use [scripts/canvas_import_audit.py](../scripts/canvas_import_audit.py) to catch blueprint defects before turning one into a real PDK circuit.

## 1. Golden coordinate and labelling rules

A schematic as clean as a published figure follows five quantitative geometry rules (in Virtuoso user units, with a base snap grid of `0.0625` and `1` visual grid step `= 0.125`):

1. **Fixed column pitch and a central axis of symmetry**:
   - The left and right branches of a single differential or cascode stage are symmetric about a clear axis `x_center` (for example the left branch at `x_c − Δx`, the right branch at `x_c + Δx`, and the tail device or common-mode sense exactly at `x_c`).
   - In multi-branch circuits, adjacent current branches keep an equal pitch (about `0.625 – 1.0` units, i.e. `5–8` visual grid steps). Example: the four split input devices of a recycling folded cascode sit at `x_c − 1.75, x_c − 0.75, x_c + 0.75, x_c + 1.75`, and the folded output branches sit on their own to the right at `x_c + 3.0, x_c + 4.25`, so the main and secondary branches read at a glance.
2. **Strict vertical potential tiers (row tiers)**:
   - From top to bottom, always: `VDD rail across the top` → `PMOS current source / load tier` → `PMOS cascode tier` → `horizontal output / feedback bus channel` → `NMOS cascode / input tier` → `NMOS tail / bottom mirror tier` → `VSS rail across the bottom`. The vertical spacing between tiers is fixed (about `0.75 – 1.25` units), and devices in one tier have exactly the same `y` coordinate.
3. **Labels anchored opposite for mirrored devices (no text over wires)**:
   - For an unmirrored transistor (`R0`, gate to the left, source/drain to the right), put the instance and size labels outside the right edge of the symbol (left-aligned, `centerLeft`). For a horizontally mirrored one (`MY`, gate to the right, source/drain to the left), **mirror the labels to the outside of the left edge (right-aligned, `centerRight`)**. Never squeeze text into the wiring channel between a differential pair or a current mirror.
4. **Long supply rails run through; bias joins locally on short flags (anti-spiderweb rule)**:
   - The main signal path and local differential feedback (cross-coupling, Miller `Cc+Rz`, a local diode strap) **must be drawn as continuous orthogonal wires**, so the reader's eye can trace the signal and its polarity directly.
   - Bias voltages shared by several stages (`VBN1`, `VBP2`, `VCM_REF`) and clock phases (`CLK`, `CLKB`, `PHI1E`) join the gates nearby through **named labels / port flags on short stubs**. Never draw ten long bias wires across the whole sheet that chop the signal path into pieces.
5. **Three-way T junctions only**: every branch of one net uses staggered three-way T junctions (checked automatically by `schematic_layout_check.py audit`); four-way cross junctions on one net are forbidden.

## 2. Forensic check before bringing a paper figure or blueprint into Virtuoso

Whenever you get a circuit-blueprint JSON or a reference figure from a paper, **do not copy it straight into Virtuoso**. Run the offline checker first:

```text
python <skill>/scripts/canvas_import_audit.py critique <downloaded_circuit.json> --strict
```

Build the schematic only after each of these five common blueprint traps is resolved:

| Check | What blueprints usually have | Required fix before it becomes a real Virtuoso DUT |
|---|---|---|
| **1. Default-size trap (`UNSIZED_BLUEPRINT`)** | Most blueprints have no `W/L/m` (every device at the importer's assumed default size, `m=1`) | Find the **core ratios** that make the circuit work (the `1:K` mirror of an RFC, the translinear ratio of a Monticelli stage, the subthreshold `W/L` ratio of a subthreshold reference, the `1:N` of a BGR), then go back to `analog-design-methodology` and compute the real `W, L, nf, m` from the PDK `gm/ID` tables |
| **2. Digitizing polarity slip (`DIGITIZATION_POLARITY_BUG`)** | Converting a hand drawing sometimes turns a PMOS input pair into NMOS symbols (so the PMOS tail current is pushed into an NMOS drain) | Check every branch for current direction (PMOS: source to drain; NMOS: drain to source) and gate control polarity; correct the device types that were swapped |
| **3. Internal ground and ideal elements (`IDEAL_ELEMENT_IN_DUT`)** | `ground` placed directly inside the circuit; ideal current sources, ideal controlled switches or a lossless `k=1` transformer mixed in | Inside the DUT, change every `ground` to an explicit `VSS` port; replace ideal current sources by real mirror branches or an `IBIAS` port; replace ideal switches by real NMOS/PMOS/CMOS transmission gates or bootstrapped switches; give a planar transformer a measured / EM `k = 0.55..0.82` and a finite `Q` |
| **4. Hidden three-terminal bulk (`HIDDEN_3TERM_BULK`)** | Three-terminal drawings hide every NMOS bulk on global ground and every PMOS bulk on global VDD | Confirm `VSB` device by device: in an ordinary single-well process a standard NMOS bulk may only go to `VSS`. A follower with a floating source, the main channel of a bootstrapped switch, or a stacked reference that needs `B=S` must use a **deep-N-well / triple-well** device the PDK explicitly supports, or a dynamic bulk selector |
| **5. Missing start-up and missing common-mode feedback** | Simplified drawings often leave out the start-up circuit and the fully differential CMFB block | Add a start-up branch to every self-biased loop (zero leakage once the loop is up, verified); add a real CMFB sub-cell to every fully differential high-impedance output, and show it in the hierarchy at the top level |

## 3. Turning it into an exact manifest and verifying it

Once every blueprint error is fixed, and the real symbol `pinOffsets` and CDF names of the target PDK have been looked up:

1. Generate a `virtuoso-bridge-exact-schematic-v1` skeleton with `python <skill>/scripts/canvas_import_audit.py manifest <circuit.json> --out <manifest.json> --promote-rails` and fill in the real sizes and wires, or follow the coordinate rules with `SchematicPlanRequest` + `schematic_layout_check.py route` to create a new cell in the writable target library.
2. After building, it must pass three independent sign-offs (see [references/physical_schematic.md](physical_schematic.md) and [references/hierarchy_and_symbols.md](hierarchy_and_symbols.md)): the `audit_dut.py` physical device-list audit, an electrical check of a fresh netlist, and `schematic_layout_check.py audit` plus a review of a native window screenshot.
