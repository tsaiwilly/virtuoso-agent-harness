# Block card: VGA (variable-gain amplifier between CTLE and DFE summer)

Purpose: bring the signal at the summer/slicer to a fixed target amplitude (the adaptation target `dLev`), independent of channel loss and TX swing, while staying linear. Devices (default, degenerated pair): M1/M2 input pair with split tails, switched degeneration resistor bank RS between the sources (gain control), loads RD, load CL; offset-cancellation current DAC on the outputs. Alternatives listed below.

## When to use this topology

| Topology | Use it when | Weakness |
|---|---|---|
| Switched-RS degenerated pair (default) | gain range ≤ 12 dB, good linearity at low gain, constant bandwidth | gain step depends on gm·RS; noise at low gain |
| Current-steering (Gilbert) cell: signal current steered between load and dump by a control voltage/DAC | fine, continuous gain control with constant output CM and bandwidth | linearity of the bottom pair is fixed (no benefit at low gain); extra headroom (stacked) |
| Switched parallel gm slices (binary/thermometer) | digital gain, constant load | input capacitance and output CM change with code unless dummy slices keep the current constant |
| Passive attenuator (R or C divider, switched) + fixed-gain stage | large input swing, PAM4 (best linearity) | attenuator parasitics limit bandwidth; fixed amp noise at high attenuation |
| No VGA: gain control inside CTLE (RS) or summer (RD/bias) | loss range small; saves power and a pole | couples gain with boost |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Gain range | −6 … +6 dB (up to 12–18 dB range for long-reach) |
| Gain step | 0.5–1 dB, monotonic, dB-linear |
| Bandwidth | ≥ 1.5 × Nyquist per stage at every code; CTLE+VGA+summer cascade ≥ 0.7 × Nyquist |
| Output amplitude target | 200–500 mVppd at the summer, set by slicer needs |
| Linearity | 1 dB compression ≥ 1.5 × signal peak; PAM4 THD ≤ −35 dB |
| Input-referred offset (3σ) | within the offset DAC range (typ. ±20–50 mV input-referred) |

## Key equations

- Gain `A = gm·RD/(1+gm·RS/2)`; with large RS: `A ≈ 2·RD/RS` (ratio of resistors → PVT-stable, linear).
- Bandwidth `1/(2π·RD·CL)` — independent of the RS code (constant-bandwidth gain control).
- Output swing limit: differential peak ≤ `2·I_side·RD`; design `I_side·RD ≥ target peak output` (so the signal uses ≤ 50 %).
- Input range: `ΔVin,max ≈ √2·Vov + I_side·RS` → largest at low gain (large RS), where the input signal is largest: this is why degeneration control suits a VGA.
- Noise sources: input pair (`4kTγ/gm` each), RS (`4kT·RS`), tail sources, loads (`4kT·RD` each, divided by A² when input-referred). Input-referred noise is worst at the lowest gain, where the signal is largest: judge by SNR at the output per code.
- Offset: output offset = A × (own input offset + previous-stage output offset). Cancel with a current DAC into the loads: range `I_dac·RD ≥ 3σ` of the output offset, LSB ≤ 1/4 of the slicer noise σ.
- Cascade bandwidth of n equal single-pole stages: `f_total = f_stage·√(2^(1/n) − 1)` (2 stages: 0.64, 3 stages: 0.51).

## Sizing procedure

1. From the link budget: input amplitude range (min after max loss … max after min loss) and output target → gain range and step.
2. CL = summer input C + wiring. `RD = 1/(2π·f_bw·CL)`, `f_bw ≥ 1.5 × Nyquist` (check the 3-stage cascade with the formula above).
3. `I_side = V_out,peak,target / RD` × 1 (gives 50 % swing use) → check DC drop `I_side·RD` and output CM against the summer's input range.
4. M1/M2: L = Lmin, gm/ID 8–12 → gm. Max gain = `gm·RD` (RS shorted). If short of the required max gain → more current or a second stage.
5. RS bank: for each gain step compute `RS = 2·(gm·RD/A − 1)/gm`; implement as thermometer-switched parallel resistors or series segments with switches at the virtual-ground midpoint (smallest switch parasitics).
6. Offset DAC: size from MC offset of CTLE+VGA referred to the VGA output; steered bipolar style with constant common mode ([references/blocks/current_dac.md](../blocks/current_dac.md)).
7. Bias from V_bg/R of the same resistor type as RD (constant swing and CM over PVT).

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Other move | Stop when |
|---|---|---|---|---|
| M1/M2 input pair | gm → maximum gain; Vov → linear range at high gain codes; input C → load on the CTLE (its fp2) | max gain ↑, Vov ↓ (linearity at max gain ↓), CTLE load ↑ | current ↑: gm ↑ and Vov ↑; output CM ↓ → lower RD | max gain met with RS shorted; CTLE fp2 still ≥ 1.5 × Nyquist |
| Tail sources | bias; noise through RS; headroom | Vdsat ↓; noise ↑; source-node C ↑ (creates unintended peaking with RS: zero at 1/(2π·RS·C_p/2)) | long L, low gm/ID | parasitic peaking < 0.5 dB at the largest RS |
| RS bank | gain code | RS ↑: gain ↓, linear range ↑ | resistor segments in series with switches at the centre (virtual ground) → switch Ron and C least harmful | dB-linear steps within ±0.2 dB |
| RS bank switches | Ron adds to the minimum RS (limits max gain); off-C creates peaking | Ron ↓, off-C ↑ | — | max gain ≥ 0.9·gm·RD |
| RD loads | bandwidth, gain, output CM, output swing limit 2·I·RD | — | RD ↓: bandwidth ↑, gain ↓, swing limit ↓ | bandwidth ≥ 1.5 × Nyquist at every code |
| Offset DAC unit sources (into the loads) | offset range and LSB; add C and noise on the outputs | range ↑, output C ↑ | long L, low gm/ID; cascode to hide C | range ≥ 3σ of output offset; LSB ≤ σ_noise/2 at the slicer |

**Tuning order**
1. RD from CL and bandwidth; current from the output swing target.
2. gm for the maximum gain (RS shorted).
3. RS values for each code; switch sizes.
4. Linearity at (max input, min gain) and (min input, max gain).
5. Bandwidth and peaking across codes; offset DAC; noise.

**Recipes**
- Peaking appears at low-gain codes: source-node parasitic C with large RS → smaller tail devices, or add a small explicit C across RS to control it deliberately, or split RS around the centre.
- Max gain short by a few dB: widen M1/M2 if linearity at max gain allows; otherwise a second stage.
- Gain steps compress at the fast corner: gm·RS/2 no longer ≫ 1 → design steps with the full formula, not `2·RD/RS`.
- CTLE bandwidth dropped after adding the VGA: VGA input pair too wide → narrower pair with more current.

## Testbench and measurements

| Metric | How |
|---|---|
| Gain vs code, step size, monotonicity | differential AC at ~100 MHz for every code and corner |
| Bandwidth vs code | −3 dB frequency per code (should stay within ±10 %) |
| Linearity vs code | DC sweep → `serdes_calc.py lin` at (max input, min gain) and (min input, max gain); PAM4: `rlm` |
| Output CM vs code | must stay within ±20 mV |
| Noise | integrated output noise per code |
| Offset and DAC range | MC (classic spectre) of output offset; DAC code sweep (range, LSB, monotonic) |
| Settling after a code change | transient: gain step → output settles without CM glitch (matters during adaptation) |

## Sanity ranges (bench bug if outside)

- Gain does not change with code → switches not driven (check the code bus mapping/polarity).
- Bandwidth changes > 30 % with code → gain is being changed through RD or gm slices, not RS (expected only for those topologies).
- Max gain < `0.7·gm·RD` → switch Ron in series with the shorted RS is large: widen the switches.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Compression at max input | input range at min-gain code; output swing use | RS,max ↑ or attenuator; I_side·RD ↑ | noise / power |
| Not enough max gain | gm·RD, switch Ron | current ↑, second stage | power, bandwidth |
| Bandwidth short | RD·CL, extracted CL | RD ↓ and I ↑ (same swing), inductive peaking | power / area |
| Gain steps uneven | RS values vs formula, switch Ron vs temperature | re-compute bank; larger switches | parasitic C |
| Output CM shifts with code | DC current through RS (single tail?) | split tails; constant-current slices | area |
| Offset DAC saturates | MC offset vs DAC range | larger input devices; DAC range ↑ | input C / noise of DAC |

## Trade-offs

Gain range vs bandwidth (each added stage costs a pole); linearity vs noise (degeneration); number of stages vs power; where to place gain: gain early (CTLE/VGA) relaxes slicer noise/offset but demands linearity; gain late demands low-noise slicers.

## Worked example

Summer needs 300 mVppd (150 mV pk); input ranges 80–400 mVppd → gain −2.5 … +11.5 dB → use −3 … +12 dB in 1 dB steps. CL = 60 fF, f_bw = 1.5 × 10 GHz = 15 GHz → RD = 177 Ω; I_side = 150 mV/177 Ω = 0.85 mA (DC drop 150 mV); max gain 12 dB = 3.98 → gm = 22.5 mS → at gm/ID 10 needs 2.25 mA/side: more than the swing needs → either accept 2.25 mA/side, or split into two stages of 6 dB each (gm = 11.3 mS, 1.1 mA/side each; cascade bandwidth 0.64 × 15 = 9.6 GHz → raise each stage to about 19 GHz).
