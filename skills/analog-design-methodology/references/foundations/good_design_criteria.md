# What a good analog design is

A good design is **feasible, robust and lean**:
- **Feasible:** every metric passes at every required condition (PVT, load, mode), measured on a valid bench.
- **Robust:** it passes with a target margin, its operating point is healthy at every corner, and it starts up and stays stable.
- **Lean:** no metric is far beyond its need when that excess costs power or area. Margin that buys nothing is waste.

## 1. Margin policy (defaults — use the user's numbers when given)

| Metric type | Target margin at the worst corner | Notes |
|---|---|---|
| Speed: GBW, bandwidth, slew, settling, delay | 10–20 % | the model error at corners is often ~10 % |
| Gain (dB) | 2–3 dB | |
| Phase margin | ≥ 60° worst corner (≥ 45° only if the user accepts ringing) | 60–75° is the healthy window; > 80° usually means too much Cc / power |
| Gain margin | ≥ 10 dB | |
| Offset, noise | spec met at 3σ (MC) with ≥ 10 % margin | report sample count |
| Power, area | under the limit; minimize | these are the objectives |
| Reference accuracy, TC | 10–20 % of the limit | include trim if available |

Write the target margin per metric into spec.json (`target_margin` relative, or `target_margin_abs`). `spec_check.py` then flags `THIN` and `OVER` automatically.

## 2. Operating-point health (check at every corner, not only TT)

1. Every device meant to be saturated has `|VDS| − |VDSAT| ≥ 50 mV` (weak inversion: `|VDS| ≥ 100 mV`) across the full signal swing.
2. Bias currents within ±20 % of design across corners for reference-derived currents (worse means the bias generator needs attention).
3. No systematic offset: in a balanced amplifier the first-stage output DC level equals the mirror node voltage (zero output offset with inputs shorted, before mismatch).
4. Mirror ratios are integer counts of identical unit devices.
5. No node is high-impedance and undefined (floating gate, missing CMFB, missing startup).
6. Circuits with two stable states (bandgap, self-biased references, CMFB loops) have a startup path, verified in transient with slow and fast supply ramps.

## 3. Robustness checklist by block

| Block | Must also hold |
|---|---|
| Any amplifier in feedback | PM ≥ 60° at the min and max load capacitance and at every corner; no multiple unity-gain crossings |
| OTA with CMFB | the CM loop is stable on its own (separate stb); output CM within ±50 mV of target at all corners |
| LDO | stable from zero (or min) load to max load; load-step overshoot within spec; no oscillation at dropout |
| Bandgap | starts up from 0 V at all corners and ramp rates; correct output with min supply |
| Comparator | no metastability-induced error at the specified minimum overdrive and deadline; kickback within budget |
| CTLE / VGA / summer | specs hold at every gain/boost/tap code (min, mid, max); output CM constant over codes; signal peak ≤ 1 dB compression (PAM4: RLM ≥ 0.95); steps monotonic |
| Slicer / link | BER budget closed with noise, residual offset and crosstalk (`serdes_calc.py ber`); every DFE loop meets timing at the slow corner with extracted RC |
| Current DAC (taps, Vref, offset) | monotonic; sources saturated at both ends of the output range at the worst corner; σ(DNL) from `dcmatch`/MC |
| PLL / CDR | phase margin ≥ 55–60° at min and max loop gain (K_vco, I_cp, input jitter); locks from every start-up state; bandwidth ≤ f_ref/10 |
| TX driver | impedance within ±10 % over codes and output voltage; received low-frequency swing still meets the RX need at maximum FFE |

## 4. Over-design check ("just right")

After everything passes (S8):
1. List metrics flagged `OVER` by `spec_check.py` (margin > 3 × target).
2. For each, use the [references/foundations/tradeoff_matrix.md](tradeoff_matrix.md) to find the knob that converts that margin into lower current or smaller area. Examples: GBW 2× over → reduce input-pair current; PM 85° → reduce Cc (also raises GBW, allowing lower current); offset 3σ = 1 mV vs 5 mV limit → shrink input-pair area.
3. Let `spec_check.py sens` rank the knobs (see [references/foundations/sizing_tuning_rules.md](sizing_tuning_rules.md), Rule 5). Change one knob, re-run all conditions, re-check. Stop when no tradeable OVER remains or the next step would make a metric THIN.

Metrics that are naturally far above spec at no cost (e.g. CMRR of a well-matched pair) are not over-design: set `"overdesign_check": false` for them in spec.json.

## 5. Choosing between revisions

1. Same bench, stimulus, loads and condition set for every candidate.
2. `python <skill>/scripts/spec_check.py compare --spec spec.json A.csv B.csv C.csv --names A B C`
3. Discard candidates that fail any hard limit.
4. Discard candidates dominated by another (no better on any objective, worse on at least one).
5. If several survive, present the table with the measured cost of each trade (e.g. "B saves 18 µA but has 3 dB less gain margin") and decide by the user's priority. Ask the user if no priority was given.
6. If no candidate is feasible: report the limiting metric and corner, and propose a topology, bias or spec change. Do not claim success.

## 6. Figures of merit (sanity comparison with published designs)

Rough typical ranges; use them only to notice a design that is far from normal.

| Block | FoM | Typical | Very good |
|---|---|---|---|
| OTA | FoM_S = GBW[MHz]·CL[pF]/P[mW] | 100–500 | > 1000 |
| ADC (Nyquist) | Walden P/(2^ENOB·fs) | 10–100 fJ/conv-step | < 5 fJ/conv-step |
| ADC | Schreier SNDR + 10·log10(BW/P) | 160–170 dB | > 175 dB |
| PLL | 10·log10(σt²·P/1mW) | −225 to −235 dB | < −245 dB |

Compute with `analog_calc.py fom ...`.

## 7. When to stop tuning and change something bigger

Change topology, bias scheme or ask about the spec when any of these is true:
- three one-knob changes on the same metric failed (S6 rule);
- the fix needs more than ~2× power and another topology is known to do better (e.g. gain > 60 dB from a single-stage 5T OTA → folded cascode or two-stage);
- fixing one metric always breaks another hard metric at the same corner (no feasible region with this topology).

Before reporting "cannot meet the spec", list what was kept fixed and bound the metric with a calculator: [references/foundations/workflow_playbook.md](workflow_playbook.md), section 5.

## 8. Handing off to an optimizer

Only after the bench is valid and repeatable. Expose independent, legal parameters (shared variables for matched devices and ratios); define hard limits, one objective, a budget, and the validation corners. Use a simple sweep for one knob. If the Virtuoso bridge toolkit ships an optimizer skill, it describes optional scipy/TuRBO flows. Re-simulate the optimizer's chosen point in Maestro at all conditions before accepting it; record invalid evaluations separately from spec failures.
