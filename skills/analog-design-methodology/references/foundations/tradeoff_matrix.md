# Trade-off matrix: what each knob does

For the effect of W, L and current on one transistor and for choosing which device to resize, read [references/foundations/sizing_tuning_rules.md](sizing_tuning_rules.md) first.

Use this before every S6/S8 change: pick the knob that moves the failing metric in the right direction **and** costs the metric that has the most margin. Write the expected effects in design_state.md before simulating.

Legend: ↑ increases, ↓ decreases, ≈ roughly unchanged, ↑↑ strong effect.

## Device-level knobs (one transistor or one matched group)

| Knob (others fixed) | gm | gds / rout | gm/gds | Speed (fT, poles) | Headroom used | Noise (if signal device) | Matching | Area | Power |
|---|---|---|---|---|---|---|---|---|---|
| ID ↑ at fixed gm/ID (W scales with ID) | ↑ | gds ↑ | ≈ | ≈ fT, but node caps ↑ with W | ≈ | ↓ | ↑ (larger area) | ↑ | ↑ |
| gm/ID ↑ at fixed ID (W ↑) | ↑ | ≈ | ↑ slightly | fT ↓ | ↓ | ↓ | pair offset ↓, mirror current match ↓ | ↑ | ≈ |
| L ↑ at fixed ID and gm/ID (W ↑ too) | ≈ | ↓ | ↑↑ | ↓↓ (caps ∝ W·L) | ≈ | 1/f noise ↓ | ↑ | ↑↑ | ≈ |
| W·L area ↑ at fixed gm/ID | ≈ | ≈ | ≈ | ↓ | ≈ | 1/f ↓ | ↑ (σ ∝ 1/√(WL)) | ↑ | ≈ |
| Add cascode | ≈ | rout ↑↑ (× gm·ro) | ↑↑ | adds a pole (usually high) | ↑ (one more Vdsat) | ≈ | ≈ | ↑ | ≈ / ↑ bias |

## Amplifier knobs

| Knob | Gain | GBW | PM | Slew | Noise | Swing | Power |
|---|---|---|---|---|---|---|---|
| Input pair gm ↑ at fixed current (higher gm/ID, wider W) | ↑ slightly | ↑ | 2-stage: ↓ (GBW moves toward p2) | ≈ | ↓ | ≈ | ≈ |
| Tail current ↑ at fixed gm/ID | ≈ (gm and gds both scale) | ↑ | 2-stage: ↓ | ↑ | ↓ | ↓ slightly | ↑ |
| Load capacitance CL ↑ | ≈ | 1-stage: ↓ | 1-stage: ↑; 2-stage: ↓ | ↓ | kT/C noise ↓ | ≈ | ≈ |
| Miller Cc ↑ | ≈ | ↓ | ↑ | ↓ | ≈ | ≈ | ≈ |
| 2nd-stage gm (gm6) ↑ | ↑ | ≈ | ↑ (p2 and RHP zero move up) | output slew ↑ | ≈ | ≈ | ↑ |
| Nulling resistor Rz = 1/gm6 → larger | ≈ | ≈ | ↑ until zero goes LHP near GBW, then ↓ risk | ≈ | ≈ | ≈ | ≈ |
| Longer L on gain devices | ↑↑ | ↓ (more parasitic C) | ↓ if parasitic pole drops | ≈ | 1/f ↓ | ≈ | ≈ |
| Cascoding the first stage | ↑↑ | ≈ | ≈ / ↓ slightly | ≈ | ≈ | ↓ | ≈ |
| Raise VDD (if allowed) | ≈ | ≈ | ≈ | ≈ | ≈ | ↑ | ↑ |

## The price list: what a better spec costs

Most analog trade-offs end in power or area. Use these scalings to judge whether a fix is cheap or expensive:

| Improve | By | Costs (first order) |
|---|---|---|
| Thermal-noise voltage (input-referred) | ÷2 | gm × 4 → current × 4 at the same gm/ID |
| kT/C noise | ÷2 (6 dB SNR) | C × 4 → for the same speed, gm and current × 4 |
| Random offset σVos | ÷2 | W·L × 4 (area × 4, gate capacitance × 4, speed ↓) |
| Single-stage GBW at fixed CL | × 2 | gm × 2 → current × 2 |
| DC gain | + 20 dB | cascode (swing ↓) or extra stage (compensation, power) or longer L (speed ↓) |
| Slew rate at fixed C | × 2 | current × 2 |
| ADC resolution | + 1 bit (thermal-noise limited) | C × 4, power × 4 |

A fix that costs ×4 power for a metric that is already 10% over the limit is usually the wrong fix: look for a knob whose cost lands on a metric with large margin.

## Block-specific couplings to remember

- **Two-stage Miller:** PM, GBW and power are coupled through gm6/gm1 and Cc/CL. Fix PM by raising gm6 or Cc, never by lowering CL (CL is given).
- **Folded cascode:** output swing vs gain (cascodes eat headroom); the folding current sources add noise and capacitance at the folding node (non-dominant pole).
- **LDO:** load-step droop vs quiescent current vs stability across load; bigger pass device → better dropout but larger gate capacitance → lower pole at the gate.
- **Bandgap:** TC vs area (resistor and BJT ratio), PSRR vs headroom (cascodes), startup robustness vs power.
- **StrongARM comparator:** offset/noise (input pair size) vs speed and kickback; latch speed vs power per decision.
- **Any feedback loop:** more loop gain → better accuracy but harder stability.
