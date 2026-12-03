# Timing Bench: transient path margins

Use these as **path-slack** definitions, not intrinsic Liberty setup/hold constraints. Do not apply them on top of an already derated STA report. On Spectre, use the measurement definitions with verified transient vectors.

## Extract edges before computing slack

For each instance identify its common clock reference (the shared upstream point of the data and capture-clock paths where available), capture data D, slave clock, master internal clock, and the data **seen at the slave input**. A standalone latch needs only common clock, D and local clock. Record actual physical nets: a port alias may be saved under its parent net name. Verify polarity relative to the **probed local clock**, including inversions between common and slave; anchor the reference to the capture event. If data is independently stimulated, document its phase relationship; unrelated clocks do not have a deterministic synchronous slack.

- `td`: common clock → D. `tcs`: common → slave clock (setup). `tcm`: common → master clock (hold). `ti_clk`, `ti_data`: master clock edge or D edge respectively → slave input data. The two internal delays have different triggers.
- Keep setup budget `T`, local clock period and data UI separate (especially half-rate, divided clocks and multiphase muxes). Fold data/internal delays by the configured UI and clock delays by the configured clock period; both-edge clock folding uses a half-period window. Measure the actual transparent window from opening/closing edges, never infer a closing edge from 50% duty.
- Discard startup; interpolate threshold crossings (guide default: half the corner supply for rail-to-rail). For each trigger take the earliest eligible crossing in the configured window, then take min/max **across valid cycles of that corner**. Verify actual evaluate vs precharge edges, thresholds and sampling resolution. A missing probe, spurious glitch or ambiguous cycle wrap is not a zero delay. Cross-check against unfolded waveforms and path depth before accepting a violation or adding a period.

## One calculation, three topologies

Choose `A` (latest data arrival), `C` (earliest setup clock) and `H` (latest hold clock) **within the same corner**:

| Recipe | A | C | H |
|---|---|---|---|
| Monolithic master–slave DFF | `td_max + min(ti_clk_max, ti_data_max)` | `tcs_min` | `tcm_max` |
| Standalone latch, no borrowing | `td_max` | `tc_open_min` | `tc_close_max` |
| Distributed FF: L1 latch → L2 latch or mux | `max(td_max + ti_data_max, tc_open_L1_max + ti_clk_max)` | `tc_open_L2_min` | `tc_close_L1_max` |

For the DFF, take each internal distribution's maximum **before** the minimum. For the distributed FF, trigger `ti_clk` at **L1 opening**, not closing; the max explicitly includes clock-limited arrival and skew. Record which branch dominates before deciding whether to shorten the data logic or the clock path.

```text
raw_setup = T - A + C
raw_hold  = td_min - H
setup = T*(1+k_clk_period) - A*(1+k_data_setup) + C*(1+k_clk_setup)
hold  = td_min*(1+k_data_hold) - H*(1+k_clk_hold)
```

| Coefficient | Illustrative value | Multiplier |
|---|---:|---:|
| `k_clk_period` | −0.05 | 0.95 |
| `k_data_setup` | +0.05 | 1.05 |
| `k_clk_setup` | −0.10 | 0.90 |
| `k_data_hold` | −0.10 | 0.90 |
| `k_clk_hold` | +0.10 | 1.10 |

These are **illustrative factors, not foundry limits**; apply project-specific derating factors. Apply to measured terms in postprocessing, not to the entire slack or to simulator model parameters. Use supplied per-corner characterization in preference to illustrative factors; if using them, label the result provisional. Report raw and derated margins side by side, coefficient source, timing units, measurement extrema, and worst setup and hold corners separately. Under this recipe negative derated margin is a violation; zero has no guardband. MPW, recovery/removal and intrinsic cell characterization require separate sweeps with functional criteria.

Arithmetic check (ps, round numbers): DFF `T=2000`, `td_max=600`, `ti=100`, `tcs_min=60` → raw setup `1360`, derated `1900 − 700×1.05 + 60×0.90 = 1219`. Independent hold example: `td_min=120`, `tcm_max=100` → raw `+20`, derated `108−110=−2`. First verify the capture edge and wrap; if valid, increasing **minimum** data delay may recover hold but consumes setup slack. Remeasure both over the required corners.
