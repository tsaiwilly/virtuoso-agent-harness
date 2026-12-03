# gm/ID cheat sheet: choose gm/ID, L, then W

Size every transistor with three choices, in this order:
1. **gm** (or ID) — from the spec (GBW, noise, slew, pole location).
2. **gm/ID** — from the device's role (table below). This sets the inversion level.
3. **L** — from the device's role (table below). This sets intrinsic gain, speed and matching.

Then `ID = gm/(gm/ID)` and `W = ID / (ID/W)`, where `ID/W` comes from the PDK lookup table (LUT) at that gm/ID and L.

## What gm/ID means

| gm/ID [1/V] | Region | Vov-like headroom ≈ 2/(gm/ID) | Good for | Costs |
|---|---|---|---|---|
| 20–28 | weak inversion | ≈ 0.07–0.1 V | lowest power per gm, low noise, low offset of input pairs | large W, large capacitance, low fT (slow) |
| 10–20 | moderate inversion | ≈ 0.1–0.2 V | best overall compromise; default for most signal devices | — |
| 4–10 | strong inversion | ≈ 0.2–0.5 V | speed (high fT), good current matching, low gm per noise current | more current for the same gm, more headroom |

The maximum gm/ID is `1/(n·UT)` ≈ 28–32 V⁻¹ at 27 °C (n ≈ 1.2–1.4). A value above the PDK's plateau is impossible.

Direction rules (fixed ID and L, raise gm/ID): gm ↑, headroom needed ↓, W ↑, gate capacitance ↑, fT ↓, intrinsic gain gm/gds ↑ slightly, current-mirror mismatch ↑ (σΔI/I = (gm/ID)·σVT).

## Default gm/ID and L by role

Lmin = the PDK minimum length. Start here; change only for a reason written in design_state.md.

| Role | gm/ID | L | Why |
|---|---|---|---|
| Input differential pair | 15–20 (low noise/offset), 10–14 (high speed) | 1.5–3 × Lmin | gm per µA, noise, offset; L>min for gain/matching |
| Current-mirror load (active load) | 6–10 | 2–4 × Lmin | low gm → low noise contribution, good current matching, high rout |
| Tail / bias current source | 6–10 | 2–4 × Lmin | accurate current, high rout (CMRR, PSRR) |
| Cascode device | 12–18 | 1–2 × Lmin | low headroom; its gm only needs to be ≫ gds of the device below |
| Second-stage / output driver | 10–15 | 1–1.5 × Lmin | gm sets the non-dominant pole; keep its capacitance small |
| Comparator input pair | 15–20 | 1–2 × Lmin | offset and noise per current |
| Comparator regenerative latch | 8–12 | Lmin | speed (regeneration τ = C/gm) |
| Bandgap / reference mirrors | 5–8 | 4–10 × Lmin | current matching and rout dominate TC and line regulation |
| Switches | n/a | Lmin | size by Ron and charge injection, not gm/ID |
| High-speed signal path (CTLE, VGA, DFE summer, CML buffer, driver) | 6–12 | Lmin | bandwidth and linear range (Vov ≥ 150 mV for PAM4); bias with V_bg/R current so I·R_load is PVT-stable — see [references/serdes/link_architecture.md](../serdes/link_architecture.md) |
| Current-DAC unit sources (tap DAC, Vref DAC, offset DAC) | 5–8 | 4–10 × Lmin | matching sets DNL/INL; check headroom at the output range ends |

### Low supply: headroom and input common-mode range first

VDD below about 4 × the threshold voltage (e.g. core devices at 1.0 V): the strong-inversion rows above do not fit. A mirror load at gm/ID 8 can need |VGS| > 0.6 V and a tail source 0.2 V of Vdsat, which leaves no input common-mode range. Raise gm/ID of the load and the tail to 12–18 and check every stacked branch with the LUT `vgs` and `vdsat` columns before simulating (`analog_calc.py ota5t` with `--lut-in/--lut-load/--lut-tail --vcm` prints this check). At gm/ID ≥ 17 the simulator reports the device as "subthreshold": that is expected; it is saturated when |VDS| ≥ max(Vdsat + 50 mV, 100 mV).

### L rules

Gain-critical devices: longer L (gm/gds rises with L until it saturates around 3–5 × Lmin in modern nodes). Speed-critical devices: shorter L. Matching-critical devices: larger W·L (see [references/foundations/matching_layout.md](matching_layout.md)). Never choose an L that is not in the LUT grid.

## Path A — PDK lookup table (preferred)

LUT CSV columns: `L, gm_id, id_w` (required), `gm_gds, ft, vgs, vdsat, cgg_w` (optional). One file per device type (e.g. `nmos_lut.csv`, `pmos_lut.csv`). Use absolute values for PMOS. `id_w` unit: A per µm of total width.

```text
python <skill>/scripts/analog_calc.py lut --table nmos_lut.csv --l 0.36 --gm-id 15 --gm 314u
```
prints ID, W, gm/gds, fT at that point. The tool refuses L values not in the table and gm/ID outside the table range — do not extrapolate.

### Build the LUT once per PDK (about one minute per device type)

`scripts/gmid_lut.py` writes the netlists and converts the results. It uses terminal currents only (ID from DC; gm, gds, Cgg from small-signal AC), so it needs no model-specific operating-point name and works for subcircuit devices.

1. Take the model include line and the instance line of the device from any exported netlist that uses it (`virtuoso-design-sim`: export, then its `netlist_tool.py info`). Note the model name, the width and finger parameters.
2. Write the netlists (W = a typical total width with a typical finger width; 5–8 legal lengths from Lmin to 10 × Lmin; VDD = supply of that device type):
   ```text
   python <skill>/scripts/gmid_lut.py netlist --include <model file> --section <typical section> --model <nmos model> --type n --vdd <VDD> --wref <W> --inst-params "<finger parameter>=<n>" --lengths <L1>,<L2>,<L3> --out-dir lut/nmos
   ```
3. Run every netlist with classic Spectre: the `run_spectre.py` tool of `virtuoso-design-sim` (`--netlist "lut/nmos/*.scs" --work-dir lut/runs`).
4. Convert and check:
   ```text
   python <skill>/scripts/gmid_lut.py build --plan lut/nmos/plan.json --raw-root lut/runs --out nmos_lut.csv
   python <skill>/scripts/gmid_lut.py show nmos_lut.csv --gm-id 15
   ```
   `build` prints the gm/ID range per L and warns when the maximum gm/ID is outside 20–45 V⁻¹ (wrong terminals, temperature or model).
5. Repeat with `--type p` and the PMOS model. Record in design_state.md: model file, section, W, |VDS|, temperature (all in `plan.json`).

Limits of the table: |VDS| = VDD/2 and source tied to bulk. A device with less |VDS| has more gds (lower gain than predicted); a device whose source is above its bulk (input pair on a tail) needs 0.15–0.3 × VSB more VGS. Both show in the operating-point check (S4), which is why that gate exists.

## Path B — no LUT yet: EKV estimate (label PROVISIONAL)

The EKV relation links gm/ID to the inversion coefficient IC, independent of technology:
`gm·n·UT/ID = 2/(1+√(1+4·IC))`, `ID = IC · Ispec_sq · W/L`.

Extract `n` and `Ispec_sq` from ONE VGS sweep of a reference device at the L you will use:
1. `gm/ID_max` = plateau at low VGS → `n = 1/(UT · gm/ID_max)` (UT = 25.9 mV at 27 °C).
2. Find the VGS where `gm/ID = 0.5 · gm/ID_max`. There IC = 2, so `Ispec_sq = ID·L/(2·W)`.

```text
python <skill>/scripts/analog_calc.py gmid --gm-id 15 --n 1.3 --ispec-sq 0.6u --id 20u --l 0.36u
```
EKV ignores velocity saturation: short-L devices in strong inversion get less current than predicted. Confirm with the simulated OP (S4 gate).

To change a size later (tuning), follow [references/foundations/sizing_tuning_rules.md](sizing_tuning_rules.md) and the card's device-by-device tuning table.

## Checks after sizing (every device)

1. Per-finger width within PDK limits; total W = finger width × fingers × multiplier. Even finger counts for matched pairs.
2. Mirror ratios realised with identical unit devices (same L, same finger width), ratio by count.
3. After netlisting and CDF callbacks, re-read the simulated OP: `id`, `gm`, `gds`, `vdsat`, `region`. Compare with the hand values (S4 gate: ±30% on ID).
4. Headroom: for each device meant to be saturated, `|VDS| − |VDSAT| ≥ 50 mV` at the worst corner and at both ends of the signal swing (unless the PDK guide says otherwise). In weak inversion `|VDS| ≥ 4·UT ≈ 100 mV` is enough.
5. Bulk: note devices with VSB ≠ 0 (body effect raises VT, lowers gm by ~15–25%).

## Useful first-order relations

| Quantity | Relation |
|---|---|
| Intrinsic gain | `A_i = gm/gds` (from LUT) |
| Transit frequency | `fT ≈ gm/(2π·Cgg)`; a node's pole ≈ gm/(2π·C_node) |
| Single-pole GBW | `GBW = gm/(2π·C_load)` |
| Thermal noise (saturation) | `in² = 4kT·γ·gm`, γ ≈ 2/3 (long channel) to ~1–1.5 (short channel); input-referred `vn² = 4kTγ/gm` |
| Slew rate | `SR = I_available / C` |
| Offset of a pair | `σVos = AVT/√(W·L)` plus load-mirror term (see matching file) |

## What the table does not tell you (practical rules)

- **Gain depends on the drain voltage.** `gm_gds` is taken at |VDS| = VDD/2; the columns `gm_gds@<|VDS|>` give it at lower drain voltages. A device that sits 50–100 mV above its Vdsat has 2–6 × less gain than the main column (gm/gds can fall several-fold between |VDS| = VDD/2 and a few hundred mV). `ota5t`, `miller` and `fc` use each device's own |VDS| (line "A0 at the devices' own |VDS|"); by hand, read the column nearest to the real |VDS|. With it the predicted A0 lands within a couple of dB of simulation; without it the prediction is many dB too high.
- **Weak inversion at constant current loses gm with temperature:** `gm = ID/(n·UT)`, so gm and GBW fall 25 % from 27 to 125 °C. Budget it (× 1.33), or bias with a PTAT / constant-gm current. A design that must pass slow/hot: build a second table at that model section and temperature and size there.
- **A bias diode for a given voltage:** `analog_calc.py lut --table <csv> --l <L> --vgs <V> --id <I>` returns the gm/ID and W whose |VGS| is that voltage. Cascode gate bias = VDS of the source device + VGS of the cascode + about 0.25 × the cascode's source-to-bulk voltage (body effect).
- **Matching constant from a `dcmatch` run:** it lists each device's contribution; `AVT ≈ σ(pair) × √(W·L)`. Use it in `analog_calc.py pelgrom` to size for an offset target.
- **Other device families** (I/O devices, another supply): the same three `gmid_lut.py` commands with that model name and `--vdd`.
