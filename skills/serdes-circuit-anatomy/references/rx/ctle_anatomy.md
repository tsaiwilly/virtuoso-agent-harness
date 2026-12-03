# CTLE anatomy: source-degenerated differential pair and its load options

Device-level map of a common CTLE topology for a half-rate CMOS SerDes: a differential pair with RC source degeneration (the zero) and a load chosen from several common forms. The device table draws two of them, a resistor pair and an inverter TIA (pattern P1); the others are listed under "Common alternatives". Equations and the sizing recipe are in `analog-design-methodology` (card `ctle.md`); this card says which transistor does what and what moves when you touch it.

## Role in the link

Input: the AC-coupled differential signal from the termination (see [references/rx/rx_input_termination.md](rx_input_termination.md)). Output: drives the DFE summer input pair (or a VGA). It sets high-frequency boost (peaking), bandwidth and input-referred noise of the whole RX.

**Common alternatives** (in no order of preference; choose by boost, bandwidth, power, area and headroom):
- **AC-coupled two-stage**: two gain stages with a coupling capacitor between them, so each stage sets its own common mode; the coupling corner must sit below the lowest data content.
- **Active-inductor load**: a MOS load with a resistor in its gate gives an inductive impedance; peaking without an inductor, at the cost of headroom and noise.
- **Cascade of degenerated stages**: two or three stages for more boost; each adds a pole, noise and power.
- **Cherry-Hooper stage**: a gm stage into a resistor-feedback transimpedance stage; wide bandwidth at moderate gain, two branches of current.
- **Inductive or T-coil peaking**: an inductor in series with the load resistor (or a T-coil); extends bandwidth with little power; costs area and an EM model.
- **Inverter-TIA load** (load B below): the TIA input is a low-impedance summing node, so extra currents add without loading the output. Costs the TIA feedback loop, more current and matched sinks (P3).
- **Passive RC equaliser** ahead of a gain stage: no power in the equaliser; the gain stage must make up its flat loss.
- **Resistor load** (load A below): gain-bandwidth is set by the load R and the output capacitance, and the load drop costs headroom.
- **VGA stage** after the equaliser (or gain control inside it): separates gain from peaking, so a boost change does not change the swing into the summer.

## Devices and connections

The pair can be NMOS (load to the supply, tail to ground) or PMOS (the mirror image); the rows name terminals by role. Bias style: the tail (and the TIA current) can come from a mirror on the regulated supply (simple; gain follows the supply) or from current sources on a higher supply (supply-independent gain; needs headroom and IO devices). See pattern P2.

| Device | Type | Connection (D / G / S) | Relative size | Function |
|---|---|---|---|---|
| M_in+, M_in− | core device, L slightly above Lmin | D → `drn±`; G = input; S = `src±` | widest signal device | Gm stage. Sets noise and `Gm`. Longer than Lmin for matching and gain. |
| Rs/2, Rs/2 | resistor set by a code (switched segments or parallel triode switches) | `src+` — `cm` — `src−` | 2–3-bit code | Degeneration: sets DC gain. Centre node `cm` receives the tail (P4). |
| Cs bank | binary-weighted capacitors, floating switch | `src+` — switch — `src−` | 3–6-bit code | Zero frequency: `fz = 1/(2π·Rs·Cs)`. Switch as pattern P8. |
| I_tail | current source, `N_tail` units | → `cm` | `N_tail` units | Pair current. |
| **Load A:** R_L± | resistor pair | supply rail → `drn±`; `drn±` are the outputs | from gain and bandwidth | Gain `≈ Gm·R_L` with `Gm` reduced by `1 + gm·Rs/2` at DC; output pole `1/(2π·R_L·C_out)`. |
| **Load B:** inverter M_tp±, M_tn± | CMOS inverter, Lmin | in = `drn±`, out = `out∓` | sized so the self-bias point sits at the wanted output common mode | TIA amplifier: `drn±` becomes a low-impedance summing node (P1). |
| RF± (load B) | resistor | `drn±` — `out∓` | — | TIA gain `≈ Gm·RF` and output impedance. |
| I_sink± (load B) | current sink, L a few × Lmin | `drn±` → the rail opposite the tail | `I_tail/2` per side | Absorbs the pair current (P3) so RF carries no DC. |
| I_tia (load B) | supply of the inverters: direct, or a current source | — | `I_tia ≈ 1–2 × I_tail` | TIA current; with a current source the TIA gm does not follow the supply. |

**Common options** (in no order; add only what the channel or the calibration needs):
- **Bandwidth extension**: a peaking load from the list above, negative capacitance across the outputs, or one more stage. Add it when the load pole sits near Nyquist.
- **Bandwidth select** (switchable load capacitance) for lower data rates.
- **Gain control**: a switched load or degeneration, or a separate VGA stage, when the input swing range is wide.
- **Input select** (line or near-end loopback) ahead of the pair, when the lane has a loopback path.
- **Low-frequency EQ** (mid-band shelf for a skin-effect long tail): a slow feedback branch from the output, a slow parallel path of opposite sign, or a second RC zero in the degeneration. Add it when a long post-cursor tail remains after the main zero.
- **Offset trim**: a current into the drain nodes, a trimmed imbalance of the pair or the load, or a correction at a later stage. Any current DAC into a TIA summing node needs an equal sink, so the net common-mode current stays zero (P3).
- **Output short (squelch)** across the outputs, for idle and for offset calibration of later stages.

## Critical nodes

1. **`drn±` (drain nodes).** Load A: the outputs, bandwidth `= 1/(2π·R_L·C)`. Load B: the summing nodes, the highest capacitance in the stage (pair drains, sinks, option currents, TIA gates); bandwidth then depends on the TIA input impedance `≈ (1 + RF·gds)/(gm_inv)`, not on this capacitance alone.
2. **`src±` (degeneration nodes).** Parasitic capacitance here adds to `Cs`: it sets the minimum boost and shifts the zero. Keep the Rs units and the Cs bank close to the pair.
3. **`out±`.** Loaded by the next stage's pair and by every option on the output.
4. **`cm` and any current-fed supply node.** Not differential signal nodes, but they set common-mode settling after enable.

## How the devices affect each other

| Change | Direct effect | Side effect on other devices |
|---|---|---|
| I_tail up (load B: I_sink up equally) | `Gm` up, noise down | Drop across Rs/2 up: M_in headroom down. Load A: output common mode shifts by `ΔI·R_L/2`. Load B: sink mismatch × RF = larger output CM error. |
| Rs up | DC gain down, boost up | More headroom used; zero moves down unless Cs is reduced. |
| Cs up | Zero frequency down (boost starts earlier) | Peak frequency unchanged if the load pole is unchanged; more low-frequency loss correction, less at Nyquist. |
| R_L or RF up | Gain up at all frequencies | Load A: output pole down, larger CM drop. Load B: TIA input impedance up → pole at `drn` down; needs more I_tia or a wider inverter. |
| I_tia up or TIA inverter wider | TIA bandwidth up, peaking down | More gate cap on `drn`; output CM unchanged (self-biased). |
| M_in wider at fixed current | `Gm` up slightly, noise down | Input cap up (worse return loss), more C on `src` and `drn`. |
| Bandwidth extension stronger | Bandwidth up | Peaking and group-delay ripple up; negative capacitance in excess = oscillation. |
| Low-frequency EQ corner down | Shelf starts lower | Baseline settles more slowly after long runs. |
| Low-frequency EQ depth up | Deeper low-frequency cut | DC gain of the whole CTLE down. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Rs code (2–3 bits) | degeneration between `src` and `cm` | DC gain / boost |
| Cs code (3–6 bits) | cap bank | zero frequency |
| R_L or RF | fixed, or a 1–2-bit option | gain |
| Option codes | the options chosen above (for example EQ corner and depth, bandwidth extension, bandwidth select, gain, offset) | as listed under Common options |
| Squelch, enable | output short, bias parking | idle and power-down |

Switch gate levels: the degeneration switches sit at the source common mode, not at a rail. Take their on and off gate voltages from levels referred to that common mode (a small ladder or a level shifter), so they turn fully on and off without overstress; this matters most when the sources sit near a rail.

## Build order for a new design

1. Fix `I_tail` and M_in from the noise budget (methodology card, sizing procedure).
2. Choose the load. Load A: size R_L for gain and the output pole; check headroom. Load B: add I_sink = `I_tail/2` per side from the same reference (DC: RF current below 2 % of `I_tail`), then size the inverter and RF for the target gain and `gm_inv × RF > 3`, and set I_tia. Another form from the alternatives: size it for the same gain and output-pole targets.
3. Add Rs (max and min code) and check headroom of M_in at max Rs, slow corner, lowest supply.
4. Add Cs bank; run AC for all codes; record zero and peak.
5. Add parasitic estimates on `drn`, `src`, `out` (P15) and repeat step 4.
6. Add the chosen options one at a time; after each: DC common-mode check and AC.
7. Add enable parking and squelch; check power-down voltages on core devices.

## Checks and failure signs

| Sign | Likely device | Check |
|---|---|---|
| Output CM moves when an option or code is switched | a current into the summing node without an equal sink (load B), or a load-A drop that changes with the code | DC per code |
| Peaking far above the target, ringing | bandwidth extension too strong, or `gm_inv × RF` too low (load B) | AC + step response |
| Boost lower than `1 + gm·Rs/2` predicts | parasitic C on `src`, or the load pole below the zero-pole pair | AC with and without annotated C |
| Gain follows the regulated supply | supply-referred bias or load: expected for that bias style; use current-defined bias (P2) if it matters | PSRR AC |
| Long baseline tail after long runs | low-frequency EQ corner too low, or none where the channel needs one | PRBS transient, low-frequency pattern |
| Input pair out of saturation at high Rs | tail drop too large | DC op at slow corner |
| Output CM or offset steps when the offset code or sign changes | offset current not balanced, or its sign path not switching | DC for both signs at zero, mid and full code: record differential offset and common mode |

## Evidence level

- **Standard** (well established for this topology): RC source degeneration sets the zero and the boost; single tail at the centre of a split degeneration (P4); a resistor, peaked or TIA load (P1); an equal sink for every current injected into a TIA summing node (P3).
- **Inferred** (follows from the structure; confirm for your design): which options your channel needs; the feedback sign of a low-frequency EQ branch; which annotated capacitors limit bandwidth.
- **Measure first** (depends on process, sizing and rate): gain, boost per code, bandwidth, noise, common-mode error per option; differential offset and common-mode shift per offset code for both signs.
