# Block card: high-speed track-and-hold with a bootstrapped switch (ADC front end)

Devices (per side; use two for a differential T/H): sampling switch **MS** (NMOS, input → top plate of CS); sampling capacitor **CS** (often the SAR DAC array itself); bottom-plate switch **MB** (NMOS from the bottom plate to the common-mode/ground rail); bootstrap circuit: capacitor **CB**, **M1** (CB bottom → GND while holding), **M2** (CB top → VDD while holding), **M3** (PMOS, CB top → gate node G while tracking), **M4** (NMOS, CB bottom → input while tracking, gate = G), **M5 + M5c** (pull G to ground to end tracking; M5c is a cascode with its gate at VDD for reliability), small logic devices that drive M3's gate; optional dummy / neutralization devices; input buffer (source follower or the previous amplifier). Clocks: φ (track), φe (early version for MB).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| Input frequency or resolution makes a plain CMOS switch too nonlinear (R_on varies with V_in): ≥ 8 bit above ~100 MHz, or low VDD where a transmission gate has a conduction gap | ≤ 6–7 bit at very high speed (flash/TI front ends ≥ 20 GS/s) → plain NMOS switch with a boosted fixed gate, or a source-follower-based sampler; simpler and lower clock load |
| Rail-to-rail or mid-rail input with VDD ≤ 1.2 V | input always near ground → plain NMOS with VDD gate drive is already constant-V_GS enough |
| SAR, pipeline, time-interleaved ADC front end | continuous-time path (no sampling) |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Tracking bandwidth | ≥ 3–5 × f_in,max for linearity (and ≥ the settling requirement) |
| Settling in the track phase | to ½ LSB: (N+1)·ln2 time constants (8 bit: 6.2 τ; 10 bit: 7.6 τ; 12 bit: 9 τ) |
| SFDR / THD of the T/H alone | 10–15 dB better than the ADC target |
| Bootstrap efficiency V_GS/VDD | 0.85–0.95 |
| Aperture jitter | from `-20·log(2π·f_in·σ_t)`; e.g. 10 bit at 250 MHz needs < 400 fs rms, at 5 GHz < 20 fs |
| Hold-mode feedthrough | < −60 to −80 dB |
| Droop in hold | < ¼ LSB over the conversion time at fast/hot |
| Device stress | every |V_GS|, |V_GD|, |V_DS| ≤ VDD (+10 %) at all times |

## Key equations

- Budget: `python <skill>/scripts/analog_calc.py sh --bits <N> --fs <fs> --cs <CS> --vfs <Vpp> --fin <f> --jitter <σ> --differential` → τ, total R allowed, kT/C, jitter SNR, ENOB.
- `τ = (R_on,MS + R_on,MB + R_source)·CS`; `R_on = 1/(µC_ox·(W/L)·(V_GS − V_T))`.
- Bootstrapped gate: `V_G = V_in + VDD·CB/(CB + C_G)`, `C_G` = everything on node G and on CB's top plate (MS gate, M4 gate, M3/M5c junctions, wiring). CB ≥ 6–10 × C_G.
- Residual R_on variation: body effect (V_T rises with V_in) and V_in-dependent junction capacitance. Remove the body effect by tying the bulk of MS to its source during tracking (deep-N-well device) when the process allows.
- Charge injection at turn-off: `ΔV ≈ ½·W·L·C_ox·(V_GS − V_T)/CS` plus clock feedthrough `C_gd/(C_gd + CS)·ΔV_G`. With bootstrapping V_GS is constant → the pedestal is nearly signal-independent; **bottom-plate sampling** (MB opens first) makes it independent of V_in to first order, and the remaining constant pedestal cancels differentially.
- Sampling instant = the falling edge of **φe at MB**. Jitter and skew budgets apply to that edge.
- Hold-mode feedthrough ≈ `C_ds,off/CS` (plus G-node coupling) × input amplitude.
- Kick-back at the start of tracking: charge `CS·(V_in − V_previous)` plus `C_bottom-parasitic(CB)·V_in` is drawn from the driver → must settle inside the track time.
- Time-interleaving: timing skew σ_skew between channels limits SNR like jitter (`-20·log(2π·f_in·σ_skew)`), with spurs at `k·fs/M ± f_in`.

## Sizing procedure

1. Run the `sh` budget → CS from kT/C (and from DAC matching for SAR), τ and total R.
2. Split R: MS ≤ 50–60 %, MB ≤ 15–20 %, driver/source the rest.
3. MS: L = Lmin; W from R_on at **slow corner, low VDD, cold**, with V_GS = 0.85·VDD. Simulate R_on vs V_in over the input range: flat within ±5 %.
4. C_G estimate (MS gate ≈ W·L·C_ox + overlaps, plus M4 gate ≈ ¼–½ of MS) → CB = 6–10 × C_G. Put CB's low-parasitic plate on the G side (top), the high-parasitic plate on the input side.
5. M4 (CB bottom → input): W ≈ ¼–½ W_MS (it carries only the gate charge). M3: sized so node G rises in ≤ 5–10 % of the track time. M1, M2: small (they only replace the lost charge each cycle) but must fully recharge CB in the hold time at the slow corner.
6. M5/M5c: sized for a gate fall time of 10–20 ps (or ≤ 5 % of the track time); their junction capacitance is part of C_G.
7. MB: NMOS with full VDD gate drive at a fixed low voltage — cheap R_on; size for its R share. Generate φe so MB opens **before** MS at every corner (lead = 2–4 gate delays, 20–50 ps).
8. Input driver: `1/gm` or output resistance inside the R budget; enough current to absorb the kick-back.
9. Neutralization: cross-coupled off-devices (half-size dummies from the opposite input) for hold-mode feedthrough if the spec needs it.

## Device-by-device tuning

| Device | Mainly sets | W ↑ (or value ↑) | Side effect | Stop when |
|---|---|---|---|---|
| MS sampling switch | R_on → tracking τ and linearity | τ ↓, R_on variation matters less | C_G ↑ → bootstrap efficiency ↓ unless CB grows; charge injection and feedthrough ↑; junction C on the input and on CS ↑ (nonlinear, loads the driver); kick-back ↑ | τ budget met with 20 % margin; beyond `C_junction ≈ 5 % of CS` linearity stops improving |
| CB bootstrap capacitor | V_GS = VDD·CB/(CB+C_G) | V_GS ↑ (R_on ↓, more constant) | area; bottom-plate parasitic ↑ → larger input kick; M1/M2/M3/M4 must grow to move its charge | efficiency ≥ 0.85–0.9 at slow corner |
| M3 (PMOS, CB → G) | turn-on speed of MS | G rises faster → more usable track time | its junction and gate C add to C_G; too strong with slow logic → shoot-through from CB to ground while M5 is still on | G reaches 90 % within 5–10 % of the track time |
| M4 (CB bottom → input) | series R while charging the gate; C on the input | faster gate charging | input C ↑ (driver load, kick) | not the limit for G rise time |
| M5 / M5c (G pull-down) | gate fall time → aperture (how signal-dependent the turn-off instant is) | faster, sharper sampling edge | C_G ↑; larger clock-feedthrough step; ground-bounce spike | fall time 10–20 ps; with bottom-plate sampling this edge is no longer the sampling instant, so it only needs to be reliably later than φe |
| M1, M2 (recharge CB) | CB refresh in hold | refresh faster | their off-leakage discharges nodes in track; junction C | CB within 1 % of VDD at the end of hold, slow corner |
| MB bottom-plate switch | defines the sampling instant; part of τ; constant pedestal | R_on ↓ | constant charge injection ↑ (differential cancels it; mismatch leaves an offset) | R share met; φe edge fast (its slope × noise = jitter) |
| CS | kT/C noise, DAC matching; load for the driver | noise ↓ | τ ↑ ∝ CS → MS, MB, driver all scale; power ↑ ∝ CS | thermal SNR ≈ 3–6 dB above quantization SNR — more is wasted |
| Dummy / neutralization devices | cancel feedthrough or part of the injection | cancellation ↑ if matched | adds C; relies on clock-edge matching | only if the feedthrough spec fails without them |
| Input buffer (source follower) | drives CS, isolates kick-back | gm ↑ → output R ↓, settles the kick faster | its own nonlinearity (gm vs signal, body effect) limits SFDR; power | buffer HD3 better than the T/H target at f_in,max |

**Tuning order (fast and glitch-free)**
1. CS and τ budget (`sh`).
2. MS width at the slow corner; then CB for efficiency; iterate (MS ↑ needs CB ↑).
3. G-node timing: rise (M3) and fall (M5) vs the track window; no overlap between M3 on and M5 on (check supply/CB shoot-through current).
4. Bottom-plate sampling order: φe before φ at every corner; pedestal vs V_in flat.
5. Kick-back: input node and driver settle within the track time; add a CS reset phase if the kick is signal-dependent (memory of the previous sample).
6. Linearity (coherent sine near f_in,max) at corners; then feedthrough and droop; then reliability (device voltages).

**Recipes: glitch sources and their fixes**

| Glitch seen | Cause | Fix |
|---|---|---|
| Spike on the input at the start of tracking | CS still holds the previous sample; CB bottom parasitic is recharged from the input | reset CS to CM before tracking; stronger driver; smaller parasitic plate on the input side; longer track time |
| Step on the held voltage at the sampling instant that changes with V_in | channel charge of MS dumped signal-dependently (top-plate sampling) or φe not early enough | bottom-plate sampling; widen the φe lead; equalize source/drain impedances |
| Constant step (pedestal) | MB charge injection and clock feedthrough | acceptable (differential cancels); half-size dummy next to MB if single-ended |
| Held node follows the input during hold | C_ds / G-node coupling feedthrough | make sure G is pulled hard to ground (M5 strong enough **in hold**); cross-coupled neutralization |
| Spike on VDD/GND and on G at switching | M3 and M5 both on briefly; CB charge dumped | non-overlap in the bootstrap logic; local decap |
| Slow tail after the initial fast settling | G node not fully boosted (C_G too large, M3 weak) or driver slewing | CB ↑, M3 ↑, driver current ↑ |
| Droop in hold at hot | junction and sub-threshold leakage of MS/MB, gate leakage | longer L for the leaky device, lower hold time, keep G solidly at ground |

## Testbench and measurements

| Metric | How |
|---|---|
| R_on and τ vs V_in | track mode held on (DC): small-signal AC from input to CS at several V_in → −3 dB frequency vs V_in (flatness = linearity indicator) |
| Bootstrap waveform | transient: `VT("/G") - VT("/in")` during tracking ≈ constant 0.85–0.95·VDD; rise and fall times of G |
| Settling | step at the input during track, or full-scale alternating samples → error at the sampling instant: `analog_calc.py step` |
| Linearity | coherent sine near f_in,max, ≥ 64 samples, read the held value late in each hold phase → FFT (see `references/verification/sampled_measurements.md`) → SFDR, THD |
| Pedestal vs V_in | DC inputs across the range: held value − input → offset, gain error, curvature |
| Hold-mode feedthrough | large sine at f_in,max during an extended hold → ripple on the held node |
| Droop | long hold at fast/hot → slope |
| Noise | `pss` + `pnoise` sampled at the hold instant, or transient noise over many samples → compare with kT/C |
| Aperture jitter | `pnoise` jitter of the φe edge at MB's gate through the real clock buffers |
| Kick-back | input node with the real driver/source impedance |
| Reliability | maximum of each device's V_GS, V_GD, V_DS over the transient at high VDD, fast corner |
| Mismatch (TI-ADC) | MC (classic spectre): channel offset, bandwidth (τ) and sampling-instant skew |

Corners: slow/low-VDD/cold for R_on and G rise; fast/hot for leakage, injection and reliability; skewed corners for the φe/φ order.

## Sanity ranges (bench bug if outside)

- `V_G − V_in` far below 0.8·VDD → CB not recharged (M1/M2 phase wrong) or C_G far larger than assumed.
- Simulated noise well below kT/C → noise not sampled (wrong pnoise time point) or noise disabled.
- SFDR independent of input frequency and poor → static nonlinearity (buffer, pedestal curvature), not the switch R_on.
- Held value equals the input exactly (zero pedestal) with real transistors → reading the value during track, not hold.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Not settling in the track time | τ split: MS, MB, driver; G rise time eating the track window | the largest R contributor ↑; M3 ↑ | C, kick-back |
| HD3 rises with f_in | R_on variation (body effect, efficiency), junction C/CS ratio | CB ↑, bulk-to-source connection, MS W ↑ moderately | area, C_G |
| HD2 in a differential T/H | P/N side mismatch, clock skew between sides, single-ended driver imbalance | layout symmetry, shared φe edge for both sides | — |
| Signal-dependent pedestal | φe lead, top-plate injection | widen lead, bottom-plate sampling | track time |
| Input glitch too large for the driver | CS reset missing, CB parasitic | reset phase, driver gm ↑ | timing, power |
| Spurs at fs/M ± f_in (interleaved) | channel skew, bandwidth mismatch | skew trim per channel, common sampling switch in front (one master sampler) | calibration |
| Device overstress | G overshoot, M5 without cascode | M5c cascode, slower M3 edge | speed |

## Trade-offs

Speed vs linearity vs injection all meet in the width of MS: wider is faster but injects more charge, loads the bootstrap and adds nonlinear junction capacitance. CS trades noise against everything that must drive it. Bottom-plate sampling costs a second switch and clock phase but removes the signal-dependent glitch. Bootstrapping costs area, clock load and reliability care but makes R_on constant.

## Worked example (10 bit, 500 MS/s, differential 1 Vpp)

`sh --bits 10 --fs 500M --track-frac 0.35 --cs 200f --vfs 1.0 --fin 250M --jitter 150f --differential` → track 700 ps, τ ≤ 91.8 ps (7.6 τ), tracking bandwidth ≥ 1.73 GHz, total R ≤ 459 Ω → MS ≤ 250 Ω, MB ≤ 80 Ω, driver ≤ 130 Ω; kT/C 204 µV rms → thermal SNR 64.8 dB vs quantization 62.0 dB (CS is sufficient, not excessive); jitter SNR 72.6 dB; combined ENOB 9.66. If MS at the slow corner needs W = 12 µm for 250 Ω and its gate C is ≈ 12 fF, C_G ≈ 20 fF → CB ≈ 150–200 fF.
