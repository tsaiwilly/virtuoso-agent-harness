# Analog IP Governance, Negative-Control Bench Gate & Top-Level Chip Integration

On-demand reference for silicon-grade analog/mixed-signal engineering discipline: **Architecture Decision Records (ADR)**, **Deterministic Negative Controls** (proving testbenches catch bugs), **Cross-PDK Porting**, **Top-Level Pad/ESD/Power-Domain Integration**, and **DC-DC Compensator Synthesis**.

---

## 1. Spec Governance & Architecture Decision Records (ADR)

A two-key ratification scheme works well:

1. **`RATIFIED` (Hard Spec) vs `ASSUMED` (Provisional Target):**
   - Every row in `spec.json` and `design_state.md` is either user-confirmed (`RATIFIED`) or proposed by the engineer (`ASSUMED`).
   - **Zero-Goalpost-Moving Rule:** if a circuit fails a ratified limit at a worst corner (`e.g. ss_low_125` or `fs_low_m40`), **never silently edit `spec.json` to make the table green.** Report `FAIL`, identify the physical limiter, and either fix the circuit/topology or explicitly present the trade-off to the user for a recorded spec decision.
2. **Compact Decision Records inside `design_state.md`:**
   - Whenever a major architectural fork is taken (e.g., choosing `LVT` vs `SVT` vs thick-oxide IO pass FET, `PMOS` vs `NMOS` input pair, `25%` vs `50%` LO, or splitting VCO coarse/fine paths), log `Decision -> Why -> Rejected Option -> Reopen Condition` in `2–3` lines so later turns never undo a constraint that solved an earlier corner failure.

---

## 2. Deterministic Negative Controls (Proving the Bench & Checker Catch Faults)

A testbench or post-processing script that outputs `PASS` on a broken circuit is worse than no testbench. Before trusting a subtle measurement (loop stability, PSRR, CMRR, mismatch, ADC ENOB, LVS/equiv):

| Measurement | Quick Negative-Control Sanity Check (`must trigger FAIL / INVALID`) |
|---|---|
| **AC `PSRR` / `CMRR`** | Verify differential input `acm = 0` during `PSRR` (`supply acm = 1` ONLY). Leaving input `acm = 0.5` active contaminates `PSRR` with `A_d` and fakes high/wrong curves. |
| **Loop `stb` (`PM`, `GM`)** | Confirm DC bias current through the `iprobe` matches `op_table.py`, and check `loopGain` low-frequency magnitude matches expected `A_0 · β` (`0 dB` or `< 1` at DC means the probe is in a dead/wrong branch). |
| **Classic Spectre `dcmatch` / `mc`** | Check `std > 0` (`spec_check.py yield` automatically rejects `std == 0` as `INVALID` when a typical model section without `statistics { mismatch }` was accidentally included). |
| **Netlist Hierarchy Refactoring** | Run `netlist_anatomy.py equiv before.scs <flat> after.scs <hier>` — verify deliberately swapping one bulk or pin triggers `MISMATCH`. |
| **SAR / Pipeline ADC `adcdiag`** | Inject a `+2%` MSB capacitor error or `5 ps` aperture jitter in behavioral check and confirm `adcdiag` separates `STATIC-DOMINATED` (`in-phase`) from `DYNAMIC-DOMINATED` (`quadrature`) distortion. |

---

## 3. Cross-PDK Porting Checklist (Planar CMOS ↔ FinFET ↔ BiCMOS / SOI)

When porting a proven topology to a new PDK, **the PDK is the variable — re-verify these 5 physical shifts first** (`inspect_cell_info.py --sizing` + fresh `gmid_lut.py`):

1. **Device Naming & Threshold Menu:** never hardcode a Vt-flavour list (low-, standard- and high-Vt flavours differ per PDK) — list actual PDK masters (`core` vs `IO` thick-oxide `2.5 V / 3.3 V`, `native/zero-VT`, `RF` macro with gate-resistance network, `deep-N-well` / `triple-well`, or `SiGe HBT` vs parasitic `PNP` in BiCMOS bandgaps/LDOs).
2. **Width Quantization & Fin Pitch (FinFET):** in FinFET nodes, width is quantized to integer `N_fin × W_fin`; fine mirror ratios (`e.g. 1 : 1.15`) must use **unit-cell multipliers (`m = 20 : 23`)** rather than arbitrary continuous `Wfg`.
3. **Resistor & MOM/MIM Capacitor Callbacks:** check sheet resistance (silicided poly vs unsilicided poly vs high-resistance poly: read the real master names from the PDK), max segment length (`segments` / `srs` / `prl`), and MOM metal stack (`M1–M3` vs `M2–M5` — lower metals give higher density `fF/µm²` but larger bottom-plate parasitic to substrate).
4. **Model Wrapper Sections for ≥17 Corners & Mismatch:** list the sections of every included model file (`grep -n -i '^ *section ' <file>`). A model wrapper (e.g. `models.scs`) may define only the typical corner and pull the other corners from separate device-type sections. Naming differs per kit: plain `tt` … `fs`, or corner sections `corner_tt` … `corner_fs`, or component sections `mos_tt` / `res_tt` / `cap_tt`, plus a `mismatch` section. Pass every section the corners need, one include per device family (`netlist_tool.py pvt17 --drop-include ... --include-tpl ...`).
5. **SOA Voltage Limits (`CMI-275*` warnings):** run `run_spectre.py --show-warnings` at `high_V` (`+10%`) across `-40°C` and `125°C` to catch thin-oxide `V_GS` / `V_GD` / `V_DS` overstress during startup or power-down.

---

## 4. Top-Level Mixed-Signal Chip Integration Checklist (Block → Padframe)

Before signing off a block for chip-level assembly:
- **Pad + ESD + Bondwire Parasitics:** an analog/RF pad + ESD diodes adds `150–500 fF` (`C_pad`) + `50–500 Ω` (`R_ESD` on secondary CDM clamps) + `0.8–2 nH` bondwire (`L_bond`). For ADC inputs, $f_{-3\text{dB,in}} = 1/(2\pi (R_{\text{src}} + R_{\text{ESD}} + R_{\text{on}}) C_{\text{samp}})$ often limits `THD` before the internal T&H switch.
- **Split Power Domains & Kelvin Returns:** separate `AVDD/AVSS` (analog/VCO/BGR), `CVDD/CVSS` (clean clock/CP), and `DVDD/DVSS` (switching divider/SAR logic) up to dedicated pads with anti-parallel ESD clamps between grounds and on-chip damped decoupling (`R_damp = 0.5–2 Ω` in series with `C_decap` to prevent $L_{\text{bond}} C_{\text{decap}}$ supply resonance).
- **Power-On Reset (`POR`) & Enable Sequencing:** every block must park in `< 1 µA` zero-crowbar state when `EN = 0` (`pull floating CMOS gates to rail, discharge V_ctrl`), and sequence `BGR_OK → LDO_OK → VCO_EN (settle sub-MHz bias RC filters!) → PLL_TRACK_EN / CAL_START`.
- **DC-DC Buck Compensator Quick Synthesis:** for on-chip/off-chip synchronous Buck regulators, synthesize exact Voltage-Mode Type-III or Current-Mode Type-II + slope-compensation values (`D >= 0.5` subharmonic check) via:
  ```text
  python <skill>/scripts/analog_calc.py buckcomp --mode voltage --vin 3.3 --vout 1.0 --vref 0.6 --fsw 2e6 --l 2.2u --cout 10u --esr 8m
  python <skill>/scripts/analog_calc.py buckcomp --mode current --vin 3.3 --vout 1.2 --vref 0.6 --fsw 10e6 --l 470n --cout 2.2u --rsense 0.08 --gm-ea 300u
  ```
