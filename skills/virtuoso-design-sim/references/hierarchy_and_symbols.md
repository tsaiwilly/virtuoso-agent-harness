# Publication-Style Schematics: Functional Hierarchy, Symbols and Layout

One sheet answers one question: the top level "how does the signal flow, who controls whom"; a sub-sheet "how is this function built from devices". Deliver a native schematic you can keep wiring, descend into and netlist, not a separate presentation drawing.

## Before drawing: get the functional boundaries right

1. List the main signal path, where each bias comes from and goes, clocks/controls, feedback and supply domains. Write one line per candidate sub-cell: its function and the signal it hands upward. If you cannot state the function, do not split yet.
2. **Good to split**: a reusable bias generator, identical units used in several places, a gain stage explainable or measurable on its own, a decision circuit, buffer, bank or CMFB. Repeated units share one master; differing sizes, multipliers or code weights stay traceable. No fake arrays of non-identical circuits for layout's sake.
3. **Keep on the same sheet**: a differential pair and its tail, a diode mirror and load serving only that stage, a cross-coupled pair, local compensation or degeneration. If a split adds a row of internal high-impedance nodes and makes the reader flip sheets to follow one current branch, take it back. Decide by function and interface, not device count.
4. For every boundary-crossing line list `parent net → child instance.pin → child net`, direction, width, polarity / active level and supply domain. Every supply, return, bias and bulk/well stays traceable; never merge two supply domains into one VDD. Keep an existing cell's external interface compatible with all its users; confirm scope before restructuring a hierarchy.
5. Place the functional symbols on the top level first, then derive each sub-cell's pin sides and order. Build bottom-up: sub-schematic, check the symbol, then place it in the parent. List every sub-cell you build in the DUT audit `blocks`; no level may use an ideal source, gnd or behavioural model as a functional block.

| Example (list only functions that really exist) | The top level shows | The next level down shows |
|---|---|---|
| CTLE | Differential input → equalizer → output stage; bias and tuning code enter from the side. With one equalizer stage, no forced buffer | Differential pair, loads and source-degeneration R/C on one sheet so zero and poles read; a large switchable R/C bank may be its own cell, both analog terminals and every code weight shown |
| VCO | How core, tuning / band-select bank, bias and isolation buffer relate; mark the bidirectional tank terminals, not a one-way data chain | Positive-feedback pair and cross wires on one sheet, tank ports in pairs; never break feedback to split sheets. A needed inductor missing from the allowed devices is recorded as a gap, never an ideal L in the DUT |
| Multi-stage OP | First stage → second stage → OUT; where compensation returns, which two terminals the CMFB senses and which stage it controls | Local mirror loads stay in their gain stage; a shared reference / bias tree may be its own cell. A simple 5T OTA usually reads better as one sheet |
| Clocked slicer | Preamp, regenerative decision stage and output latch as separate stages, the sampling edge, and which stage gives the valid output | Input pair, regenerative pair and this stage's reset branch on one sheet; evaluate/reset is not a continuous-time OP |

## A symbol is the interface for the reader of the parent sheet

| Function | Shape and pin convention |
|---|---|
| OP / OTA | Right-pointing triangle. Non-inverting at upper left, inverting at lower left, `+` / `−` marked next to them. Single-ended output at the right tip; for fully differential, separate the two right-side pins, label them OUTP/OUTN and keep each traceable along its wire. Supply at the top, return at the bottom; bias, enable and CMFB enter from a free side. If the definition differs, follow the real transfer polarity; never guess from net names. |
| Comparator / slicer | Right-pointing triangle with both input polarities marked, plus a short function name or decision mark so it is not read as a linear OP. Sampling mark only on a real clock pin; edge symbol only for confirmed edge triggering; inversion mark only for falling-edge / active-low. Phase-controlled regenerators: label CLK, CLKB or evaluate/reset. Right side Q, QB or the real name; QB is not a bubble on the Q line. |
| Buffer, logic | Draw known buffers, inverters and gates by their real Boolean function. A bubble means inversion or active-low, not pin decoration. |
| CTLE, VCO, bias, bank, controller | A functional box is usually more honest than a triangle. A CTLE may carry a short frequency-response mark and a VCO an oscillation mark, but text and pin names must still identify it; never imply modes or waveforms that are not implemented. |

Keep one P/N top-bottom order per sheet; mark a real inversion / crossover where it happens. Pin origins sit on the parent's wiring grid; differential pin spacing matches neighbouring symbols. A differential output gets a separate pin stub per contact point; **never draw a fake short from one tip**. Mark control-bus width and direction. Leave room for instance, function and pin names; enlarge the shape rather than shrink text.

**Implementing it in Virtuoso:** read the real terminal list and directions from the checked schematic first. For a triangle, build a new symbol with the installed Bridge symbol builders; do not overlay a triangle on a generated box. For a symbol already in use, check pin origins and orientation: if existing wiring points would move, find the parent sheets and confirm the migration scope; swapping the outline alone is not done.

Below is an **outline and signal-pin geometry example** for a new single-ended OP symbol, in illustrative user units (match the real grid and text width). `+` and `−` are drawing marks, not electrical terminals.

```python
from virtuoso_bridge.virtuoso.symbol import (
    symbol_create_line, symbol_create_label, symbol_create_pin,
)

# Add these operations to the authorized NEW symbol, only after mapping its actual pins.
def op_signal_geometry(noninv, inv, out):
    layer = ("device", "drawing")
    yield symbol_create_line(*layer, [(-1, 1), (1, 0), (-1, -1), (-1, 1)])
    for name, y, sign in [(noninv, 0.5, "+"), (inv, -0.5, "-")]:
        yield symbol_create_line(*layer, [(-1.5, y), (-1, y)])
        yield symbol_create_pin(name, -1.5, y, direction="input",
                                label_x=-1.5, label_y=y+0.125)
        yield symbol_create_label(*layer, -0.875, y, sign, "centerLeft", "R0", "stick", 0.125)
    yield symbol_create_line(*layer, [(1, 0), (1.5, 0)])
    yield symbol_create_pin(out, 1.5, 0, direction="output",
                            label_x=1.5, label_y=0.125, label_justification="centerRight")
```

A complete symbol also needs every real supply/return, bias and other pin, native instance/part labels, and one selection box around the drawing and contact points. Set them with the verified Bridge symbol API and read back `terms`, `pinOrder`, `labels` and `selectionBoxes` from `client.symbol.read_ports(lib, cell)`; compare the order in the schematic and a fresh netlist too. A `termOrder` property or the on-screen arrangement alone does not prove netlisting order. Never run the box generator over a hand-drawn symbol.

## Layout order for every sheet

1. **Main devices first**: fix the reading direction of the sheet and one grid. Main path in on the left, out on the right; differential wires in pairs, matching terminals at the same height. On a leaf sheet place the top and bottom supply rails first, then align the differential branches, loads and tail. Demand mirror symmetry only where the topology is symmetric; do not force fake symmetry on a single-ended readout.
2. **Then leave channels**: estimate spacing from the real symbol bounding boxes, pin stubs and longest labels before routing secondary wires. Bias on one side of the main path, digital controls and clocks grouped in from the other; cross-stage feedback returns along the outside and branches only near the sense point. Mark the index where a bus taps a single bit.
3. **Wires and text last**: main signals use continuous orthogonal wires where possible; within one branch use short T junctions, not ambiguous four-way crossings. When different nets must cross, cross at right angles without a dot, away from pins and bends. No long overlapping wires, wires through devices, labels on top of wires, or text instead of a wire; a real cross-coupling is drawn to the far side and named. Long auxiliary nets may use a short stub + label; the same name only for the same electrical net.
4. **Finish**: a margin around each sheet, one text-size hierarchy (function / instance / pin), text upright and never overlapping. Show only the multipliers, code weights, polarities and phases that convey intent; detailed sizes go in a neighbouring table, not cropped. VDD/VSS and each domain must read without colour.

## Sign off the drawing: the native window, not an imagined picture

- **Top level, fit to page**: at the intended document width or normal zoom, trace input to output and point out where every bias, clock and feedback starts and ends. Functions and differential wires must be recognisable without zooming; if only zooming lets you follow the internal wires, choose another hierarchy.
- **One view per distinct sub-cell**: repeated masters need no extra screenshot, but each distinct master must show its main branch, bulk destination, local mirror or feedback. Add close-ups of dense areas; list any level not captured.
- **The symbol as placed in the parent**: check the real triangle, pin names, P/N, supply and clock wires after placement: readable text, no wire through the outline, no unclear crossing or visual short. For each defect name the instance / net and the fix, then look again; the isolated drawing in the symbol editor is not enough.
  - **Always verify multi-stage OP polarity**: in a single-stage 5T OTA, `M1.G` on the diode-mirror side is `+`; but **in a two-stage Miller OTA the second-stage common-source `M6` adds one inversion (`-1`), so `M2.G` (on the `N1` side) is the true `+` and `M1.G` becomes `−`**. Before drawing `+` / `−` and closing feedback in the parent, multiply `(-1)^k` stage by stage to confirm DC negative feedback.
- **Background first, PNG checks first; `noVNC` only when the user asks to watch**:
  1. **Work that needs no visual check runs headless**: standalone Spectre (long `tran` may use multithreaded `--mode aps`; `dcmatch` and DC `montecarlo` use classic `spectre` only), `export_netlist`, `vb.set_cdf_params`, `dbOpenCellViewByType(... "r")`. No window should pop up.
  2. **Symbols in one pass (`scripts/symbol_gen.py` / `vb.generate_symbol`)**: **top = supply (VDD/VSUP) + input bias currents (`IBIAS*`)**, **bottom = ground (VSS/GND) + output currents**, **left = data / clock (`>` mark) / control inputs**, **right = main outputs**; the shape follows the circuit type: `inv`/`nand`/`nor`, triangles (`ota`/`slicer`/`ctle`), charge-pump current circles (`cp`), VCO sine circle (`vco`), adder `Σ` (`summer`), `PFD`, divider (`div`), dual-path filter (`lpf`).
  3. **Visual checks start from an exported PNG (no window, no focus stealing)**: layout, testbench `note` blocks, pin names and PDK device types (e.g. low-, standard-, high-Vt) via `python <skill>/scripts/export_view_image.py --lib <lib> --cell <cell> --view schematic|symbol --out <file>.png`, checked item by item with `read`; waveforms and eyes from result files with `scripts/wave_plot.py`; Maestro tests, variables and corners with `scripts/maestro_corners.py --show`.
  4. **`noVNC` only when the user asks to watch, or Virtuoso has no `hiExportImage`**: the VNC address (`<host>:<display>`, e.g. `eda.example.com:12`) is in the project `AGENTS.md`; if not, ask once and record it (**never ask for or store the password**). Run `python <vnc-skill>/setup_vnc.py --target <host:display> --ensure` (it installs what is missing; only if it cannot does it print a `VNC_SETUP_MISSING` list — give that to the user and stop, no retry), open it in the built-in `browser` and let the user type the password. Then open read-only with `vb.open_and_fit_schematic(client, lib, cell, view="schematic", mode="r")` (a sheet the user has open is reused, not closed, its edit mode unchanged; never call `geChangeEditMode` on a modified window — it raises a modal dialog). **Typical `cdsParam()` spacing (check per kit)**: gate-facing symmetric groups `Δx = 1.0–1.5`; bulk-facing current-steering switch groups **`Δx >= 2.75–3.25`**; tie short bulk terminals to the rail with short orthogonal wires; pre-check with `schematic_layout_check.py audit --check-annotations`.
  5. **Feedback-path mirroring**: a divider (or feedback block) at the bottom of a PLL top level keeps "in left, out right, VDD top, VSS bottom" inside its symbol; place it in the bottom feedback channel with `"MY"` (not `"R180"`) so the VCO output on the right enters the divider and its output on the left rises to the PFD, **with `VDD` still up and `VSS` down**.
- **Electrical check, separately**: Check & Save every level and review warnings; compare child / parent terminal mapping, every cross-boundary net and a fresh netlist. When re-partitioning an existing design, prove 100% equivalence with `netlist_anatomy` (`equiv`) from `serdes-circuit-anatomy` on `(master, parameters, terminal → equivalent net)` flattened to leaves, before and after. Check geometry with `schematic_layout_check.py audit` and `schematic_layout_check.py route` ([scripts/schematic_layout_check.py](../scripts/schematic_layout_check.py)): no wire through a device, no four-way junction, one symmetry axis. Finally run [scripts/audit_dut.py](../scripts/audit_dut.py) from the DUT root. If only the drawing or only the nets were checked, say which is unverified.
