# End-to-end closed-loop design logic: math -> physical gates -> visual signoff -> Spectre recalibration

Use this guide as the **master coherence spine** connecting `analog-design-methodology` (hand math, LUTs, calculators, tuning) with `virtuoso-design-sim` (physical hierarchy, custom symbols, PNG visual check, Spectre, `op_table.py`, `spec_check.py`). Every stage feeds verifiable physical quantities into the next — never jump from a rough formula straight into blind transistor tweaking.

---

## 1. Five Mandatory Pre-SPICE Coherence Gates (Catch 95 % of Failures Before Simulating)

### Gate G1 — Multi-Stage Feedback Sign & Symbol Polarity Proof
Never copy `INP (+)` / `INN (-)` labels from a single-stage 5T OTA onto a multi-stage amplifier or LDO without counting **every stage inversion `(-1)^k`**:

| Topology | Gate under diode mirror (`M1.G`) | Gate under active-load output (`M2.G`) | Why |
|---|---|---|---|
| **1-Stage 5T / Folded-Cascode OTA** (`OUT = N1`) | **`INP (+)`** (`M1.G ↑ -> M3.G ↓ -> M4 pulls OUT ↑`) | **`INN (-)`** (`M2.G ↑ -> pulls OUT ↓`) | Only **1** inversion from `M2.G` to `OUT` |
| **2-Stage Miller OTA** (`N1` drives common-source PMOS `M6 -> OUT`) | **`INN (-)`** (`M1.G ↑ -> N1 ↑ -> PMOS M6 turns OFF -> OUT ↓!`) | **`INP (+)`** (`M2.G ↑ -> N1 ↓ -> PMOS M6 pulls OUT ↑!`) | Stage-2 `M6` adds a **second `(-1)` inversion** — flipping input polarity. |
| **PMOS-Pass LDO driven by 2-Stage OTA** (`OTA OUT -> MP_PASS.G -> V_REG`) | Connect **`V_REF` to `OTA INN (-)`** | Connect **`V_FB (from V_REG)` to `OTA INP (+)`** | `V_REG ↑ -> V_FB ↑ -> OTA OUT ↑ -> MP_PASS |V_GS| ↓ -> V_REG ↓` (**true negative feedback.**) |

*Rule:* if DC simulation rails `V_OUT` or `V_REG` to `0 V` or `V_DD` on the first run, **check Gate G1 before touching any `W/L`.**

### Gate G2 — Foundry SOA (`V_max`) & Input Common-Mode Coupling Gate
1. **Safe Operating Area (`V_max`)**: core thin-oxide devices typically forbid `|V_GS|, |V_GD|, |V_DS|, |V_BD| > 1.1 * V_DD,nom` (`Spectre CMI-2751..2755` warnings). Treat any `CMI-275*` warning in `run_spectre.py --show-warnings` as a **hard reliability failure**, even when AC/tran numbers look good.
2. **Inter-block Common-Mode Compatibility**: run `analog_calc.py miller --lut-in <table>:<L> --lut-load <table>:<L>` (or `analog_calc.py dcpath`) at the *actual* upstream/feedback voltage. Example: if an LDO regulates `V_REG = 1.0 V` from `V_DD = 1.2 V`, feeding `1.0 V` directly into an NMOS-input error amplifier crushes `M1/M2` against the PMOS active load (`V_DS1 < 20 mV`). Insert a physical resistive divider `beta_fb = R_bot / (R_top + R_bot) ~= 0.60` so `V_FB = 0.60 V` sits dead-center inside the error amplifier's saturated input CM window.
3. **Zero-Systematic-Offset Mirror Balance**: in any 2-stage OTA, give Stage-2 driver `M6` the **exact same `L`, finger width `W_fg`, and `gm/ID` as Stage-1 mirror load `M3/M4`**, setting `fingers(M6) / fingers(M4) = 2 * I_6 / I_5` as an **exact integer** (and `fingers(M7) / fingers(M5) = I_6 / I_5`). Then `V(N1) == V(VG_PMIR)` to within `< 10 mV` across all PVT corners.

### Gate G3 — Short-Channel Parasitic Pre-Budget (`g_ds`, `C_dd`, `C_tail`, `R_end`)
Ideal textbook formulas (`DC gain = gm * R_D / (1 + gm*R_S/2)`, `f_p2 = 1 / (2*pi*R_D*C_L)`) over-predict gain and peaking by `1.5–3 dB` at `L = L_min` unless three real parasitics are budgeted upfront:
- **Short-channel `g_ds` (`gm/gds ~ 8–10` at `L_min`)**: shunts both `R_D` and source degeneration (`use serdes_calc.py ctle --gmgds 8`).
- **Self-loading drain capacitance `C_dd + C_jd` (roughly `0.5–0.8 × C_gg`) + sense/load resistor parasitic `C`**: adds directly to external `C_L` (illustrative: for `W = 10 um` alongside `C_L = 20 fF`, `C_dd` adds about `+6..8 fF`, a `30–40 %` increase in total load capacitance. Pass `--cdd 7f` to `serdes_calc.py ctle`).
- **Split-tail drain capacitance `C_tail` on `V_SP / V_SN`**: adds high-frequency capacitive degeneration alongside `2 * C_S` (`pass --ctail 10f`).

### Gate G4 — Physical Passive DRC Quantization (`l_min` & `multi`)
Manufacturable PDK resistors (`poly / diffusion`) enforce a minimum segment length `l_min` (e.g., `2 um`) and add two end-contact resistances `2 * R_end` in series with `R_main`.
- **Never** request `l < l_min` (`vb.set_cdf_params` will raise `ValueError` when the PDK callback clamps `l` back to `l_min`).
- Realize low target resistances (`e.g. 150–320 Ohm`) by keeping `l >= l_min` (higher matching & lower `R_end / R_main` fraction) and setting **integer parallel multiplier `m = 2, 3, 4`** so `(R_main + 2*R_end) / m` hits the target within `< 2 %`.
- Realize physical MOM capacitors via integer unit multiplier `m` (`C_tot = m * C_unit(N_finger, L_finger)`), and verify exact `cab:cap` and `rmain:res + rend:res` in Spectre `dcOpInfo.info`.

---

## 2. The Closed-Loop Execution & Self-Recalibration Protocol (`S1 -> S9`)

1. **S1–S3 (Spec + LUT Hand Design):**
   - Compute sizes with `analog_calc.py` / `serdes_calc.py` using PDK `gm/ID` LUTs (`gmid_lut.py`). Verify all 4 headroom & polarity gates (`G1–G4`) pass before opening Virtuoso.
2. **S4a (Physical Hierarchical Build + Electrical/Visual Triple Audit):**
   - Build leaf subcells (`100 %` physical PDK MOS/R/C) and parent schematic (`custom Triangle OP symbols + functional block symbols`) using `vb.read_all_term_xy` and `vb.wire_and_glued_label` (`virtuoso-design-sim`, cards `physical_schematic.md` and `hierarchy_and_symbols.md`).
   - Require `check_error_count == 0` AND `check_warning_count == 0` on **every** schematic view, `audit_dut.py` pass across the full hierarchy, `schematic_layout_check.py audit --check-annotations`, **AND a visual check of the exported PNG** (`export_view_image.py`, no window opens: zero `cdsParam()` text overlap, zero 4-way dots, zero dangling rail stubs).
3. **S4b (Operating-Point Gate — Direct `.raw` Audit):**
   - Run standalone Spectre (`dcOp` + `dcOpInfo`) with `--show-warnings` (`0` `CMI-275*` SOA warnings), then run `op_table.py --op <run_dir>/<tb>.raw --expect expected_id.csv` (`virtuoso-design-sim`).
   - If any static transistor flags `LOW HEADROOM` (`|V_DS| - |V_DSAT| < 50 mV`) or wrong region, **stop and fix `gm/ID` (widen fingers at fixed `I_D` to lower `V_DSAT`) or adjust `V_CM` before looking at AC/tran/noise**.
4. **S5–S6 (Model-Gap Extraction & 1-Iteration Recalibration):**
   - Run `spec_check.py pred` comparing measured Spectre AC/tran/noise against hand predictions.
   - Read actual `cgg`, `cdd`, `gm`, `gds`, `rmain:res`, `cab:cap` directly from `op_table.py` / `dcOpInfo.info`, plug those exact extracted parasitics back into `analog_calc` / `serdes_calc`, and compute the **exact** single-knob or orthogonal-pair update so **Iteration #2 hits target specs within `< 0.2 dB` / `< 3 %` without trial-and-error hunting**.
5. **S7–S9 (Corners, Classic-Spectre `dcmatch`/`mc` Yield & Pareto Right-Sizing):**
   - Verify worst-case PVT corners + classic-Spectre `dcmatch`/`mc` (`spec_check.py yield`), trim `OVER`-designed power (`spec_check.py compare`), and archive reproducible CSVs + exported schematic PNGs.
