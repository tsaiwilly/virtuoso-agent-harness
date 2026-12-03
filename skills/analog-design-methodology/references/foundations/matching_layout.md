# Matching, offset and layout constraints

## Pelgrom model

`σ(ΔVT) = AVT / √(W·L)` for the difference between two identical devices (W, L in µm, AVT in mV·µm). Current-factor mismatch `σ(Δβ/β) = Aβ/√(W·L)` is usually smaller in importance for gm/ID ≳ 10.

- Take AVT (and Aβ) from the PDK mismatch documentation, per device flavor. Rule of thumb when unknown: AVT ≈ 1 mV·µm per nm of gate-oxide thickness (label ASSUMED).
- `python <skill>/scripts/analog_calc.py pelgrom --avt 4 --sigma-mv 1 --l 1` → required W·L and W.

## Input-referred offset of common blocks

| Block | σVos² (random part) |
|---|---|
| Differential pair + mirror load (5T OTA, first stage of Miller) | `σVT,in² + (gm,load/gm,in)²·σVT,load²` |
| Folded cascode | input pair + `(gm,fold/gm,in)²·σVT,fold²` + `(gm,mirror/gm,in)²·σVT,mirror²` |
| StrongARM comparator | dominated by the input pair; latch-pair mismatch divided by the pre-amplification gain during integration |

Consequences: give loads and current sources **low gm/ID (6–10)** so their mismatch is divided by a small `gm,load/gm,in`; give the input pair large area and high gm/ID.

Current-mirror current mismatch: `σ(ΔI/I) ≈ (gm/ID)·σVT` → mirrors want low gm/ID and large W·L.

## Verifying offset

- Monte Carlo with mismatch enabled (classic `spectre` only for DC mismatch, never Spectre X).
- Bench for an op-amp: unity-gain buffer, input at the nominal common mode; `Vos = VDC(out) − VDC(in)`.
- Report mean (systematic part) and σ (random part) separately; spec usually applies to `|mean| + 3σ`.
- Sample count: ≥ 200 for a 3σ estimate of σ itself within ~±10 %; report the count and seed.
- `dcmatch` gives the random part only (linear, 3σ). The systematic part is the Monte Carlo mean (or the nominal run): a 5T OTA buffer has several mV of it. Say which one the spec means.
- Read the Monte Carlo with `results_to_csv.py mc` (`virtuoso-design-sim`). σ(MC) far above σ(dcmatch), or its warning "another operating state": some samples did not start or latched (zero-current state of a bandgap, a comparator). That is a design fault to fix (start-up circuit), not spread.

## Layout constraints to hand to the layout engineer (or layout agent)

| Device group | Constraint |
|---|---|
| Input differential pair | common-centroid (ABBA / 2-D cross-coupled), dummies on both ends, same orientation, same distance to well edge |
| Current mirrors (ratioed) | identical unit devices, interdigitated, ratio by count, dummies |
| Cascode pairs | match like the devices below them |
| Matched resistors (bandgap, gain setting) | same width, unit segments, interdigitated, dummies, same orientation |
| BJTs in bandgap (1 : N) | common-centroid array, e.g. 1 unit in the center of 8 surrounding units (3×3) |
| Matched capacitors (SAR DAC, SC) | unit caps, common-centroid, same surrounding metal, shielded routing |
| Everything matched | symmetric routing (same length/vias on both sides), away from noisy digital, no wires crossing only one side |

Advanced nodes (≤ 40 nm): layout-dependent effects (LOD/STI stress, well proximity) shift VT by several mV. Keep matched devices with equal diffusion lengths and equal distance to well edges, and re-verify offset on the extracted view.

## Post-layout checks that commonly move results

- Extra capacitance at high-impedance nodes → lower non-dominant poles → PM drops. Compare node capacitances schematic vs extracted before resizing.
- Source/drain resistance and wiring resistance in wide devices → lower effective gm.
- Supply-line IR drop → bias shift. See [references/verification/power_and_timing.md](../verification/power_and_timing.md).
