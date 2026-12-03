# Block card: bandgap voltage reference

See the `serdes-circuit-anatomy` skill (card `bandgap_master_bias_anatomy.md`) for how to read a bandgap and bias netlist.

Default topology (op-amp based, PNP): Q1 (1 unit) and Q2 (N units, e.g. N = 8 in a 3×3 common-centroid array) as diode-connected substrate PNPs; R1 in series with Q2; equal top resistors R2 (or equal PMOS current sources) in both branches; op-amp forces the two branch top nodes equal; output VREF from a third mirrored branch through R3 + Q3, or from the R2 node. Plus a startup circuit.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| VREF ≈ 1.2 V and VDD ≥ ~1.5 V | VDD < ~1.4 V or VREF < 1 V needed → current-mode (Banba) bandgap: sum PTAT and CTAT currents into a resistor |
| TC 5–30 ppm/°C, untrimmed accuracy ~1–2 % | ppm-level accuracy → curvature correction + trimming + chopping the op-amp |
| Substrate PNP available in the PDK | no BJT → MOS subthreshold reference (worse TC/spread) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| VREF | 1.15–1.25 V (classic), any value (current-mode) |
| TC (box, −40…125 °C) | 10–30 ppm/°C untrimmed; < 10 with curvature correction |
| Spread (3σ, untrimmed) | 1–2 % |
| Line regulation | < 1 mV/V |
| PSRR at DC | 50–70 dB |
| Supply current | 5–50 µA |
| Startup | guaranteed from 0 V for all ramp rates |

## Key equations

- `ΔVBE = UT·ln(N)` (equal currents, area ratio N); `UT = kT/q` (0.0862 mV/K × T)
- PTAT current `I_PTAT = UT·ln(N)/R1`
- Classic output: `VREF = VBE1 + (R2/R1)·UT·ln(N)` (with resistive top loads)
- Zero-TC condition: `(R2/R1)·ln(N)·(k/q) = −dVBE/dT` ≈ 1.6–2.0 mV/K → `(R2/R1)·ln(N) ≈ 18–23`. With N = 8 (ln 8 = 2.08): R2/R1 ≈ 9–11.
- Residual TC is a parabola (VBE curvature): apex should sit near the middle of the temperature range.
- Op-amp offset is amplified: `ΔVREF ≈ Vos·(1 + R2/R1)` → op-amp offset usually dominates spread. Use large input devices (Pelgrom), or chopping.
- Current-mode (Banba): `I = VBE/R_ctat + UT·ln(N)/R1`, `VREF = I·R_out` → any VREF ≥ ~0.3 V.

## Sizing procedure

1. Pick N = 8 (3×3 array with Q1 in the center) and branch current I (5–20 µA per branch from the power budget).
2. R1 = UT·ln(N)/I (at 27 °C: 25.9 mV × 2.08 / I). R2 from the zero-TC ratio, then fine-tune by a DC temperature sweep (step 7).
3. Op-amp: input CM ≈ VBE (0.5–0.8 V) → PMOS-input pair usually; gain ≥ 60 dB for good line regulation; offset 3σ from Pelgrom × (1 + R2/R1) must fit the VREF spread spec.
4. Current sources: long L (4–10 × Lmin), low gm/ID (5–8) for matching and rout.
5. Startup: a circuit that injects current when the core current is zero and turns itself off after startup (e.g. detect a low node voltage with an inverter, inject through a small device). Make sure it does not stay on in the normal state (check its current at all corners).
6. Resistors: same type and width, unit segments, interdigitated; plan a trim (e.g. tapped R2) if spread spec < untrimmed spread.
7. Simulate VREF vs temperature at TT; adjust R2/R1 so the apex is near mid-range; then all corners. One step is enough: `Δ(R2/R1) = −(average slope of VREF in V/K)/((k/q)·ln N)` = slope / 0.179 mV/K for N = 8; one such step normally moves the apex to mid-range.

Rules to apply:
- **Start-up is not optional.** The nominal DC run and `dcmatch` found the right state; Monte Carlo on a self-biased reference can land some samples in the zero-current state (VREF near 0 V) because an op-amp offset of the wrong sign holds it there. `results_to_csv.py mc` (`virtuoso-design-sim`) reports such samples as "another operating state". A small start-up current (a few % of the core current) into the Q1 node removes them but shifts VREF and the apex: re-trim R2/R1 afterwards.
- **Spread:** an op-amp sized only for speed gives a large 3σ spread; enlarging the pair and the mirror reduces it as 1/√area; the mirror needs low gm/ID as well (its error is multiplied by gm3/gm1).
- **Loop measurement:** make the op-amp output and the top of the resistors two DUT pins and join them in the testbench through the `iprobe`.
- **Names:** do not call design variables `R1`, `R2`, `C1` … A model file can define the same name and silently replace your value (symptom: VREF ≈ VBE). `run_spectre.py` of `virtuoso-design-sim` reports it as `INVALID`.

## Device-by-device tuning

| Element | Mainly sets | Larger | Smaller | Stop when |
|---|---|---|---|---|
| BJT ratio N (Q2/Q1) | ΔVBE = UT·ln N → PTAT signal size; sensitivity to op-amp offset | ΔVBE ↑ → offset matters less (error ∝ Vos/ΔVBE); area ↑ | 8 is the usual choice (3×3 array); 24 (5×5) for low offset sensitivity | — |
| Branch current (through R1) | VBE level and its curvature; noise; sensitivity to leakage at hot | noise ↓; BJT series resistance and high-injection errors ↑; power ↑ | hot-corner leakage and β variation disturb VBE | 5–20 µA per branch, emitter current density inside the PDK's modelled range |
| R1 (PTAT resistor) | branch current I = ΔVBE/R1 | I ↓ | I ↑ | unit resistor ≥ 5–10 squares, width ≥ 2–3 × minimum for matching |
| R2 (gain resistor) | PTAT gain R2/R1 → slope of VREF vs T | VREF slope more positive | more negative | apex of the VREF(T) parabola at mid-range (±10 °C) |
| Op-amp input pair | offset × (1 + R2/R1) → main part of VREF spread; 1/f noise | area ↑ → offset ↓ (σ ∝ 1/√WL); input C ↑ (loop pole ↓) | — | 3σ VREF spread spec met in MC |
| Op-amp gain / current | line regulation, PSRR, loop bandwidth | loop gain ↑, bandwidth ↑ → check loop PM | — | PM ≥ 60° (the core + op-amp is a feedback loop: run stb) |
| PMOS mirrors (current-mode or mirrored output branch) | current matching → VREF error; rout → PSRR | W·L ↑ (W/L kept): matching ↑; L ↑: rout ↑ | — | gm/ID 5–8, L ≥ 4 × Lmin; cascode if line regulation fails |
| Start-up device | start-up current into the core; must turn off afterwards | starts faster and more surely; risk of staying partly on (VREF error, extra current) | may not start at slow/cold | its current < 1 % of branch current after start-up at every corner |
| Compensation / output filter cap | loop PM; noise bandwidth; start-up time | PM ↑ (if placed at the dominant node), noise ↓, start-up slower | — | — |

**Tuning order**
1. Make it start and settle at every corner and ramp rate (start-up device, op-amp input CM range covers VBE from cold ≈ 0.8 V to hot ≈ 0.5 V).
2. Slope: adjust R2/R1 at TT until the apex is at mid-temperature.
3. Corners: resistor and BJT corners shift the apex → decide trim range (R2 taps).
4. Mismatch: `dcmatch` → enlarge the top contributors (usually op-amp pair, then mirrors, then resistors).
5. PSRR / line regulation: op-amp gain, cascodes.
6. Noise: branch current, resistor values, output RC filter.
7. Minimum VDD check at slow/cold (largest VBE and VGS).

**Recipes**
- VREF spread too large and the op-amp pair is already big: raise N (larger ΔVBE) or chop the op-amp; trimming removes offset only at one temperature.
- TC good at TT but poor at corners: the apex moved → add 2–3 trim bits on R2 and trim at one temperature.
- Fails at low VDD only at cold: VBE + Vdsat of the mirror + op-amp headroom exceeds VDD → lower Vdsat (wider mirrors) or use the current-mode topology.
- Good DC PSRR but poor PSRR at 1–10 MHz: op-amp bandwidth; add an RC filter at the output and supply-side cascodes.

## Testbench and measurements

1. DC temperature sweep (−40 → 125 °C, or the spec range), at each process corner and supply → `analog_calc.py tc --csv vref_vs_temp.csv` (box TC), plus VREF at 27 °C.
2. DC supply sweep → line regulation; minimum operating VDD.
3. Transient startup: VDD ramp 0 → VDD in 1 µs and 1 ms (and 10 µs), at hot and cold corners, with all node initial conditions at 0. Measure startup time to within 1 % and confirm the startup circuit current goes to ~0 afterwards.
4. Mismatch: first Spectre `dcmatch` on VREF (classic `spectre` only, never Spectre X) → ranked contributors (usually op-amp input pair, then mirrors, then resistors/BJTs); resize the top ones; then Monte Carlo (classic spectre, ≥ 200 samples) → VREF mean and σ (pre-trim), and with trim applied if a trim exists.
5. AC on VDD → PSRR; noise analysis → output noise (op-amp and resistor noise dominate).

## Sanity ranges (bench bug if outside)

- VREF ≈ 0 V or ≈ VDD → zero-current state or op-amp stuck: startup failed or op-amp feedback polarity wrong (the loop through the R2 branches has one positive and one negative path; the net must be negative).
- VREF ≈ 0.6–0.7 V (≈ VBE) → PTAT term missing (R1 shorted, wrong N, branch currents unequal).
- TC > 200 ppm/°C → R2/R1 badly off or a device leaves saturation at a temperature extreme.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| VREF rises with temperature (positive slope) | too much PTAT | R2/R1 ↓ | — |
| VREF falls with temperature | too little PTAT | R2/R1 ↑ | — |
| Parabola apex far from mid-range | same as slope | R2/R1 small adjustment | — |
| Large MC spread | op-amp offset × (1+R2/R1); current-mirror mismatch | op-amp input area ↑; mirror area ↑; chopping; trim | area, complexity |
| Fails at low VDD | headroom of current sources and op-amp | lower Vdsat (gm/ID ↑) or current-mode topology | matching |
| Does not start at one corner/ramp | startup device size and threshold at that corner | stronger startup injection; check disable condition | power if it stays on |
| Poor PSRR | op-amp gain, current-source rout | cascode current sources; op-amp gain ↑ | headroom |

## Trade-offs

In a SerDes the bandgap also feeds every V_bg/R current reference ([references/blocks/bias_current_reference.md](bias_current_reference.md)): its noise and supply ripple reach all swings, the VCO and Vref DACs → filter the output (RC) and check PSRR up to the PLL loop bandwidth. TC vs area (resistors, BJT array, trimming); accuracy vs op-amp area/chopping; low-voltage operation vs accuracy (current-mode is more sensitive to resistor matching); startup robustness vs leakage/power of the startup branch.

## Worked example (procedure only)

I = 10 µA, N = 8 → R1 = 25.9 mV × 2.079 / 10 µA = 5.39 kΩ. Zero-TC target (R2/R1)·ln N ≈ 20 → R2/R1 ≈ 9.6 → R2 ≈ 51.8 kΩ → VREF ≈ 0.65 V + 9.6 × 53.8 mV ≈ 1.17 V. Op-amp offset 1 mV (1σ) → VREF σ ≈ 10.6 mV ≈ 0.9 % → 3σ ≈ 2.7 %: too large for a 1 % spec → enlarge op-amp input pair (σVos 0.3 mV → 3σ ≈ 0.8 %) or add trim.
