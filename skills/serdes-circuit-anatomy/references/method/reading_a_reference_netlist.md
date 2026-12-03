# How to study a reference netlist and turn it into an anatomy card

Use this when the user gives you a design they are authorised to share with you (a Spectre netlist exported from the schematic) and asks what it does, or asks you to build something similar.

## Rules

1. **Read only.** Work on an exported netlist file. Do not open the source library for edit, do not run Check and Save, copy, or refactor on it.
2. **Three columns of truth.** Write every statement under one of: **observed** (a connection you can point to), **inferred** (function you conclude from the shape), **to measure** (gain, sign, timing, margin). A cell name or net name proves nothing.
3. **Nothing private leaves the workspace.** In notes that may be shared and in any skill file: use role names (`M_in`, `I_tail`, `summing node`), ratios and ranges. Exact unit, finger and segment counts belong in the user's private notes only: a handful of them is enough to recognise a design. Leave out library names, cell names, net names, model names, absolute dimensions, paths and the design's quirks.
4. **Positive and negative paths together.** In a differential block trace both sides at each step; a difference between the two sides is either an error or the key feature.

## Tool

`scripts/netlist_anatomy.py` (Python standard library only, reads the file, writes nothing):

| Step | Command | What you get |
|---|---|---|
| 1 | `python scripts/netlist_anatomy.py list input.scs` | every subcircuit with its masters; add `--grep ctle` to filter |
| 2 | `python scripts/netlist_anatomy.py tree input.scs <top> --depth 3` | hierarchy and instance counts |
| 3 | `python scripts/netlist_anatomy.py show input.scs <block>` | compact device list: W, L, fingers, multipliers; arrays and resistor chains collapsed; dummies hidden |
| 4 | `python scripts/netlist_anatomy.py nets input.scs <block> --min 4` | nets ordered by number of terminals: bias nets (many gates) and summing nodes (many drains) are marked |
| 5 | `python scripts/netlist_anatomy.py find input.scs <block>` | recognised shapes: differential pair, mirror, diode, cross-coupled pair, stack, inverter, pass switch, dummy |
| 6 | `python scripts/netlist_anatomy.py count input.scs <bias block> --master <unit cell>` | how many unit cells feed each node = the design ratios |
| 7 | `python scripts/netlist_anatomy.py roles input.scs <block> --flatten` | role of each group from its wiring: input pairs, cross-coupled pairs (their gates are outputs), mirrors, cascodes, switches across a pair, off devices, latches, inverters, t-gates, series RC; plus the high-Z node and NMOS bulk audit. Transistors that fit no pattern are listed under "No Label": name their role yourself |
| 8 | `python scripts/netlist_anatomy.py constraints input.scs <block> --flatten` | matched pairs: first the ones the wiring proves, then every equal device, passive or unit cell that sits mirror-image on the nets found so far (loads, cascodes, mirrors behind cascodes); last, ports named as a pair, marked "confirm". Without `--flatten` a block made of cells is paired cell by cell. Also mirror groups, devices on the axis, mirror-image nets. Unequal devices in a pair position are a warning; devices it could not pair or decide are listed by name. Evidence for your constraint list, not the list itself |
| 9 | `python scripts/netlist_anatomy.py equiv a.scs <sub1> b.scs <sub2>` | port-anchored Weisfeiler-Lehman LVS equivalence check after hierarchical refactoring |

The top level of a file (instances outside any subcircuit) is named `TOP`. If device masters have unusual names, pass `--nmos`, `--pmos` (regular expressions) and `--supply`.

## Procedure

1. **Hierarchy first.** `tree` on the top cell, depth 3. Write the block list. Mark which blocks are analog (few large devices, resistors, unit arrays) and which are logic (inverters, transmission gates, standard cells).
2. **Supplies and domains.** In the top cell, list every supply net and which blocks it feeds. Find the regulators and level shifters: they tell you the domain boundaries.
3. **Signal path.** Start at the differential input pins. `nets --net <pin>` shows what each pin drives. Follow gate → drain → next gate until the output pins. Write one line per stage.
4. **Per analog block, in this order:**
   - `show`: read the signal devices first (short L, many fingers), then bias devices (long L), then switches.
   - `find`: note pairs, mirrors, cross-coupled pairs. A "pair" whose gates are logic signals is a selector, not an amplifier.
   - `nets`: the nets with most drains are the summing or output nodes; the nets with most gates are bias or control.
   - `count` on each unit cell: write the ratios (for example tail : load : auxiliary).
   - Ideal capacitors with odd values are wire estimates: sort them by value; the largest mark the designer's critical nodes.
5. **Controls.** For every bus port of the block, find the devices its bits reach (through decoders and level shifters). Write: bits → device → what it changes.
6. **Match to patterns.** Compare with [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md). Most analog blocks are two or three of those patterns.
7. **Write the card** with the eight fixed sections (below). Put every unproven statement under "Evidence level". Add a "Common alternatives" line under "Role in the link" so the card does not read as the only way to build the block.
8. **Plan measurements.** For each "inferred" line, name the simulation that would confirm it (DC operating point, AC gain and sign, transient step). Run them in the user's test library only, with `virtuoso-design-sim`.

## Reading mistakes to check for before you write a card

| Mistake | Why it happens | Check |
|---|---|---|
| "Each unit has its own resistor (or node)" | N parallel elements on one shared node look like N private elements | `nets --net <node between element and device>`: a node shared by the whole group is one group element, not N private ones |
| "Two cells with similar names or the same destination are the same" | names and destinations match, contents differ | `show` both cells and compare ports and device count line by line |
| "A current is injected into one node" | only the source path was traced | look for a sink path into the same pair of nodes, and which switch type steers each |
| "A cell's size parameter scales all its devices" | only the instance parameter was read | `show` the cell and check which devices the parameter reaches |
| "A node has only gate and wire capacitance" | explicit capacitor units sit in a sub-cell | `nets --net <node>` and count capacitor masters on it |
| Code weights read from `show` | `show` collapses identical units even when their control bits differ | `count --master <unit>` and group by control pin and destination branch |
| A shape missing from `find` | `find` reports only devices of the block you name | run `find` on the sub-block as well |
| "This amplifier has no feedback" | the loop is closed by a wire in the parent cell (pattern P17) | `show` the parent and look for a net on two pins of the same instance |
| "The block is complete" | a key element is not a schematic device (inductor, line, package): only pins show it | list pins that reach the top level without a device; ask for the model that belongs there |
| A capacitor read as one element | two capacitors in series with a biased middle node act as a divider | `nets --net <middle node>`: a resistor to a bias voltage means the DC voltage is across one of them only |
| "A pin's name tells which signal reaches it" | pin names on an instance can be swapped in the parent | in the parent, trace which net reaches which pin; inside, which output that pin sets. A loop sign also needs the sign of every block in the loop: simulate it |
| "Enables listed in order form a sequence" | a sensible order of pins looks like a sequencer | look for a counter, delay or state element. Without one, write "usage order" and the truth table of every derived enable, for every state |
| "A net on two pins of one instance is a loop" | the search for pattern P17 also returns a control on two inputs, or two outputs tied together | check the pin directions: output (or feedback node) to input or gate line |
| "Every instance of a function is built the same way" | one instance was read and assumed for all | list every instance (for example each supply crossing) with its cell type and whether it has the feature (flag pin, filter, dummy) |
| "A series resistor to a pin means a filtered or observed line" | a resistor to a pin was found in the block | follow the pin to the top and count the capacitors really on the net |
| "A ladder tap is a fixed offset" | taps were read as offsets | a ladder across a voltage gives fractions of it: write the tap ratios from the unit counts |

For every differential path write down two quantities, the differential one and the common-mode one. Verify one control at a time before you combine controls that interact (for example two codes that both move the same pole).

## Reading device sizes without the process file

| What you see | What it tells you |
|---|---|
| L = minimum, many fingers | signal path, speed-critical |
| L slightly above minimum (up to about 2×) on a pair | matching or gain traded against speed |
| L = 3× minimum or more | current source, mirror, or a deliberately weak device (park, keeper, delay) |
| IO (thick-oxide) device | on the high supply: current source, regulator, switch that must stand the high voltage, or bias |
| Two or three identical devices in series, shared gate | long effective L built from short units (matching, and reuse of one unit) |
| Width ratio between two stages | fan-out; 2 to 4 on a clock or data path |
| Same master repeated N times with different nets | unit array: N is a ratio, compare the group sizes |
| Device with all terminals on one net, or drain = source | dummy, or a MOS capacitor if gate differs |

## Fixed sections of an anatomy card

```
## Role in the link
## Devices and connections
## Critical nodes
## How the devices affect each other
## Controls
## Build order for a new design
## Checks and failure signs
## Evidence level
```

- "Devices and connections": a table with device, type, connection (drain / gate / source), relative size, function.
- "How the devices affect each other": a table with change, direct effect, side effect on other devices. This is the most valuable section: fill it for every signal device and every tunable element.
- "Evidence level": a three-rung ladder. In a card you write from a netlist: **Observed** (a connection you can point to), **Inferred** (function deduced from the structure), **Measure first** (gain, sign, timing, margins). The cards shipped with this skill describe representative topologies, so their first rung is **Standard** (well established for the topology) instead of Observed.

## Using a card for a new design

1. Read the chain map of the part you work on ([references/tx/tx_chain_map.md](../tx/tx_chain_map.md), [references/rx/rx_chain_map.md](../rx/rx_chain_map.md) or [references/pll/pll_chain_map.md](../pll/pll_chain_map.md)): find your block and its neighbours in "Coupling between blocks".
2. Read the block card, including its "Common alternatives", and pick the topology that fits your spec. Copy its device table into `design_state.md` (template in `analog-design-methodology`) with your own names and an empty size column.
3. Get sizes from the methodology card of the same block (equations, calculators). The anatomy card gives roles, ratios and order, not absolute sizes: sizes do not transfer between processes or data rates.
4. Follow "Build order" one step at a time; after each step run the check that step names.
5. When a result is wrong, look up the sign in "Checks and failure signs", then the device in "How the devices affect each other".
