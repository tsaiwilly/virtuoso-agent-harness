# DUT creation: Verilog-A or schematic, then symbol

Keep the DUT cell clean: `veriloga`/`schematic` + `symbol` only. Sources, loads, `gnd` and the `maestro` view belong in `tb_<dut_cell>` (see [references/testbench_recipes.md](testbench_recipes.md)).

## A. Verilog-A DUT + shadow DB + symbol (zero-popup order)

Raw `.va` + `master.tag` (even with `ahdlUpdateViewInfo`) lacks `netlist.oa`/`data.dm`/CDF, while `_teExtractLCVInfo` before `symbol` pops up modal `_schDBox`. Use **`scripts/create_veriloga_dut.py`** or **`vb.create_veriloga_cell(client, lib, cell, va_code)`**, which runs the exact popup-free sequence:

`write files + ddUpdateLibList()` → `VerAParseModule` → **create `symbol` FIRST (`schPinListToSymbol`)** → `_teDMOpenCellView` → `_teExtractLCVInfo` → `_teDMCloseCellView(info->fileObj nil)`.

```text
python <skill>/scripts/create_veriloga_dut.py --lib <lib> --cell <cell> --va-file <file.va>
```

## B. Schematic DUT + symbol

1. Follow [references/physical_schematic.md](physical_schematic.md) for the master allowlist, placement, wiring and acceptance. Inspect each actual PDK symbol and CDF via `scripts/inspect_cell_info.py --lib <pdk_lib> --cell <device> --sizing` before placing anything. AnalogLib stimulus and measurement components belong in the testbench.
2. **`pin` vs `wire` rule (CRITICAL)**:
   - `wire(inst1, term1, inst2, term2)` **ONLY connects two `cv~>instances`**. **NEVER pass a schematic pin name to `wire()`** (e.g. `wire("P1", "D", "OUT", "OUT")` fails with `instance not found`).
   - Connect pins by placing `label(inst, term, "OUT")` + `pin("OUT", x, y, "R0", direction="output")` (same net name connects automatically), **or** `pin_at_term("P1", "D", "OUT", direction="output")`:

   ```python
   from virtuoso_bridge.virtuoso.schematic import (
       schematic_create_inst_by_master_name as inst,
       schematic_create_pin as pin,
       schematic_create_pin_at_instance_term as pin_at_term,
       schematic_create_wire_between_instance_terms as wire,
       schematic_label_instance_term as label,
   )
   with client.schematic.create(lib, dut_cell) as sch:
       sch.add(inst(pdk_lib, pdev, "symbol", "MP0", 1.0, 2.0, "R0"))
       sch.add(inst(pdk_lib, ndev, "symbol", "MN0", 1.0, 0.0, "R0"))
       sch.add(wire("MP0", "D", "MN0", "D"))   # instances only!
       sch.add(label("MP0", "D", "OUT"))
       sch.add(pin("OUT", 3.0, 1.0, "R0", direction="output"))
       # Or directly on terminal: sch.add(pin_at_term("MP0", "S", "VDD", direction="input"))
   ```
   - `add_net_label_to_transistor(...)` already creates named stubs on D/G/S/B — avoid mixing redundant vertical `wire(...)` across vertically aligned devices with `add_net_label_to_transistor` (crossing wires can snap a label onto the wrong wire; use `label(..., bind_label_to_wire=True)` if placing stubs near other wires).
   - **Publication-grade polyline flow (`0` warnings)**: place instances first with `create()`, call `txy = vb.read_all_term_xy(client, lib, dut_cell)` to get exact transformed `[x, y]` terminal centers across `R0/MY/R90`, then in `modify()` draw explicit orthogonal polylines with `schematic_create_wire(points, route_style="draw")` and name internal nets with `vb.wire_and_glued_label(points, "N1", lx, ly)` (never add extra wire labels on nets that already have a schematic `pin`, and terminate `VDD`/`VSS` rails right at the last connected leg). Then export the PNG (`scripts/export_view_image.py`, no window opens) and read it ([references/hierarchy_and_symbols.md](hierarchy_and_symbols.md)).
   - **Diode-connected gate-stub trap (`bind_label_to_wire=True`)**: never draw a diode `D -> G` polyline along the gate stub and *also* call `label(inst, "G", net, bind_label_to_wire=True)` on that same gate terminal. `schCreateWire` returns `nil` when an identical collinear wire segment already exists, causing `when(rbWireObj ...)` to silently skip `schCreateWireLabel` and leave the mirror gate net unnamed in the exported netlist. Instead, glue the mirror-gate label directly onto the diode wire with `vb.wire_and_glued_label(...)` and confirm connectivity in the exported netlist (`netlist_anatomy.py show`).
3. **Set parameters headlessly via `vb.set_cdf_params` (NEVER raw `cdf*` SKILL or `"w"` mode)**:
   - `virtuoso_bridge`'s `set_instance_params` requires an open GUI window (`geGetEditCellView()`). Always use `vb.set_cdf_params(client, lib, cell, "MP0", {"w": "1u", "l": "180n"})` instead (headless, validates names, runs callbacks, saves).
   - **NEVER** open an existing schematic with `dbOpenCellViewByType(..., "w")` (wipes all instances to `0`), and **NEVER** invent `cdfGetInstByName` / `cdfSetParam` (they do not exist).
   - **Width: set the finger width and the finger count, not the total width.** On many kits the total width is recomputed as finger width × fingers; setting total width together with the finger count leaves the default finger width and a device several times too small. `vb.set_cdf_params` returns the values that are really stored and raises `ValueError` when a callback changed one you set. After sizing, print `vb.read_cdf_values(client, lib, cell, "M1", [<length>, <finger width>, <fingers>, <total width>])` for every device and compare the total width with the hand design; the exported netlist line (`w=... nf=...`) is the final proof.
4. **Check & Save**: run `rep = client.schematic.check_and_save(lib, dut_cell)` (`rep.check_error_count == 0`), and inspect `rep.diagnostics` to verify any warnings are expected.
5. **Generate a publication-grade symbol on the very first pass (`vb.generate_symbol` / `scripts/symbol_gen.py`).**
   - `vb.generate_symbol(client, lib, dut_cell, style="auto")` (or `python <skill>/scripts/symbol_gen.py --lib <lib> --cell <dut_cell>`) automatically reads schematic terminals and places **Power (`VDD*`, `VSUP*`) + Input Current Sources (`IBIAS*`, `IREF*`) on TOP**, **Ground (`VSS*`, `GND*`) + Sink/Output Current Ports on BOTTOM**, **Data/Differential/Clock (`>` chevron)/Control inputs on LEFT**, and **Functional Voltage/Current Outputs on RIGHT**, drawing standard shapes (`inv`, `nand`, `nor`, `ota`, `slicer`, `ctle`, `cp`, `vco`, `summer`, `pfd`, `div`, `dff`, `lpf`, `box`) on the very first pass so almost no manual rework is needed ([references/hierarchy_and_symbols.md](hierarchy_and_symbols.md)).
   - On every dynamic node of the schematic (clock, data, latch, oscillator phase, internal pole, fast control line; DC bias and supply nets need none), estimate layout wire + finger-strap capacitance to ground via `analog_calc.py parcap` and place an `analogLib/cap` named `CPAR_<net>` to `VSS` configured with **`vb.set_lvs_ignore_cap(client, lib, dut_cell, "CPAR_<net>", "<val>")`** (`lvsIgnore = t`: included in Spectre pre-layout sims, ignored by `auCdl` LVS). This is the only non-PDK element allowed in a DUT. An extracted view does not contain these caps. When parasitics are stitched into the schematic netlist instead (DSPF/SPEF back-annotation), remove the `CPAR_*` caps first, or the wiring is counted twice. Never regenerate over an existing user-owned custom symbol without checking parent wiring.

## C. Make the DUT tunable (design variables)

The design flow changes one size at a time and compares runs. Prepare for that when you build the DUT:

1. Give every size you may tune a **design-variable name** instead of a number, in the parameters you set in step 3 (length and finger width): `vb.set_cdf_params(client, lib, cell, "M1", {"<finger width>": "WF1", "<length>": "L1"})`. The finger count stays a number. Use one variable for each matched group (both input devices share `WF1`; a mirror ratio is set by the finger count or multiplier, not by a second width variable). Check the readback: the total width then reads as an expression such as `WF1*12`.
   Name variables after their role (`RPTAT`, `RTOP`, `WF_IN`, `L_LOAD`), never short generic names (`R1`, `R2`, `C1`, `W`, `L`): a model file can define the same name, case-insensitive, and silently replace your value.
2. Record the baseline values in a JSON file in the work folder, e.g. `base_vars.json`: `{"W1": "10u", "L1": "0.36u", "ITAIL": "50u"}`. Pass it as `variables=` to `vb.setup_maestro(...)` and to `scripts/run_variants.py`.
3. Bias currents, capacitor and resistor values, supply and common-mode voltages in the testbench are variables too (`VDD`, `VCM`, `ITAIL`, `CL`).
4. IF a PDK callback rejects a variable name in a size field (error or a derived parameter stays at `0`): keep the number in the schematic and change sizes with `vb.set_cdf_params` between runs instead (slower, but always works). Record which method the cell uses in `design_state.md`.
5. After any parameter change: `check_and_save` again, and re-read the operating point (S4 gate in [references/results_handoff.md](results_handoff.md)).

## D. Before editing an existing cell

Ask whether to edit in place or copy once to a user-chosen name (unless the user already said). Use `create()` for new cells and `modify()` for edits. Never spawn extra `_v2`/`_v3` copies on your own.
