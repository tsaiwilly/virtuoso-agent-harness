# First-principles analog reasoning engine: 7 gates for any circuit

Use this protocol whenever you design an unfamiliar topology, combine multiple blocks, debug a simulation that disagrees with hand estimates, or run multi-parameter tuning. It applies to **every** analog, mixed-signal, power and RF block, even when no dedicated block card exists.

## Gate 1 — Conservation, DC definability and multi-state startup

Before computing any small-signal gain or pole, prove that a unique, healthy DC operating point exists:

1. **Branch KCL table:** write every DC branch from upper rail to lower rail, the current source or resistor that defines its current, and where that current returns. Every mirror ratio must be realized by integer unit counts (`nf × m`) at identical unit `L` and finger width.
2. **High-impedance DC servo rule:** inspect every internal net connected only to MOSFET drains, MOSFET gates and capacitors (`netlist_anatomy.py roles <file.scs> <subckt>` flags `[HIGH-Z]`). Two opposing current-source drains **never** set a stable DC voltage by themselves:
   - Single-ended stage: needs outer DC negative feedback, a diode strap, or a resistive DC path.
   - Fully-differential stage: needs an explicit **CMFB loop** (continuous-time resistive/DDA sense, triode degeneration, or switched-capacitor CMFB) or resistive loads.
   - Dynamic / switched node: needs a clocked reset or precharge path with bounded leakage droop over the longest clock period.
3. **Well and bulk legality:** in standard bulk p-substrate CMOS without deep N-well / triple-well isolation, **every standard NMOS bulk must tie to the substrate ground (`VSS`)**, not to an elevated source (`TAIL`, switch node, follower output). Tying NMOS `B = S` on an elevated node is legal **only** when the PDK device is explicitly an isolated / deep-N-well / SOI flavor.
4. **Degenerate zero-current states:** self-biased circuits (`constant-gm` reference, bandgap, cross-coupled latch, supply monitor, regenerative oscillator) can satisfy KCL at `I = 0` or latch to a rail. Require an explicit startup path whose pull-out current vanishes once the normal operating point is reached, verified by transient supply ramps (fast and slow) from `0 V`.

## Gate 2 — Quiescent node-level propagation & inter-stage interface window

Lookup tables characterize devices at one nominal bias (`|VDS| = VDD/2`, `VSB = 0`). Real circuits rarely sit there:

1. **Propagate quiescent node voltages before trusting gain:** start from pinned voltages (`VDD`, `VSS`, `VCM_in`, regulated `VOUT`, `VBG`) and walk through planned `|VGS|` (adding body-effect shift `ΔVT ≈ 0.15..0.25 · |VSB|` when `S ≠ B`) and resistor `I·R` drops. Check stack slack at **both nominal and minimum supply**:
   ```text
   python <skill>/scripts/analog_calc.py dcpath --vdd 1.0 --vdd-min 0.9 --stack "P_load:0.11,P_cas:0.09,N_cas:0.09,N_in:0.10,N_tail:0.10" --swing 0.2 --margin 0.04
   ```
2. **Single-ended cascode interface window:** when Stage 1 has a cascode output (`[V_N_floor, VDD − V_P_ceil]`) and drives Stage 2 directly, Stage 2's input transistor pins that exact node (`V_GS2` above `VSS` for NMOS CS, `VDD − |V_GS2|` for PMOS CS, or `V_OUT + V_GS2` for a follower). Verify `--n-floor`, `--p-ceil`, `--v-pin` with `analog_calc.py dcpath`. If `V_pin` lies outside the window, move the cascode mirror toward higher `gm/ID` (lower `Vdsat`) or adjust Stage-2 `gm/ID` **before** running SPICE.
3. **Fully-differential stage-interface equality:** if Stage-1 CMFB pins Stage-1 output common mode to `V_CM1`, and Stage 2 is an unservoed current-source-loaded CS pair, Stage 2's `|V_GS2|` **must equal** the rail-to-`V_CM1` voltage or Stage-2 output CM rails. Either sense CMFB at the final output, give Stage 2 its own CMFB, or match `J_D2` to the Stage-1 diode reference.
4. **Zero systematic offset across mirror-to-CS handoffs:** in a 5T-input Miller OTA, `M_mirror_ref` sits at `|VDS| = |VGS_mirror|` while `M_mirror_out` sits at `|VDS| = |VGS_stage2|`. Channel-length modulation causes systematic offset unless `|VGS_stage2| == |VGS_mirror|` (same device flavor, `L_stage2 = L_mirror`, and `I_stage2 / W_stage2 = I_branch1 / W_mirror`).

## Gate 3 — Nodal small-signal `(G + s·C)·v = b` and pole-pair damping `ζ`

Single-dominant-pole formulas (`GBW = gm1/(2π·Cc)`, `PM = 90° − atan(GBW/p2)`) fail when:
- `CL` pulls down the 0-dB crossover (~10–25 % UGF drop near `PM = 55°`);
- bare `Cc` creates an RHP feedforward zero `+gm2/(2π·Cc)` (or `Rz` creates an LHP zero);
- a source-follower buffer adds `< 1` gain and `Cgs` interaction;
- **3-stage amplifiers (NMC, RNMC), TIAs, LDOs with pass-gate poles, or active filters form a complex non-dominant pole pair `p = −σ ± jω_d`**.

**Rule:** Phase margin is read only at 0 dB and **cannot see a resonant complex pole pair above 0 dB** unless that peak lifts `|T(jω)|` back across 0 dB (causing multiple crossings and severe ringing). Always check **both** worst-crossing PM (`≥ 60°`), Gain Margin (`≥ 10 dB`), **and** closed-loop peaking `≤ 1.0..1.5 dB` (effective pole-pair damping `ζ = −Re(p)/|p| ≥ 0.707`, Butterworth):
```text
python <skill>/scripts/analog_calc.py nodal --mode miller2 --gm1 300u --g1 3u --c1 30f --gm2 1.2m --g2 12u --c2 40f --cc 0.5p --rz 850 --cl 2p
```
```text
python <skill>/scripts/analog_calc.py nodal --mode rnmc --gm1 200u --g1 2u --c1 20f --gm2 600u --g2 6u --c2 25f --gm3 1.8m --g3 20u --c3 30f --cc 0.8p --cc2 0.25p --cl 5p
```

## Gate 4 — Bias-centering decoupling and multi-corner recornering

1. **Widths are derived, never independent primary knobs:** choose `(gm/ID, L, I_branch, mirror_ratio, R, C)` from physics; compute `W = I_branch / J_D(L, gm/ID, VDS, VSB)`. Never let an optimizer vary `W_M1` and `W_M2` independently on a matched pair.
2. **Decouple open-loop DC centering from sizing:** high-gain open-loop benches rail on sub-mV offsets. Use a unity-gain feedback loop, a large-L/C AC-coupled servo, or `stb` inside the actual closed loop rather than mistaking open-loop saturation for zero gain.
3. **Freeze geometry and recorner:** once `(W, L, nf, m)` are chosen at nominal (`TT`), geometry is frozen in silicon. At `SS_hot` (lowest `gm`, slowest settling), `SS_cold` (highest `|VT|`, tightest `VGS` headroom), `FF_cold` (highest `gm`, lowest PM / fastest hold race), `FF_hot` (highest leakage & `Vdsat`), and `SF/FS` (duty-cycle & N/P balance), currents and `VGS`/`VDS` shift. Build a second `gm/ID` LUT at `SS_hot` when speed/headroom is tight.

## Gate 5 — Signed prediction-error diagnosis (`measured − predicted`)

After nominal simulation (S5), never jump straight into random resizing. Run `spec_check.py pred` to audit `measured − predicted`:
- `ID` off by `> 30 %` on a proven bench → CDF finger-width × `nf` callback mismatch, mirror `VDS` difference, or `VSB` shift.
- `A0` `> 3 dB` below prediction → a gain/cascode transistor has `|VDS| − Vdsat < 80 mV` (`gds` 3–6× higher than mid-rail LUT), or a cascode entered triode.
- `GBW` `> 25 %` below prediction → node self-loading (`C_self / C_total > 0.5`), Miller-multiplied `Cgd` of the next stage, or source degeneration / wire `Rs`.
- `PM` `> 10°` below prediction → complex pole pair, mirror pole `gm_mir/(2π·2·Cgs_mir)`, RHP zero, or CMFB interaction.

Fix the **model understanding** first so your next knob move has `< 20 %` directional error.

## Gate 6 — Morris global screening before multi-knob tuning

Local 1-at-a-time `+20 %` perturbation (`spec_check.py sens`) works well for `1–3` knobs near a valid operating point. When `4–10` candidate knobs exist across nonlinear boundaries:
1. Group symmetric pairs and mirror ratios into shared role variables (`WF_IN`, `L_LOAD`, `M_STAGE2`, `RZ`, `CC`). Never include fixed spec boundaries (`CL_ext`, `VDD`) as free optimizer knobs.
2. Generate a space-filling Morris elementary-effects plan (`R × (k + 1)` runs) and analyze `mu*` (importance) and `sigma` (interaction/nonlinearity):
   ```text
   python <skill>/scripts/spec_check.py morris --knobs "WF_IN:1u:8u,L_LOAD:0.12u:0.6u,ITAIL:10u:80u:log,CC:0.2p:1.5p" --trajectories 4 --levels 4 --out-plan morris_plan.json
   ```
3. Keep only the top `2–4` knobs with large `mu*`. High `sigma / mu* > 0.8` warns that two knobs interact (e.g. `Cc` and `Rz`, or `gm2` and `Cc2`): tune them with a 2-knob recipe or constrained Bayesian optimization rather than independent linear extrapolation.
4. **Search-space boundary-clustering & dead-knob check :** after `≥ 5` trials, run `spec_check.py space --bounds ... --history ...` to flag top candidates piling up against `[lo, hi]` bounds (widen `2×` or unfix coupled bias) and prune low-impact knobs (`|r| < 0.12`).

## Gate 7 — Feasibility-first Pareto selection & statistical yield signoff

1. **Constraint-first ranking:** a candidate with `FoM = 2000` that violates `PM` at `FF_cold` or `swing` at `SS_cold` loses to every candidate that passes **all** hard limits across **all** required conditions (`spec_check.py compare`).
2. **Honest Monte Carlo statistics:** run `spec_check.py yield` on mismatch / MC data (classic `spectre` only). Zero failures in `30` runs bounds failure rate only to `≤ 9.5 %` at 95 % confidence — never report that as "3σ yield". Require `Cpk ≥ 1.10` at the 95 % confidence bound of `mean ± 3σ` (`N ≥ 200`), `std > 0` (proving mismatch models were active), and zero bimodal startup/latchup outliers.
3. **Speed-power ceiling & Pre-to-Post-PEX survival budget:** check `analog_calc.py ftlimit` when `f_target / f_ceil >= 0.50`, `analog_calc.py feedback` for bilateral `R_F || C_F` feedthrough, and `spec_check.py space --spec ... --results ... --pex-shift ...` so schematic margin survives `15–25 %` layout parasitics (`netlist_anatomy.py constraints`). See [references/foundations/speed_power_limit_engine.md](speed_power_limit_engine.md), [references/foundations/proven_methods.md](proven_methods.md) and [references/foundations/sizing_tuning_rules.md](sizing_tuning_rules.md).
