# Sizing and tuning rules: what happens when you change W, L or current of one transistor

Read this before changing any device size (stages S6 and S8). Every block card has a **Device-by-device tuning** table that applies these rules to its transistors.

## Rule 0 — know how the device is biased before touching W

| Bias type | Examples | What W ↑ does (L fixed) | What L ↑ does (W fixed) |
|---|---|---|---|
| **Current-defined** (its current is forced by another device or a mirror above/below it) | input pair (tail sets I), cascodes, any device in series with a current source | I unchanged; gm/ID ↑ → gm ↑, Vdsat ↓, VGS ↓; all capacitances ↑ | I unchanged; gm/ID ↓ → gm ↓, Vdsat ↑, VGS ↑; gds ↓ (rout ↑) |
| **Voltage-defined** (its VGS is forced) | mirror output device (VGS from the diode), second-stage device driven by the first-stage DC level, switches, inverters, clock buffers | **current ↑ ∝ W**; gm ↑ ∝ W; Vdsat unchanged; capacitances ↑ | **current ↓ ∝ 1/L**; gds ↓ faster |
| **Diode-connected reference** | mirror input, bias generators | VGS ↓ → every slave current ↓ unless slaves scale too | VGS ↑ → slave currents ↑ unless slaves scale too |

Consequences:
1. Changing the W of a mirror output or of a second-stage transistor changes a **current or a DC level**, not only a small-signal parameter. Scale its partner (diode device, load current source) by the same factor, or the stage becomes unbalanced (systematic offset, a device leaving saturation).
2. To change a device's L and keep its operating point, scale W by the same factor (W/L constant keeps gm/ID, Vdsat and current; area and capacitance grow as the factor squared).
3. Mirrors and matched groups: change the number of unit devices (multiplier), never the W of one unit.

## Rule 1 — the three moves and their side effects

| Move | gm | Vdsat / headroom | gds | Capacitance (Cgs, Cgd, Cdb) | Speed fT | Noise (as signal device) | Matching |
|---|---|---|---|---|---|---|---|
| **A. Scale I and W together** (gm/ID and L fixed) | × k | same | × k | × k | same | voltage noise ÷ √k | better ÷ √k |
| **B. W ↑ at fixed I** (current-defined) | ↑ (less than ∝; saturates near gm/ID ≈ 22–25) | ↓ | ≈ same | ↑ ∝ W | ↓ | ↓ slightly | VT matching ↑, current matching of mirrors ↓ |
| **C. L ↑ with W ↑ (W/L fixed)** | same | same | ↓↓ (intrinsic gain ↑) | ↑ ∝ k² | ↓ ∝ 1/k² | 1/f ↓ | ↑ ∝ k |
| **D. I ↑ at fixed W, L** | ↑ ∝ √I (strong inv.) | ↑ | ↑ | ≈ same | ↑ | ↓ | — |

Use move A to trade power for noise/bandwidth at an external load; move B to trade capacitance for gm or headroom; move C to buy gain or matching with speed; move D to buy speed and linear range with headroom.

## Rule 2 — self-loading sets the useful limit of W

A device's own capacitance loads its own node. Raising gm by widening helps only while the node is dominated by **external** capacitance:

- Pole at a node: `f = gm/(2π·(C_ext + C_self))`, `C_self ∝ W`. When `C_self ≥ C_ext`, doubling W raises gm ≤ 2× and C by ~1.5× or more: almost no gain in speed. The limit is the device fT (set by L and inversion level), so then shorten L or lower gm/ID instead of widening.
- Cascade of stages: each stage's input capacitance is the previous stage's load. Scale stages down toward the input (smaller first stage) only as far as noise allows; scale up toward a large load with a fan-out of 2–4 per stage.
- Read `cgg`, `cdd` from the simulated operating point and write `C_self/C_total` for each critical node in design_state.md. A node with `C_self/C_total > 0.6` is self-loaded: stop widening.

## Rule 3 — headroom ladder

For every stack from VDD to ground write the budget: `Σ(Vdsat + margin) + signal swing ≤ VDD`. Example (cascode load, 1.0 V): source Vdsat 0.15 + cascode Vdsat 0.10 + margins 2×0.05 + output swing 0.4 + bottom stack 0.25 = 1.0 V → zero slack. Then:
- More swing → lower Vdsat of the stack devices (wider, move B) and accept more capacitance and mirror mismatch.
- Check the ladder at the corner that minimizes headroom: slow corner + low VDD for VGS-limited nodes; fast corner + high temperature for Vdsat-limited current sources; and at **both ends of the signal swing**.
- A device with `VDS − Vdsat < 50 mV` at any corner is the first suspect for low gain, low PSRR, current error and distortion.

## Rule 4 — fingers and multipliers

- Total W = finger width × fingers × multiplier. Keep the finger width fixed for all devices that must match and change the count.
- Even number of fingers with the drain on the inner diffusions → smaller drain capacitance (Cdb roughly halves versus a single finger).
- Narrow fingers (0.3–1 µm in advanced nodes, 1–3 µm in older nodes) lower gate resistance: needed for RF/clock/CTLE devices (gate resistance adds noise and a pole). Very wide single fingers are slow; very narrow ones suffer narrow-width VT shifts.
- After changing sizes, confirm that the simulator sees the intended total width (`w`, `nf`, `m` are separate CDF parameters: changing `w` may mean per-finger or total depending on the PDK).

## Rule 5 — pick the knob with a sensitivity matrix (mechanical procedure)

Use this whenever more than one device could fix a failing spec, or before right-sizing.

1. Make each candidate knob a Maestro design variable (W or multiplier of one matched group, an L with W/L held, a bias current, a capacitor, a resistor). Candidates = the devices in the card's tuning table that list the failing metric.
2. Run the baseline, then one run per knob with that knob changed by +20 % (currents, W, C, R) or one step (L, codes). Export each as `metric,condition,value` CSV. The `run_variants.py` tool of `virtuoso-design-sim` does all these runs from a list of variables and prints the command for step 3.
3. `python <skill>/scripts/spec_check.py sens --spec spec.json --base base.csv --pert "M1_W+20%=m1w.csv" --pert "Itail+20%=itail.csv" ...`
4. The tool prints the sensitivity matrix, the number of steps each knob needs to fix the target metric, and which other metrics it would break. Apply the suggested knob (one knob), re-simulate, re-check.
5. If every knob breaks another hard metric → two-knob move from the card's recipes (e.g. raise both gm1 and gm6), or a topology change.
6. When everything passes, run `sens` again: it lists which knobs reduce power/area and which margin each one consumes (right-sizing).

Keep the matrix in design_state.md: it is the map of the design. Re-measure it after a large change (sensitivities are local).

## Rule 6 — corner thinking for sizing

| Corner | Typically worst for |
|---|---|
| Slow (SS), low VDD, cold | VGS/VT headroom, switch on-resistance, bootstrapped and CMOS switch speed, start-up |
| Slow (SS), low VDD, hot | gm and speed (mobility), bandwidth, timing (setup), drive strength, dropout |
| Fast (FF), high VDD, cold | hold timing, peaking/ringing, phase margin with large gm, charge injection, edge rates too sharp (PI linearity), short-circuit current |
| Fast (FF), hot | leakage, bias current source headroom (Vdsat ↑ at higher current), junction leakage on hold nodes |
| Skewed (SF / FS) | duty cycle, rise/fall symmetry, common-mode levels, N-vs-P current balance, inverter trip points |
| Resistor/capacitor min/max | RC time constants: CTLE zero/pole, filter corners, T-coil tuning, V/R bias currents |

Size at TT, then check the two corners named in the card for each metric before running all corners.

## Rule 7 — order of tuning (applies to every block)

1. **Operating point and headroom** at the swing extremes — nothing else is meaningful until every device is in its intended region.
2. **Speed-setting transconductances and time constants** (bandwidth, GBW, settling, regeneration).
3. **Stability / peaking** (non-dominant poles, compensation).
4. **Gain and accuracy** (L, cascodes, loop gain).
5. **Large-signal behaviour** (slew, swing, linearity, compression).
6. **Noise and mismatch** (areas, bias device gm).
7. **Power and area trim** (right-sizing with the sensitivity matrix).

Each later step must re-check the earlier ones; write the re-check in the iteration log.
