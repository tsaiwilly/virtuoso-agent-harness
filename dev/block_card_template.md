# Block card: <name>

Devices: <list every device with its role and type, e.g. M1/M2 NMOS input pair ...>

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| | |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|

## Key equations

- `<equation>` (state the assumption it needs)

## Sizing procedure

1. <step with a command: python <skill>/scripts/analog_calc.py ...>
2. <step with default gm/ID and L per device role>

## Device-by-device tuning

| Device | Mainly sets | W ↑ (or value ↑) | Side effect / other move | Stop when |
|---|---|---|---|---|

**Tuning order**
1. <operating point and headroom first, then speed, stability, gain, large-signal, noise/mismatch, power trim>

**Recipes**
- <"more X without losing Y": the two-knob move>

## Testbench and measurements

Bench A — <what, which analysis, which load>
| Metric | How (Maestro expression or analog_calc command) |
|---|---|

## Sanity ranges (bench bug if outside)

- <value outside X → likely bench cause>

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|

## Trade-offs

<2–4 sentences: which specs fight each other through which knob>

## Worked example (hypothetical LUT values; shows the procedure)

<spec → tool command → numbers → one THIN/FAIL found → one fix → result>
