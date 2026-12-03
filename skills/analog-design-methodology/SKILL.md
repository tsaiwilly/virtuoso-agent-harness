---
name: analog-design-methodology
description: "Use when designing, sizing, tuning transistor W/L/current, debugging, optimizing or verifying any analog/mixed-signal, power, RF or SerDes IC, or when choosing topologies/revisions: 5T/Miller/folded-cascode/multistage NMC/RNMC/gain-boosted/rail-to-rail OTA, CMFB, LDO, bandgap, current reference/DAC, StrongARM comparator, T/H switch, SAR ADC, Delta-Sigma, TIA, Active-RC/Gm-C/SC filter, LC/Ring VCO, charge pump, Buck/Boost, level shifter; SerDes (PCIe, DP/eDP, USB, DDR, UCIe): Touchstone s4p, T-coil, CTLE, VGA, DFE, slicer, BER, TX FFE, PLL, CDR, PI, jitter; gm/ID LUT, nodal poles/damping, Morris sensitivity, Monte Carlo yield, PVT. 類比IC設計、MOS尺寸、ADC、濾波器、VCO、電源、SerDes、優化與驗收。"
---

# Analog and SerDes design: spec -> hand design -> bench -> verify -> tune -> right-size

Compute first, simulate second, change one thing at a time, and stop when every spec passes at the worst corner **with target margin and no wasted power**. Use `virtuoso-design-sim` for Virtuoso/Maestro/Spectre actions.

## Paths & tools (never do mental arithmetic)

- `<skill>` = folder of this SKILL.md; keep `design_state.md`, `spec.json` and CSVs in the work folder.
- Prefer MCP tools `skill_search`, `skill_read`, `run_tool` when offered; else Python 3 (`-h` lists options). Paste outputs into `design_state.md`.

| Script | Subcommands |
|---|---|
| `python <skill>/scripts/analog_calc.py <cmd>` | `ftlimit`, `feedback`, `adcdiag`, `dsm`, `rf`, `buckcomp`, `parcap` · `ota5t`, `miller`, `fc`, `rfc`, `fia`, `ccia`, `lna`, `ldo`, `vco`, `sar` · `nodal`, `dcpath` · `gmid`, `lut` · `pm`, `step`, `clock`, `dac`, `dnl`, `sh`, `noise`, `ktc`, `pelgrom`, `tc`, `jitter`, `fom`, `enob` |
| `python <skill>/scripts/serdes_calc.py <cmd>` | `s4p` · `mmse` · `tiadc` · `sspll` · `fracpll` · `ilcm` · `cdrpi` · `eye`, `ber`, `tj`, `ctle`, `tcoil`, `txdrv`, `pll`, `cdr`, `lin`, `rlm`, `sevref` |
| `python <skill>/scripts/gmid_lut.py <cmd>` | `netlist`, `build`, `show`: PDK gm/ID table from Spectre runs |
| `python <skill>/scripts/skill_search.py <cmd>` | `search <words>` (`--all`) · `show <file> --section "<heading>"` · `list` |
| `python <skill>/scripts/spec_check.py <cmd>` | `check` · `pred` · `sens` · `morris` · `space` (bound & PEX guard) · `compare` · `yield` |
| `python <skill>/scripts/design_flow.py <cmd>` | `init`, `next`, `gate`, `skip`, `reopen`, `log`, `exception`, `note`, `status`: stage and next step |

## Read exactly the files you need

**Foundations**

| You are about to... | Read first |
|---|---|
| Choose gm/ID, L, W for a new transistor | [gm/ID cheat sheet](references/foundations/gmid_cheatsheet.md) |
| Resize any transistor (W, L, current, fingers) or pick which one to change | [sizing and tuning rules](references/foundations/sizing_tuning_rules.md) |
| Explain a trade-off between specs | [trade-off matrix](references/foundations/tradeoff_matrix.md) |
| Decide margins, judge "good enough", pick a revision | [good design criteria](references/foundations/good_design_criteria.md) |
| Size for offset/matching, plan layout constraints | [matching and layout](references/foundations/matching_layout.md) |
| No card fits the circuit, or speed/power must go to the limit | [reasoning engine](references/foundations/circuit_reasoning_engine.md), [speed-power limit](references/foundations/speed_power_limit_engine.md), [closed-loop](references/foundations/end_to_end_closed_loop.md), [invention](references/foundations/self_evolving_invention.md), [proven methods](references/foundations/proven_methods.md) |

**Block cards** (sizing procedure, device-by-device tuning, testbench, sanity ranges, debug table, worked example)

| Block | Card |
|---|---|
| 5T OTA / two-stage Miller / folded cascode | [ota_5t](references/blocks/ota_5t.md) / [ota_two_stage_miller](references/blocks/ota_two_stage_miller.md) / [ota_folded_cascode](references/blocks/ota_folded_cascode.md) |
| 3-stage NMC/RNMC, gain-boost, rail-to-rail & CMFB / RFC, Class-AB, FIA & Ringamp | [ota_multistage_cmfb](references/blocks/ota_multistage_cmfb.md) / [ota_classab_rfc_dynamic](references/blocks/ota_classab_rfc_dynamic.md) |
| Chopper CCIA/CFIA, auto-zero, RRL/CIBL & neural/sensor AFE | [precision_instrumentation_chopper](references/blocks/precision_instrumentation_chopper.md) |
| LDO, bandgap, sub-1V Banba / subthreshold CMOS ref, temp sensor & fast FVF capless LDO | [ldo](references/blocks/ldo.md) / [bandgap](references/blocks/bandgap.md) / [sub1v_references_fvf_ldo](references/blocks/sub1v_references_fvf_ldo.md) |
| Charge pump, Buck-Boost & cross-domain level shifters | [dcdc_chargepump_levelshifter](references/blocks/dcdc_chargepump_levelshifter.md) |
| Current reference/mirrors / current DAC (DFE taps, dLev, offset) | [bias_current_reference](references/blocks/bias_current_reference.md) / [current_dac](references/blocks/current_dac.md) |
| StrongARM, double-tail / FIA comparator & memory sense amps | [comparator_strongarm](references/blocks/comparator_strongarm.md) / [dynamic_comparators_senseamp](references/blocks/dynamic_comparators_senseamp.md) |
| Bootstrapped T&H switch / SAR ADC & Delta-Sigma | [sample_hold_switch](references/blocks/sample_hold_switch.md) / [adc_sar_deltasigma](references/blocks/adc_sar_deltasigma.md) |
| TIA, Active-RC, Gm-C & Switched-Capacitor filters | [filters_tia_sc](references/blocks/filters_tia_sc.md) |
| LC/Ring VCO / class-C, harmonic-shaped tank (2nd/3rd harmonic) & multi-core VCO / RF LNA & Mixer | [oscillator_vco](references/blocks/oscillator_vco.md) / [vco_harmonic_multicore_classf](references/blocks/vco_harmonic_multicore_classf.md) / [rf_lna_mixer_pa](references/blocks/rf_lna_mixer_pa.md) |

**SerDes — always read [link architecture](references/serdes/link_architecture.md) first (budgets; differential links are the default), then one card**

| Block | Card |
|---|---|
| Termination, ESD, T-coil, AC coupling, passive EQ | [rx_frontend_passive](references/serdes/rx_frontend_passive.md) |
| CTLE (tunable R/C, negative-C, linearity) | [ctle](references/serdes/ctle.md) |
| VGA | [vga](references/serdes/vga.md) |
| DFE summer, h1 vs h2..hN, half/quarter-rate | [dfe_summer](references/serdes/dfe_summer.md) |
| Slicer sensitivity, noise, offset, BER | [slicer_ber](references/serdes/slicer_ber.md) |
| TX FFE, SST/CML driver, serializer output | [tx_ffe_driver](references/serdes/tx_ffe_driver.md) |
| PLL (CP-PLL) / DTC fractional-N (gain calibration, reference buffer, cascaded) / MDLL, injection locking & quadrature DLL | [pll](references/serdes/pll.md) / [fractional_pll_dtc_cascaded](references/serdes/fractional_pll_dtc_cascaded.md) / [mdll_ilcm_dll_clocking](references/serdes/mdll_ilcm_dll_clocking.md) |
| CDR loop (low-latency P path, jitter-attenuating retimer, referenceless, PAM4) | [cdr](references/serdes/cdr.md) |
| Phase interpolator (CML, CMOS, integrating, rotation spurs) | [phase_interpolator](references/serdes/phase_interpolator.md) |
| Clock distribution (CMOS/CML/resonant, PSIJ), DFE/MUX timing | [clocking_datapath_timing](references/serdes/clocking_datapath_timing.md) |
| Single-ended RX (DDR) / die-to-die (UCIe), mux-driver TX & linear-drive optics | [single_ended_rx](references/serdes/single_ended_rx.md) / [ucie_d2d_optical_lpo](references/serdes/ucie_d2d_optical_lpo.md) |
| ADC-based PAM4 RX (wideband AFE, TI-SAR ADC, DSP FFE & MLSD) | [adc_dsp_receiver](references/serdes/adc_dsp_receiver.md) |
| Sub-sampling PLL, QEC/DCC & jitter transfer / SS-LMS, baud-rate CDR & COM | [sspll_quadrature_clocking](references/serdes/sspll_quadrature_clocking.md) / [adaptive_loops_com](references/serdes/adaptive_loops_com.md) |

**Measurement and verification**

| You are about to... | Read first |
|---|---|
| Write Maestro output expressions | [Maestro expressions](references/verification/maestro_expressions.md) |
| Pick tests, negative controls, cross-PDK porting & chip integration | [verification matrix](references/verification/verification_matrix.md), [IP governance & chip integration](references/verification/ip_governance_chip_integration.md) |
| Loop stability (stb) details | [loop and OTA](references/verification/loop_and_ota.md) |
| Channel S-parameters, eye comparison, IBIS-AMI & PAM4 burst signoff | [channel and CTLE](references/verification/channel_and_ctle.md), [IBIS-AMI & PAM4 signoff](references/verification/ibis_ami_pam4_signoff.md), [PHY paths](references/verification/phy_converter_paths.md) |
| ADC FFT/INL, slicer timing search, phase noise → jitter | [sampled measurements](references/verification/sampled_measurements.md) |
| Rail current, EM/IR, self-heating, STA | [power and timing](references/verification/power_and_timing.md) |
| DFF/latch setup-hold from transients | [timing bench](references/verification/timing_bench.md) |

One section is enough, or no row fits: `skill_search.py search <block> <symptom or spec>`, then `show` with the printed path and heading. No card for the circuit: the closest card gives the method, never the numbers ([playbook §10](references/foundations/workflow_playbook.md)).

## Stages and gates

State = `design_state.md` ([template](templates/design_state.md)): **every turn starts with `design_flow.py next`, every step ends with `design_flow.py gate`.** Vague request, what to ask, stuck, "cannot meet spec": [workflow playbook](references/foundations/workflow_playbook.md).

**S1 Spec.** Write `spec.json` ([example](templates/spec_example.json)): every metric with unit, min/max and conditions. **≥17 corners, never a 3-corner shortcut:** follow the user's Maestro setup (`vb.read_maestro_corners_and_vars`), else `(TT, normal_V, 85°C)` + `{SS,FF,SF,FS} × {low_V,high_V} × {-40°C,125°C}`; ask `(normal_V, low_V, high_V)` of **each** TB voltage source, save it in `AGENTS.md`. Mark unconfirmed limits `ASSUMED`.

**S2 Topology.** Justify the topology in one sentence from the card's "when to use" table.

**S3 Hand design.** Build PDK tables (`gmid_lut.py`) when missing. Size with calculators; record role, bias, gm/ID, L, W, ID and source (`LUT`/`EKV`). Gate: predicted specs + headroom (`dcpath`) pass before SPICE.

**S4 Build and prove the bench.** Build clean DUT + `tb_` cell (`virtuoso-design-sim`). Bench gate (else `INVALID`): rails/bias/stimulus/load verified, converged numbers. Check DC OP (`op_table.py`: ID within ±30%, intended region on static FETs; clocked/oscillating: each phase or steady state; a miss on a proven bench → redo S3).

**S5 Nominal measurement.** Export `metric,condition,value` CSV; run `spec_check.py check` & `pred`. Diagnose any >2x / >3 dB gap before tuning. Check worst corner once.

**S6 Tune.** Use the card's tuning table; run `spec_check.py sens` (2–3 knobs) or `morris` (≥4 knobs). Change one knob, re-simulate, `design_flow.py log` each try; 3 failed tries → escalate (playbook §5). Final sizes go into the cell; re-measure from its netlist.

**S7 Corners, codes and mismatch.** Run all ≥17 `spec.json` conditions (`netlist_tool.py pvt17` or Maestro). Mismatch: classic `spectre` only (`dcmatch` + `mc`, never Spectre X); verify Cpk, CI & zero bimodal outliers (`spec_check.py yield`). Zero spread = `INVALID`.

**S8 Right-size.** Fix `THIN` first; trade `OVER` (>3x target margin) for lower power/area via `sens` until all conditions PASS with no `THIN`.

**S9 Report**: verdict + limiting corner; `spec_check.py` worst-case table; final W/L/fingers/ID table; trade-offs; NOT RUN items (PEX, EM/IR, link).

## Status words

`PASS` measured and meets limit. `FAIL` valid measurement violates limit. `INVALID` bench/simulation problem (floating node, wrong stimulus, nonconvergence, stale data): fix the bench. `NOT RUN` not simulated.

## Comparing revisions

Same bench, stimulus, load, conditions for every candidate, then `spec_check.py compare`: drop infeasible and dominated ones; the user's priority decides among the rest (ask if none).
