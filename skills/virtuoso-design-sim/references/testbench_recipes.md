# Testbench (`tb_<dut_cell>`): construction rules and recipes by measurement

## Construction (always)

1. Read the DUT symbol terminals with `client.symbol.read_ports(lib, dut_cell)`.
2. Place `<lib>/<dut_cell>/symbol` + `analogLib` sources/loads in `with client.schematic.create(lib, tb_cell) as sch:`, then set parameters with `vb.set_cdf_params(...)`.
3. Sources with **verified** CDF parameter names:
   - `analogLib/vpulse` (preferred for pulse): `vdc`, `v1`, `v2`, `td`, `tr`, `tf`, `pw`, `per`.
   - `analogLib/vsin` (preferred for sine/AC): `vdc`, `acm`, `va`, `freq`, `td`.
   - `analogLib/vsource` (all-in-one): **Gotcha** — defaults to `srcType="sine"`; for pulse you **MUST** pass `"srcType": "pulse"`, else Virtuoso emits `type=sine` and drops `v1`/`v2`/`tr`/`tf`/`pw`/`per`.
   - `analogLib/vdc` (`vdc`), `analogLib/gnd`, `analogLib/res` (`r`), `analogLib/cap` (`c`).
4. Any other component (`idc`, `ipulse`, `ipwl`, `vpwl`, `vcvs`, `iprobe`, `port`, `nport`, `ideal_balun`, `diffstbprobe`, `vbit`, `vprbs`, `ind`, `mind`, `switch` …): first run `python <skill>/scripts/inspect_cell_info.py --lib analogLib --cell <name>` to confirm that the cell exists on this installation and to read its **pin names and CDF parameter names**. Use exactly what it prints. IF the cell does not exist, use the fallback given in the recipe.
5. **Clean wire labeling**: `vb.label_wires_clean(client, lib, tb_cell, {("V_IN", "PLUS"): "VIN", ("U_DUT", "out"): "VOUT"})` (attaches to existing wires, avoiding `Floating net` stub warnings from `schematic_label_instance_term`).
6. Verify `client.schematic.check_and_save(lib, tb_cell)` (`check_error_count == 0`; inspect `diagnostics` for unintentional floating wires).
7. Name every net you will measure (`VIN`, `VOUT`, `OUTP`, `OUTN`, `VDD`) and every source (`V_VDD`, `V_IN`, `I_LOAD`): expressions and current readback need these names.
8. Use design variables for every value you will sweep (`VDD`, `VCM`, `CL`, `ILOAD`, codes).

## Bench validity checklist (run before trusting any number)

- [ ] every DUT pin is connected to a source, a load or a named net (no floating bias or supply pin)
- [ ] exactly one `gnd` reference; the supplies return to it
- [ ] the load is the real next stage or the capacitance/resistance stated in the spec
- [ ] the source impedance is the real one (50 Ω port, previous-stage output resistance, or ideal on purpose)
- [ ] DC operating point read back and compared with the hand design ([references/results_handoff.md](results_handoff.md), S4 gate)
- [ ] the stimulus measured **at the DUT pin** has the planned amplitude, common mode and timing

A simulation that runs with the wrong excitation is `INVALID`: repair the bench, do not resize the DUT.

## Recipes

Each recipe lists what to place, which analysis, and what to record. Output expressions: `<analog-skill>/references/verification/maestro_expressions.md` (`<analog-skill>` = folder of the `analog-design-methodology` skill). Analysis setup: [references/maestro.md](maestro.md) or [references/spectre_standalone.md](spectre_standalone.md).

| Measurement | Place | Analysis | Record |
|---|---|---|---|
| **DC operating point** (always first) | supplies, bias sources, inputs at their DC level | `dc` with `saveOppoint` | node voltages, supply current, device `id/gm/vds/vdsat/region` |
| **Differential small-signal gain** | two input sources at the same DC level `VCM`; AC amplitude 0.5 on each with opposite phase (second source: AC phase 180 — read the vsin CDF for the phase parameter name), or one AC source + `ideal_balun`; load `CL` on each output | `ac` | `VF(outp) − VF(outn)` gain, bandwidth |
| **Open-loop gain of a high-gain amplifier** (output would rail without DC feedback) | resistor of 1 GΩ from output to the inverting input, capacitor of 1 F from the inverting input to ground, AC source on the non-inverting input | `ac` | A0, GBW, phase at unity gain |
| **Loop gain / phase margin** | amplifier in its real feedback configuration; an `iprobe` (0 V source as fallback) inserted **in series in the feedback wire**, at a point where one side is a low impedance and the other a high impedance (e.g. between the output and the feedback network) | `stb` with the probe instance | loop gain, PM, GM; export `loopGain` → `analog_calc.py pm` |
| **Differential / common-mode loop** | `diffstbprobe` in the two feedback wires | `stb` (differential, then common-mode) | PM of both loops |
| **Step response, slew, settling** | unity-gain (or specified gain) feedback; `vpulse` input with the specified step size around `VCM`, edge ≤ 1/10 of the expected response time; both directions | `tran` (stop ≥ 10 × expected settling time) | waveform → `analog_calc.py step` |
| **Noise** | same bench as the gain measurement; the input source is the reference for input-referred noise | `noise` (output nodes + input source) | output noise density → integrate over the stated band |
| **PSRR / CMRR** | PSRR: AC = 1 on the supply source only, inputs at DC. CMRR: the same AC on both inputs | `ac` | `dB20(VF(out))` = feedthrough |
| **Offset / mismatch** | unity-gain buffer, input at `VCM` | `dcmatch` on the output node, then `dc` under Monte Carlo (classic spectre only, model section with mismatch statistics) | 3σ and contributors from `dcmatch`; `VDC(out) − VDC(in)`: mean, sigma. A variation of 0 is `INVALID` |
| **Temperature sweep (reference)** | DUT with nominal supply and load | `dc` sweeping temperature | VREF vs temperature → `analog_calc.py tc` |
| **Start-up** | supply as `vpulse`/`vpwl` ramp from 0 (fast and slow ramps) | `tran` | time to settle, final value, start-up branch current afterwards |
| **LDO load step** | `ipulse` (or `ipwl`) load from min to max with the specified edge; output capacitor with its ESR as a series `res` | `tran` | undershoot, overshoot, settling |
| **Static linearity (CTLE, VGA, summer)** | differential DC input swept ±max amplitude (sweep a variable `VDIFF`; sources `VCM + VDIFF/2` and `VCM − VDIFF/2`) | `dc` sweep | `vin,vout` table → `serdes_calc.py lin` |
| **Code sweep (gain steps, tap DAC, Vref DAC, PI)** | drive each control bit from a `vdc` whose value is a design variable (`B0`…`Bn` = 0 or VDD), or one variable `CODE` if the DUT takes an analog control | one run per code (`scripts/run_variants.py`) | `code,value` table → `analog_calc.py dnl` |
| **Clocked comparator / slicer** | `vpulse` clock with real edge times; differential DC input `VCM ± VIN/2` with `VIN` as a variable | `tran` over ≥ 3 clock periods; sweep `VIN` | clk→Q delay vs overdrive; decision polarity |
| **S-parameters / return loss** | `port` on each terminal pair (reference impedance = line impedance); termination codes at their calibrated value | `sp` | S11, S21 |
| **Eye through a channel** | bit source (`vprbs` or `vbit`; fallback: `vpwl`/`vpwlf` with a generated bit pattern) → channel as `nport` with the Touchstone file → DUT | `tran`, discard the start-up bits | differential waveform folded at the UI; sampled value at the decision instant |
| **Periodic noise / jitter (VCO, clock buffer, sampler)** | circuit running periodically from a clock or as an oscillator | `pss` then `pnoise` | phase noise → `analog_calc.py jitter` |
| **Supply-induced jitter** | small sine (`vsin`) in series with the supply at the noise frequency | `tran` | edge time shift vs supply amplitude |

### Notes that prevent the usual mistakes

- **Differential drive:** both inputs must carry the same DC common mode; the AC or step is applied differentially. Driving one input and holding the other at DC is a single-ended bench (allowed only when the spec says so).
- **stb probe position:** the probe must cut the whole loop once. If part of the feedback current bypasses the probe (a second path), the loop gain is wrong.
- **Large R / large C trick:** it defines DC only; check that the DC operating point at the output is mid-range before reading AC.
- **Transient time step:** for sampled or fast-edge circuits set a maximum step ≤ 1/20 of the fastest edge or use `errpreset=conservative`; for long runs save only the needed nets.
- **Code sweeps:** digital control pins must be driven to full 0/VDD levels; a floating control pin makes the result `INVALID`.
- **One input source for dc, ac, stb and tran:** place a `vpulse` from the start with `v1 = VCM`, `v2 = VCM+VSTEP`, AC magnitude 1 and `VSTEP = 0` as the base value; a transient only overrides `VSTEP`. To replace a source in an existing testbench: inside `client.schematic.modify(...)`, `sch.add('dbDeleteObject(dbFindAnyInstByName(cv "V_IN"))')` then create the new instance at the same coordinates; the labelled stubs reconnect.
- **Input and output common mode differ** (low supply, folded cascode): unity feedback through a DC source, `OUT → iprobe → vdc(VSH) → inverting input`. The feedback factor stays 1, `stb` works, and a sweep of `VSH` gives gain against output voltage.
- **Loop inside the DUT** (bandgap, LDO, bias loop): make the two sides of the loop DUT pins and join them through the `iprobe` in the testbench.
- **Load type:** an ideal current source has no resistance; loop gain and output pole differ from a resistor load. Use what the spec defines.
- **Step size:** in a unity-gain buffer the step moves the input common mode; keep both levels inside the input range.
- **Loads on clocked nodes:** include the real load (next latch, wire capacitance); a comparator without its load is too fast and too quiet.
