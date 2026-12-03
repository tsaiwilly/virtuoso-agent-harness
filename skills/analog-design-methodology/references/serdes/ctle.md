# Block card: CTLE (continuous-time linear equalizer)

Devices: M1/M2 NMOS input pair, each with its own tail source I1/I2 (split tail); degeneration RS and CS connected between the two sources (tunable Rs and Cs: switched banks, triode MOS or varactor); loads RD to VDD; load capacitance CL = next-stage input + wiring + own drain. Common options (any mix, none required): inductive (shunt or series) or T-coil peaking; an active-inductor load; a negative-capacitance cell (cross-coupled pair M3/M4 on the outputs with Cn between their sources); active feedback or a Cherry-Hooper stage; a second stage or an AC-coupled two-stage; a VGA ahead of or behind the CTLE; a mid-band (low-frequency) zero-pole stage; a CTLE merged into the first DFE summer.

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Channel loss 6–15 dB at Nyquist; need pre- and post-cursor ISI reduction before the DFE | Loss < 6 dB and big input swing → passive EQ or no CTLE |
| Linear front end for PAM4 or before a DFE | Boost > 12–15 dB needed → two cascaded stages (each ≤ ~8–10 dB) rather than one |
| Tunable boost per channel (adaptation by code) | Rail-referenced single-ended input → first do S2D ([references/serdes/single_ended_rx.md](single_ended_rx.md)) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Peaking at Nyquist (boost vs DC) | 0–12 dB per stage, step 0.5–1 dB, monotonic |
| DC gain | −10 to 0 dB (boost is created by lowering DC gain) |
| Peak gain | 0–6 dB; limited by `gm/(2π·f·CL)` |
| Load pole fp2 | ≥ 1.5 × Nyquist |
| Input 1 dB compression | ≥ 1.5 × max input peak (NRZ); PAM4: THD ≤ −30…−35 dB |
| Integrated output noise | 0.5–2 mV rms (budget from the BER calculation) |
| Output CM variation over codes | ≤ 20–30 mV |

## Key equations

- `H(s) = gm·RD·(1+s·RS·CS) / [(1+s·RS·CS+gm·RS/2)·(1+s·RD·CL)]` (RS, CS = total between the sources)
- DC gain `gm·RD/(1+gm·RS/2)`; peak (ideal) `gm·RD`; ideal peaking `1+gm·RS/2`
- Zero `fz = 1/(2π·RS·CS)`; poles `fp1 = fz·(1+gm·RS/2)`, `fp2 = 1/(2π·RD·CL)`
- Real boost at Nyquist is 3–5 dB below the ideal peaking when fp2 ≈ 1.5 × Nyquist. Peak-gain limit: `gm·RD·fp2 = gm/(2π·CL)` → more boost at a given CL needs more gm (power) or less CL.
- RS code changes DC gain (amount of boost); CS code moves the zero (frequency where boost starts). With split tails, RS carries no DC current → output CM does not move with the RS code.
- Linearity: input fully steers the pair at `ΔVin,max ≈ √2·Vov + I_side·RS`. At high frequency CS shorts RS → range shrinks to `√2·Vov`. Keep the input peak ≤ 0.4 × ΔVin,max and verify by simulation.
- Output swing limit: differential peak ≤ `2·I_side·RD`; keep the signal peak below 50 % of it.
- Shunt inductive peaking: `L = m·RD²·CL`, m ≈ 0.4 → bandwidth × ~1.7 with flat response.
- Negative-capacitance cell: presents `−Cn` (differential) in series with `−2/gm3` → cancels up to `2·Cn` of each side's CL for `f ≪ gm3/(4π·Cn)`. Keep `2·Cn ≤ 0.5–0.7·CL`: over-cancellation makes the stage peak, ring, or latch.
- Noise: degeneration raises low-frequency input-referred noise (RS thermal noise and tail-source noise appear differentially). What matters is integrated **output** noise up to ~baud, referred to the slicer through the following gain.

## Sizing procedure

1. From the link budget: boost at Nyquist, DC gain, CL (measure the next stage's input C), max input amplitude.
2. `python <skill>/scripts/serdes_calc.py ctle --design --fnyq <f_N> --peaking-db <P> --dc-gain-db <A0> --cl <CL> --vdd <VDD>` → gm, RS, CS, RD, ID, output CM, and the **actual** boost at Nyquist.
3. Actual boost short of target: raise `--peaking-db` by the shortfall, or raise `--fp2-ratio` to 2 (costs gm/current), or reduce CL (smaller next stage, negative-C, inductor). Re-run until the actual boost matches.
4. Devices: M1/M2 at L = Lmin, gm/ID 8–12 (use 6–8 if linearity is short); tail sources gm/ID 6–8, L 2–3 × Lmin, with `VDS ≥ Vdsat + 100 mV` at the lowest input CM.
5. Input CM: `VCM,in ≥ VGS1 + Vdsat,tail + margin`; output CM `VDD − ID·RD` must suit the next stage's input range. Bias ID ∝ V_bg/R (same R type as RD) so the drop is constant over PVT.
6. Tuning banks: RS bank from open (max boost) to ~0 Ω (flat, max DC gain) in equal-dB steps of DC gain; CS bank ±50 % around nominal to cover RC process spread (±20–30 %). Switch Ron of the CS bank adds a parasitic pole: `Ron ≤ 1/(2π·5·f_N·C_unit)`.
7. Second stage or mid-band stage if required: mid-band zero at ~baud/40–baud/100 with 1–3 dB for long-tail ISI.
8. Predict noise (`4kT·γ` terms) and linearity; record predictions in design_state.md.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Other move | Stop when |
|---|---|---|---|---|
| M1/M2 input pair (current-defined by the tails) | gm → peak gain and noise; Vov → high-frequency linear range; Cgs/Cgd → load on the pad or previous stage | gm ↑ (peak gain ↑, noise ↓); Vov ↓ → HF linear range ↓; input C ↑ (pad pole, T-coil retune); Cgd Miller ↑ | **current ↑ at fixed W**: gm ↑ ∝ √I, Vov ↑ → linearity ↑; output CM ↓ by ΔI·RD → reduce RD to hold CM (gain drops, bandwidth rises) | gm/ID 8–12 (6–8 for PAM4); input C fits the front-end budget |
| Tail sources I1/I2 | bias current; their noise appears differentially through RS at low frequency; drain C adds to the source nodes | lower Vdsat (input CM can be lower); gm_tail ↑ → noise ↑; source-node C ↑ → adds a parasitic pole/zero and limits the highest zero frequency | L ↑ with W: noise ↓ per mA (lower gm/ID), rout ↑ (CMRR) | gm/ID 6–8; `VDS ≥ Vdsat + 100 mV` at the lowest input CM, slow corner |
| RS (poly R bank; switches at the mid-point) | DC gain = amount of boost | RS ↑: DC gain ↓, boost ↑, LF linear range ↑, LF noise ↑ | switch Ron must be ≪ RS step; a triode-MOS RS is nonlinear with swing → avoid for PAM4 | boost range and step met at R-min and R-max corners |
| CS (MOM/MOS bank) | zero frequency fz = 1/(2π·RS·CS) | CS ↑: zero and fp1 move down → boost starts earlier, peak moves lower | parasitic C from each source node to ground acts like extra CS (C_p/2 differential): sets the minimum CS code | zero range covers ±30 % RC spread |
| CS bank switches | Ron in series with each unit C → kills that unit above 1/(2π·Ron·C_unit) | Ron ↓ but off-C ↑ (minimum CS ↑) | NMOS at the virtual-ground side, sized for `Ron ≤ 1/(2π·5·f_N·C_unit)` | — |
| RD loads | fp2 = 1/(2π·RD·CL), gain, output CM | (resistor width) parasitic C ↑, matching ↑ | RD ↓: fp2 ↑, gain ↓, CM ↑; needs more gm (current) for the same peak gain | fp2 ≥ 1.5–2 × Nyquist with extracted CL |
| Shunt-peaking inductor | bandwidth of the load | L ↑: more peaking; beyond m ≈ 0.5 group-delay ripple | — | m = L/(RD²·CL) ≈ 0.3–0.4 |
| Negative-C cross pair M3/M4 + Cn | cancels load C | gm3 ↑: cancellation holds to higher frequency, noise ↑, risk of latch ↑ | Cn ↑: more cancellation; over-cancelling → peaking, instability | `2·Cn ≤ 0.5–0.7·CL` at the fast corner; no ringing in a step test |

**Tuning order**
1. CL from the real next stage → RD for fp2.
2. gm (current, then W) for the peak gain.
3. RS, CS for boost and zero; then the banks.
4. Linearity: Vov via current (not W), output swing use ≤ 50 % of `2·I·RD`.
5. Noise summary: which of M1, tails, RS, RD dominates.
6. Corners: R ±15–20 %, C ±10–15 %, gm ±20 % → check that codes can restore boost and zero.

**Recipes**
- More boost at the same power: raise RS (lower DC gain) and recover amplitude in the VGA; do not chase peak gain.
- More peak gain: reduce CL (smaller next stage, per-phase summers, negative-C) before raising gm.
- HF compression but LF fine: Vov too small → narrow M1/M2 at the same current (gm ↓ slightly) or raise current; LF compression: raise `I·RS` (current) or attenuate first.
- Peak frequency drifts low at the slow corner: fp2 limited → RD has too much parasitic C or CL grew in layout.
- Boost changes with temperature: gm·RS term → bias with a constant-gm or V/R current so `gm·RS` is stable.

## Testbench and measurements

Bench: differential source with the real source impedance (or the pad front end), input CM as in the link, load = real next stage (or its input-capacitance model).

| Metric | How |
|---|---|
| DC gain, boost at Nyquist, peak frequency | differential AC; `value(dB20(VF("/outp")-VF("/outn")) <f>)` at 100 MHz (or lower) and at f_N; sweep all RS/CS codes → family of curves, check monotonic steps |
| Static linearity | differential DC sweep ±max input → CSV → `serdes_calc.py lin sweep.csv --amp <max input pk>` at min-boost and max-boost codes |
| HF linearity | transient or PSS with a sine at ~f_N/3 and at max amplitude → THD from FFT; PAM4: 4-level pattern → `serdes_calc.py rlm` |
| Noise | `noise` analysis, integrate output 1 MHz → baud: `analog_calc.py noise` |
| Output CM vs code | `(VDC("/outp")+VDC("/outn"))/2` across codes and corners |
| Eye | transient with channel S-parameters (`nport`) + PRBS (≥ PRBS7, discard start-up) → eye height/width at the CTLE output for each code |
| Offset | MC (classic spectre) → input-referred offset; must be within the offset-cancellation range downstream |
| Stability (if negative-C or inductors) | transient step at all corners (no ringing/latching); `pz` or `stb` on the cross-coupled loop |

## Sanity ranges (bench bug if outside)

- Measured boost > ideal `1+gm·RS/2` → inductive peaking or negative-C over-cancellation (intended?) or the AC source is not differential.
- DC gain > `gm·RD` → wrong node or wrong source amplitude (differential drive must be ±0.5).
- No boost at all → CS not connected between the sources, or RS switches all on.
- Output CM changes with RS code by > 50 mV → single tail with split RS (DC current flows in RS): use split tails.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Boost too small at Nyquist | fp2 vs f_N; real CL (extracted) | RD ↓ with gm ↑; CL ↓; negative-C; inductor | power / area / stability |
| Peak frequency too low | fp1, fp2 | CS ↓ (moves zero and fp1 up) | less mid-band boost |
| Eye still closed after max boost | pre-cursor vs post-cursor ISI (pulse response) | add TX FFE pre-tap, second stage, mid-band zero | noise ↑ |
| Compression / PAM4 RLM low | which stage and which frequency compresses | Vov ↑ (gm/ID ↓), I·RD ↑, attenuate before CTLE | power, noise |
| Noise too high | noise summary: RS, tails, RD, M1 | gm ↑ (current ↑), tail gm/ID ↓, less boost + more DFE | power |
| Ringing with negative-C | 2·Cn vs CL at fast corner | Cn ↓, gm3 ↓ | bandwidth |
| Codes non-monotonic | switch Ron vs bank resistance; parasitic C of off switches | resize switches; thermometer coding | area |

## Trade-offs

Boost vs noise (CTLE amplifies HF noise and crosstalk; DFE does not); boost vs linearity (lower DC gain helps linearity, peak gain is what compresses); bandwidth vs power (gm/CL); tuning range vs parasitics of the banks.

## Worked example (20 Gb/s NRZ, f_N = 10 GHz, CL = 50 fF, target boost 9–10 dB)

1. `ctle --design --fnyq 10G --peaking-db 10 --dc-gain-db -6 --cl 50f --vdd 1.0` → gm 7.5 mS, RS 579 Ω, CS 87 fF, RD 212 Ω, ID 0.75 mA/side; **actual boost only 5.8 dB** (fp2 = 15 GHz eats it).
2. `--peaking-db 13 --dc-gain-db -8 --fp2-ratio 2` → gm 11.2 mS, RS 621 Ω, CS 115 fF, RD 159 Ω, ID 1.12 mA/side, output CM 0.82 V, **actual boost 9.2 dB**, peak gain +1.6 dB at 13.8 GHz. Cost: 1.5 × current.
3. Linearity: output limit 2·ID·RD = 356 mV pk → keep the output signal ≤ 180 mV pk; input max = 180 mV / 1.2 (peak gain +1.6 dB) ≈ 150 mV pk at HF. If the channel delivers more, attenuate first or raise ID·RD.
