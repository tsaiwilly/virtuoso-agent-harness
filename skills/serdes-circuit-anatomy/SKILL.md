---
name: serdes-circuit-anatomy
description: "Use when you need the transistor-level structure of a SerDes TX, RX or clock-generator (PLL) block: which device does what, how devices are connected, which nodes are critical, how one device affects the others, what each control code moves; when studying a reference netlist; or before building a similar or new block (SST driver, serializer, clock receiver, duty-cycle corrector, CTLE, DFE summer, slicer, phase interpolator, termination, LC VCO, capacitor bank, varactor, charge pump, PFD, loop filter, frequency divider, clock driver, bandgap, master bias, power-on reset, LDO, level shifter)."
---

# SerDes circuit anatomy

Transistor-level maps of a representative half-rate CMOS SerDes lane (TX, RX) and its LC-PLL clock generator (with reference, master bias and supply monitor), for roughly 10–32 Gb/s links. Each card shows one common topology, says what is standard and what is a design choice, and names the main alternatives. Counts are illustrative or given as ranges; the content is the roles, connections, critical nodes, side effects, controls, build order and failure signs.

## What this skill is and is not

| Question | Where |
|---|---|
| Which transistor does what? What is connected to what? What moves if I change this device? | **this skill** |
| How do I read a netlist I am authorised to study? | **this skill**: [references/method/reading_a_reference_netlist.md](references/method/reading_a_reference_netlist.md) |
| Equations, sizing steps, calculators, spec checking | `analog-design-methodology` |
| Creating schematics, running Maestro or Spectre | `virtuoso-design-sim` |

Sizes in the cards are **relative and symbolic** (ratios, unit-count symbols such as `N_u` with typical ranges, multiples of minimum length). Get absolute sizes from the methodology skill for your process and data rate.

## Rules

1. Read the chain map of the part you work on (TX, RX or clock generator) before a block card.
2. A card describes a representative topology: connections, ratios and typical ranges, not the measurements of any one design. Gain, sign, timing and margins are **not** proven by a card: each card ends with a confidence ladder (**Standard** / **Inferred** / **Measure first**). Simulate before you rely on an inferred or measure-first statement.
3. When you change one device, open "How the devices affect each other" in its card and re-check every device listed in the side-effect column. Then open "Coupling between blocks" in the chain map for effects outside the block.
4. A netlist you study is usually private. In anything you write that may be shared: role names, ratios and ranges only. Reading rules: [references/method/reading_a_reference_netlist.md](references/method/reading_a_reference_netlist.md).

## Start here

| Task | Read first | Then |
|---|---|---|
| Understand the whole TX | [references/tx/tx_chain_map.md](references/tx/tx_chain_map.md) | block cards below |
| Understand the whole RX | [references/rx/rx_chain_map.md](references/rx/rx_chain_map.md) | block cards below |
| Understand the clock generator (PLL, bias, start sequence) | [references/pll/pll_chain_map.md](references/pll/pll_chain_map.md) | block cards below |
| Learn the ideas that repeat in every block | [references/patterns/recurring_circuit_patterns.md](references/patterns/recurring_circuit_patterns.md) | — |
| Study a netlist you are authorised to read | [references/method/reading_a_reference_netlist.md](references/method/reading_a_reference_netlist.md) | write a card with the eight fixed sections |
| Build a similar block | the block card: "Build order for a new design" | methodology card of the same block for sizes |
| Debug a block that misbehaves | the block card: "Checks and failure signs" | "How the devices affect each other" |

## Block cards

| Block | Card | Key idea |
|---|---|---|
| TX output driver | [references/tx/sst_driver_slice.md](references/tx/sst_driver_slice.md) | N unit slices as a DAC (12–32 typical; binary LSBs, thermometer MSBs); final 2:1 mux inside each slice; trimmed series R + switch per side |
| TX serializer | [references/tx/serializer_stages.md](references/tx/serializer_stages.md) | one low-rate K:1 stage, then 2:1 stages (16:1 = 4:2:2, 20:1 = 5:2:2 or 10:2, 32:1 = 8:2:2); optional cells placed per design; one path per DAC bit; equal delay per bit |
| TX clock path | [references/tx/tx_clock_path_dcc.md](references/tx/tx_clock_path_dcc.md) | clock receiver (CML, AC-coupled inverter or gm-TIA); duty corrector moves one edge on a controlled edge rate; duty sensed after the last buffer |
| TX pad auxiliaries | [references/tx/tx_output_auxiliaries.md](references/tx/tx_output_auxiliaries.md) | mode control, idle common-mode buffers, receiver detect (step + timed compare), loopback tap |
| RX input | [references/rx/rx_input_termination.md](references/rx/rx_input_termination.md) | trimmed unit termination with the switch at the ground end; on-chip AC coupling; idle detector |
| CTLE | [references/rx/ctle_anatomy.md](references/rx/ctle_anatomy.md) | source-degenerated pair with R-C degeneration; a menu of loads and stage forms (resistor, peaked, TIA, Cherry-Hooper, two-stage); optional EQ, offset and bandwidth features |
| DFE summer | [references/rx/dfe_summer_anatomy.md](references/rx/dfe_summer_anatomy.md) | taps added as currents at a low-impedance summing node; switch + cascode + leak current; common-mode loop |
| Slicer and first tap | [references/rx/slicer_first_tap_anatomy.md](references/rx/slicer_first_tap_anatomy.md) | data and reference pairs summed in a dynamic slicer (double-tail shown; StrongARM and current-summing two-stage as alternatives); first tap as a switched reference, a current into the summer, or speculative |
| Phase interpolator | [references/rx/phase_interpolator_anatomy.md](references/rx/phase_interpolator_anatomy.md) | thermometer current split between I and Q pairs; load bandwidth is the interpolation filter |
| LC VCO | [references/pll/lc_vco_anatomy.md](references/pll/lc_vco_anatomy.md) | NMOS-only or complementary cross-coupled core, current- or regulator-fed; binary capacitor bank; varactor, optionally behind a series capacitor for low gain; amplitude flag |
| PFD and charge pump | [references/pll/pfd_charge_pump_anatomy.md](references/pll/pfd_charge_pump_anatomy.md) | currents are steered, not switched; buffered dummy node; replica loop equalises up and down |
| Loop filter | [references/pll/loop_filter_anatomy.md](references/pll/loop_filter_anatomy.md) | passive filter onto the varactor; switchable resistor; preset for open-loop band selection |
| Dividers | [references/pll/pll_dividers_anatomy.md](references/pll/pll_dividers_anatomy.md) | CML (or TSPC) first divide-by-2; CML-to-CMOS conversion; N = P × (2^n + code) from a 2/3-cell chain |
| Clock driver to the lanes | [references/pll/clock_distribution_driver.md](references/pll/clock_distribution_driver.md) | unit-sliced driver with series resistors per phase pair; split gate lines for a high-impedance state |
| Bandgap and master bias | [references/common/bandgap_master_bias_anatomy.md](references/common/bandgap_master_bias_anatomy.md) | current-mode PTAT and CTAT summed on a tapped ladder; trim by tap; one current output per consumer |
| Supply monitor | [references/common/power_on_reset_anatomy.md](references/common/power_on_reset_anatomy.md) | reference-based thresholds (or Vth-based); comparators with hysteresis; valid flags that gate the level shifters |
| Regulator | [references/common/ldo_anatomy.md](references/common/ldo_anatomy.md) | PMOS pass + error amplifier, pass device as a 1 : N mirror (N ≈ 10–50), or NMOS follower; damped on-chip capacitor |
| Bias and level shifters | [references/common/bias_and_level_shift.md](references/common/bias_and_level_shift.md) | local current regeneration on matched resistors; one output per consumer; supply-valid gating |

## Sections of every block card

| Section | Use it to answer |
|---|---|
| Role in the link | What goes in, what comes out, what it decides. |
| Devices and connections | Device by device: type, drain / gate / source, relative size, function. |
| Critical nodes | Which nodes limit speed, noise or stability, in order. |
| How the devices affect each other | If I change X, what moves directly, and what else moves. |
| Controls | Which code reaches which device and what it changes. |
| Build order for a new design | The order to add devices, with the check after each step. |
| Checks and failure signs | Symptom → likely device → simulation that shows it. |
| Evidence level | Standard, inferred, or measure first. |

## The five ideas to remember

1. **Signals are summed as currents at one node, and that node's impedance sets the speed.** A resistor load is the simplest choice; a low-impedance node (one option: the input of an inverter TIA, pattern P1) stays fast and lets extra currents add without loading the output.
2. **Every current added to a signal node has an equal sink at the same node**, switched by the same code. Output common mode then does not depend on which features are on.
3. **Switched current branches never turn fully off**: a small leak current keeps the cascode or pair alive, and a half-size dummy cancels the switch charge.
4. **Ratios are built from identical unit cells**, and every clock phase sees the same load (dummy loads where needed).
5. **Off means defined**: an enable parks every bias node at its rail and pulls every output to a known level, and every control that crosses a supply domain holds a safe level until the other supply is valid (patterns P13, P14).

**Bias style is a trade-off per block** (pattern P2): bias from the regulated supply, or current sources from a higher supply. The first is simple, but gain and speed then follow that supply; the second makes the gain supply-independent, but needs headroom.

Details and the other patterns: [references/patterns/recurring_circuit_patterns.md](references/patterns/recurring_circuit_patterns.md). Six patterns of the clock generator (P17 to P22): [references/patterns/clock_generator_patterns.md](references/patterns/clock_generator_patterns.md).

## Tool

`scripts/netlist_anatomy.py` reads a Spectre netlist and prints hierarchy, compact device lists, net fan-in, recognised structures and unit counts. Python standard library only; it never writes to the netlist.

```
python scripts/netlist_anatomy.py list input.scs
python scripts/netlist_anatomy.py tree input.scs <top> --depth 3
python scripts/netlist_anatomy.py show input.scs <block>
python scripts/netlist_anatomy.py nets input.scs <block> --min 4
python scripts/netlist_anatomy.py find input.scs <block>
python scripts/netlist_anatomy.py count input.scs <block> --master <unit cell>
python scripts/netlist_anatomy.py roles input.scs <block> --flatten
python scripts/netlist_anatomy.py constraints input.scs <block> --flatten
python scripts/netlist_anatomy.py equiv before.scs <flat_sub> after.scs <hier_sub>
```

`roles` and `constraints` work on any netlist, not only SerDes. Without `--flatten` they see one level: cells are compared as units. Both name what they could not label or pair; that list is yours to judge.

With the MCP tools of `analog-design-methodology`: `run_tool` with tool `netlist_anatomy`; `skill_search` also finds the sections of this skill.

`find` reports shapes from connectivity. It cannot know sign, gain or bias: confirm with a simulation in the user's test library.
