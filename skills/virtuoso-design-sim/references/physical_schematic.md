# Drawing Buildable, Readable Virtuoso Schematics

Deliver three kinds of evidence: the list of masters actually placed in the DUT, a comparison of a fresh netlist against the intended connectivity, and the actual schematic picture. Judge the three separately.

Before drawing, read [references/hierarchy_and_symbols.md](hierarchy_and_symbols.md): first fix the functional hierarchy and the pins that cross boundaries, then the signal flow, symbol shapes and layout of each sheet; at delivery, sign off sheet by sheet with that card.

## First decide what may go into the DUT

| Need | How to draw it in the DUT | How to draw it in the separate tb |
|---|---|---|
| Supply and return | VDD and VSS are real ports with direction / type, and real wires; keep separate supply domains, do not rely on a global ground or node 0 | Supplies and the simulator's ground reference connect to the DUT's rail pins |
| Tail current, bias, reference | Sized physical transistors and mirror branches; if the bias comes from the level above, draw an explicit VBIAS or IREF port and state the contract with the level above | An ideal source may drive that port to test it alone; do not hide it in a DUT sub-cell |
| Resistors, capacitors | Verified, manufacturable PDK resistors/capacitors; confirm terminals, substrate, geometry and CDF read-back | External loads, stimuli and probes as the measurement needs |

In a transistor-level DUT, the only electrical leaf elements allowed anywhere in the hierarchy are verified PDK physical transistors, resistors and capacitors, **with one exception, the wiring-parasitic estimate: on every dynamic node (clock, data, latch internal nodes, oscillator phases, amplifier internal poles, comparator regeneration nodes, fast control lines; DC bias and supply nodes do not need one), place a dummy parasitic capacitor to `VSS` named `CPAR_<net>` with the `lvsIgnore = t` property (`analogLib/cap` + `vb.set_lvs_ignore_cap`)**. When you simulate an extracted view these capacitors are not in the netlist; if you back-annotate DSPF/SPEF parasitics onto the schematic netlist, remove every `CPAR_*` first, or the wiring capacitance is counted twice. Size each one physically with `analog_calc.py parcap` from `analog-design-methodology`, from the total width $\sum W$ of the devices on that node, the contact count and the wire length, so pre-layout simulation reflects layout parasitics to ground, while Calibre / PVS LVS (`auCdl`) ignores them automatically (`audit_dut.py` strictly blocks any ordinary `analogLib/cap` without `lvsIgnore = t`). Do not use any other analogLib ideal functional capacitor / resistor, current source, voltage source, gnd symbol, ideal controlled source, port/probe, switch or behavioural model as a stand-in; a Verilog-A functional model is a different deliverable.

## Lock the connectivity first, then arrange the sheet

1. Fix the confirmed profile, working directory and the single writable target lib/cell/view. Reference sheets are read-only; an existing sheet is changed in place with `modify()` as agreed, or copied to the given name. `create()` is only for a new sheet confirmed not to exist.
2. Look up the real pins, CDF and symbol of each master with `inspect_cell_info.py`; confirm from the process documents that it is a manufacturable device. Record "role → library/cell, real pin → net, size and bulk" in a private working file. Separately list every external pin, its direction, supply domain and bias source. Never infer connectivity from placement coordinates.
3. Pick one drawing method (confirm the local bridge version has that API):
   - **A well-drawn master of the same kind exists**: read its instances, pins, wires, orientations and sizes; keep the skeleton at the authorized destination and change only the named roles. Copying only device coordinates loses the routing; re-verify connectivity after adding or removing branches.
   - **New topology**: in a `SchematicPlanRequest` list `SchematicInstanceSpec.terminals`, the external pins, `DifferentialPairConstraint` and `GridPositionConstraint`; `client.schematic.plan(request)` solves placement offline. Resolve conflicts first; the planner does not draw clear wires for you. In the new target sheet, place by the plan with verified Bridge operations and draw the main paths to the real terminals.
   - **Full geometry already exists**: use the Bridge `schematic-manifest-import.md` and `examples/01_virtuoso/schematic_manifest/` contract. The source manifest holds ports, orientations, bends and junctions; a private process map holds masters, pinMap, measured pinOffsets and CDF. Choose process/cell one by one, confirm the outputLibrary and the scratch cell are in allowed libraries, then `import_manifest(..., overwrite=False, verify=True, validate_masters=True)`. Check port directions after import, not just names.
   - **Only CDL exists**: `spiceIn` is a starting point for connectivity, not for readability. First confirm the hierarchy, pin order, every device map and all output destinations; never use the default ideal R/C mapping. If you cannot confirm them, switch to the new-topology method.

## Example: how to draw a five-transistor OTA

The table is a role template, not an assumption about any PDK's D/G/S/B order. It shows ordinary bulk CMOS; the real body/well connection must follow the process. On paper, first fix two columns and a centre line, leaving enough width for symbols, pin stubs and labels:

| Row / column | Device | Expected nets on drain / gate / source / bulk |
|---|---|---|
| Top left / right | PMOS mirror reference / output | REF, REF, VDD, VDD / OUT, REF, VDD, VDD |
| Middle left / right | NMOS input pair | REF, INP, TAIL, VSS / OUT, INN, TAIL, VSS |
| Bottom centre line | NMOS tail | TAIL, VBIAS, VSS, VSS |

VDD at the top of the sheet, VSS at the bottom; left and right branches vertically aligned, devices of one kind mirrored, and after checking orientation the gates face the intended way. Adjacent drains join with short straight wires, the upper-left diode strap returns on the spot, and the mirror gate wire avoids OUT. The two sources merge on the centre line and then drop to the tail; VBIAS enters from the side. OUT runs to the right; each input pin sits near its gate so polarity reads first — do not make an input wire cross the differential pair just to put all inputs on the left. Multi-stage circuits generally progress left to right by stage, with feedback wires around the outside. This is a schematic reading convention; it does not mean layout matching is done.

Use the symbol pin centres after orientation as wire endpoints, snap to the grid, use horizontal / vertical segments, and leave room for junctions and labels. Draw core signals and local feedback as real wires; remote bias or bulk may use same-name labels bound to a stub. Do not fake a connection by placing text near a wire, and do not turn the whole sheet into a pile of unconnected short labels.

### Five proven layout rules for zero warnings and publication-grade sheets

1. **Place the instances, read back the exact terminal points, then draw multi-bend orthogonal wires (`vb.read_all_term_xy`):**
   Place devices with `create()` first, call `txy = vb.read_all_term_xy(client, lib, cell)` to read straight from Virtuoso OA `dbTransformBBox` the exact pin centre `[x, y]` of each instance after its `R0 / MY / MX / R90` orientation, then use `modify()` with `schematic_create_wire(points, route_style="draw")` to draw orthogonal wires with explicit bends (a two-point `"route"` auto-route can cut straight through device bodies).
2. **`R0` and `MY` channel-axis collinearity:**
   On a MOS symbol the channel terminals (`D / B / S`) sit at `x_inst + dx_ch` (e.g. `+0.25`) in `R0` with gate `G` facing left, and at `x_inst - dx_ch` in `MY` with gate `G` facing right. When devices stacked on one branch need opposite gate directions (for example the lower input device `M1` with its gate facing left to `INP`, and the upper mirror device `M3` with its gate facing right toward the central mirror line), set **`x_MY - dx_ch == x_R0 + dx_ch` (i.e. `x_MY = x_R0 + 2 * dx_ch`)**: the upper and lower `D–D` wire is then **perfectly vertical and collinear, with zero bends**, and the mirror `M3.G–M4.G` joins with one pure horizontal wire in the central corridor.
3. **Bulk (`B`) wiring that avoids accidental shorts and clutter:**
   On most PDKs the `B` pin lies on the same vertical channel axis as `D / S`; a straight wire from `D` through the channel to `S` shorts `D-B-S` together.
   - **Tail, load and output devices whose source is on a supply rail (`S == B == VDD/VSS`)**: from `B` draw a short local L — `0.1875` horizontally outward from the channel, then vertical — straight into that device's own source pin (**no text label, no visual noise**).
   - **Input devices whose source is not on a rail (e.g. a differential pair with `S = TAIL != VSS`)**: on `B` use `schematic_label_instance_term(..., "B", "VSS", cosmetic="clean", extension_length=0.25, bind_label_to_wire=True)` to create a clean bound short stub.
4. **Zero-warning label binding and rail ends (no `not glued` and no `Floating net` warnings):**
   - **Never add a wire label to a net that already has a schematic `pin` (`VDD`, `VSS`, `INP`, `OUT`, etc.)** — the `pin` already shows the red pin name and names the whole wire; a second label only overlaps text.
   - Name internal nodes only with `vb.wire_and_glued_label(points, net, lx, ly)` (it binds the label to the `rbWire` object, and `(lx, ly)` must **lie on a wire segment**, with `"lowerCenter"` / `"centerLeft"`); never pass `nil` or put the point off the wire (that raises `Warning: Name "..." is not glued to any wire` and the net is not actually named).
   - The horizontal `VDD` / `VSS` rails at top and bottom **must stop exactly at the last device branch pin**, never extending past the rightmost branch (that raises `Warning: Floating net "VDD" at ...`).
   - When a low-value physical resistor hits the PDK minimum length `l_min` (`vb.set_cdf_params` reports the callback changed the value), keep `l >= l_min` and reach the target resistance with an integer parallel multiplier `m = 2, 3, 4`.
5. **Leave room for the PDK `cdsParam()` multi-line orange parameter text (`--check-annotations`):**
   On screen, each MOS / R / C shows an orange block of size and value text about `0.85 × 0.65` units to its right or above it. Keep at least **`3.5 – 4.5` user units** between parallel vertical branches, and at least **`1.0 – 1.25` user units** vertically between stacked horizontal `R90` resistors / capacitors (such as a CTLE's `R_S || C_S`), and run `schematic_layout_check.py audit --check-annotations` to confirm zero text overlap.

## Sign off the device list, the electrical check and the drawing separately

1. **Device list**: before drawing, use only approved masters. After building, read back recursively and read-only from the **DUT** root (not the TB) with [scripts/audit_dut.py](../scripts/audit_dut.py). Replace the illustrative IDs below with verified values; `blocks` lists the DUT and every sub-circuit you built, `leaves` lists only physical devices confirmed by the process documents, not a whole library or convenience wrappers.

   ```json
   {"blocks":["Design/Dut"],"leaves":{"Process/NDevice":"transistor","Process/PDevice":"transistor","Process/RDevice":"resistor","Process/CDevice":"capacitor"}}
   ```

   ```text
   python <skill>/scripts/audit_dut.py --lib <lib> --cell <dut> --policy <private-policy.json> --profile <confirmed-profile>
   ```

   An unknown master, an unreadable sub-hierarchy or an empty shell must not pass. Passing only means the read-back schematic matches the list; it does not prove the list itself or the config's view binding is right.
2. **Electrical**: Check & Save succeeds with 0 errors and every warning handled. Generate the symbol and a fresh netlist from the same version; compare only the DUT subtree, checking the view actually selected, leaf/model, pin order, the net grouping of every instance terminal (including bulk, supply domains and differential polarity) and CDF sizes. Catch opens, accidental shorts, connections that bypass VSS to node 0, and substituted models. A PDK model's internal implementation is not an ideal source the designer inserted into the DUT.
3. **Drawing**: capture the named schematic window (not the CIW or the testbench), fit the whole sheet first, then look at dense areas. At normal zoom, can you follow input to output? Are identical branches aligned? Does any wire pass through a device or another pin? Can T junctions be told apart from crossings without a dot? Are names overlapping or cut off? Record each defect as "which role / which wire → what to move", fix it, redo both electrical checks and capture again. If no picture can be obtained, write "drawing not verified"; never claim the sheet is tidy from the netlist.
