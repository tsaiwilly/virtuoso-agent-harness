# Block card: DFE summer and tap feedback

Devices (resistive-load current summer): main pair M1/M2 (degenerated, gm_main) converting the VGA/CTLE output into current in the loads RD; one current-steering pair per tap k (tail current I_k from a tap DAC, gates driven by a previous decision D[n−k]) dumping ±I_k into the same loads; sign switch per tap; load capacitance C_sum = all pair drains + slicer inputs + wiring. Outputs feed the data / edge / error slicers.

## When to use this topology

| Choice | Use it when | Cost |
|---|---|---|
| Direct-feedback h1 in the summer | `clk→Q + tap settle + setup ≤ 1 UI` closes at the slow corner | summer τ must be very small → RD small → power |
| **Loop-unrolled (speculative) h1**: two slicers per phase with thresholds +h1 and −h1 (static offsets), a mux picks one using the previous decision | h1 timing cannot close, or h1 is large | 2× data slicers (PAM4: 4×3), 2× clock and summer load; critical path becomes `clk→Q + mux ≤ 1 UI` (digital) |
| h1 as static ±h1 offset in two separate summers (one per speculative path) | slicer has no offset input, or the offset range is too small | 2 summers → 2× summer power; the VGA drives 2× load |
| h2…hN in the analog summer (direct feedback) | always: these have ≥ 2 UI, so retimed (latched) decisions can drive larger, slower tap pairs | each tap adds C_sum and headroom |
| Integrating summer (current integrates on C for ~1 UI, then reset) | half/quarter-rate, low power | sinc droop (−3.9 dB at Nyquist for 1 UI integration), needs reset phase, gain depends on C and T |
| Floating / far taps (position programmable) | reflections at known delays | mux of delayed data, extra load |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Tap range | h1 up to 0.5–0.7 × h0; h2 0.2–0.3; h3+ ≤ 0.1–0.15 × h0 |
| Tap resolution | LSB ≤ 1–2 % of h0 (5–7 bit DAC), monotonic |
| Summer τ = RD·C_sum | ≤ (1 UI − clk→Q − setup)/2.3 for direct h1; ≤ 0.2–0.25 UI otherwise |
| Main-path gain | 0–6 dB (often tunable) |
| Linearity | main path linear up to (signal + un-cancelled ISI) peak; PAM4: RLM ≥ 0.95 at the slicer |
| Output CM shift over tap codes | ≤ 30 mV, or tracked by the slicer bias |

## Key equations

- Tap voltage at the summer output: `V_k = I_k·RD` (differential ±) → `I_k = h_k/RD`.
- Settling of a tap step: error `ε = exp(−t/τ)`, `τ = RD·C_sum` → 10 % error needs 2.3 τ, 5 % needs 3 τ. Residual error acts as un-cancelled ISI `ε·h_k`.
- Direct h1 timing: `t_clk→Q(slicer, at small overdrive) + t_wire/buffer + 2.3·τ + t_setup(slicer aperture) ≤ 1 UI`.
- Unrolled h1 timing: `t_clk→Q + t_mux + t_setup,mux-latch ≤ 1 UI`; h2 path: `t_clk→Q + t_mux + t_latch + 2.3τ ≤ 2 UI`.
- Headroom: all pair currents flow in the loads: `V_CM,out = VDD − (2·I_main + ΣI_k)·RD/2`. Every tap added lowers the output CM and the swing room. Constant-total-current tap DACs (unused current dumped to the other side or to a dummy) keep CM fixed over tap codes.
- Output swing limit (differential peak): `(2·I_main + ΣI_k)·RD` is the absolute limit; signal peak before cancellation = `h0 + Σ|h_k|` (worst pattern) must stay inside the main pair's linear range.
- Main gain `gm_main·RD/(1+gm_main·RS/2)`; tunable by RS or by I_main/RD codes.
- Error propagation: one wrong decision feeds back a wrong tap → burst errors; BER multiplies by ~2 (small h1) to ~5–10 (h1/h0 > 0.7, many taps).
- Integrating summer: gain `gm·T_int/C`; frequency response `sinc(f·T_int)`.

## Sizing procedure

1. From the link budget and pulse response (after CTLE/VGA): h0 and h1…hN at the summer output; use `python <skill>/scripts/serdes_calc.py eye --cursors ... --dfe N` to get tap values and the residual eye.
2. Count the loads: data slicers × phases (× 2 if unrolled) + edge + error slicers → slicer input C; add tap-pair drains → C_sum estimate.
3. Timing: UI, slicer clk→Q at the slow corner with small overdrive, setup → allowed τ → `RD = τ/C_sum`. If RD comes out below ~100 Ω (too much current for the swing) → unroll h1.
4. `I_main`: `I_side·RD ≥ h0 + Σ|h_k|` peak (linear headroom); `I_k,max = h_k,max/RD`.
5. Devices: main pair L = Lmin, gm/ID 8–10, degenerated for linearity; tap pairs small (minimum L, sized to switch fully with the logic swing they receive: need `ΔV_gate ≥ √2·Vov`); tap tail DAC devices long L, low gm/ID (matching).
6. CM plan: compute V_CM,out for min and max total tap current; if the shift > 30 mV use constant-current tap DACs or a CM-tracking replica for the slicer/vref.
7. Tap drivers: h1 from the slicer output with minimum delay (may use the un-latched StrongARM outputs in half/quarter-rate); h2+ from retimed latches. Match delay of P/N.
8. Sign: each tap needs polarity control (swap gates) — post-cursors can be negative.
9. Tap-weight DACs (P/N outputs, common-mode behaviour, monotonic steps for SS-LMS): design them with [references/blocks/current_dac.md](../blocks/current_dac.md).

## Half-rate and quarter-rate notes

| Item | Half-rate | Quarter-rate |
|---|---|---|
| Summers | shared, or one per phase (even/odd) to cut C_sum per node | one per phase is common |
| h1 source for phase p | decision of phase p−1 (the other slicer), valid within 1 UI | previous phase |
| h2 source | own previous decision (2 UI old) | phase p−2 |
| Slicer evaluation/reset | 1 UI evaluate, 1 UI reset | up to 2 UI evaluate; decisions held longer → easier h2+ |
| Extra errors | even/odd offset and tap mismatch → calibrate each slicer and each tap copy | 4 sets of offsets; phase spacing error |

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Other move | Stop when |
|---|---|---|---|---|
| Main pair M1/M2 (degenerated) | main-path gain, linear range, share of C_sum (drain C) | gm ↑, Vov ↓ (linear range ↓), C_sum ↑ | current ↑: linear range ↑ and output swing limit ↑; CM ↓ → RD ↓ → τ ↓ (good) at the cost of power | signal + un-cancelled ISI peak ≤ 1 dB compression point |
| Tap pairs (one per tap) | switch the tap current; their drain C adds to C_sum for every tap | fully switches with a smaller gate swing; C_sum ↑ (all taps pay) | drive the gates rail-to-rail (CMOS levels) so the pair can be tiny; with CML-level drive need `ΔV_gate ≥ √2·Vov` at the **maximum** tap current | each pair sized for its own max current: h1 pair largest, far taps minimum size |
| Tap tail DAC sources | tap weight accuracy, range; tail-node C | (units) range ↑ | long L, low gm/ID (5–8) for matching; a large tail-node C slows tap switching (the tail node must settle each time the pair flips) → keep the DAC's cascode close to the pair | `VDS ≥ Vdsat + 50 mV` at the lowest output CM (all taps at max), fast/hot |
| Tap sign switches | polarity | Ron ↓, C ↑ | place before the tap pair gates (swap data polarity), not in the current path | — |
| RD loads | τ = RD·C_sum, tap voltage I_k·RD, gain, CM | — | RD ↓: τ ↓; every current must rise to keep voltages | τ target at slow corner with extracted C_sum |
| Slicer input devices (load) | most of C_sum; kickback | — | fewer or smaller slicers; per-phase summers split the load | C_sum budget |
| h1 feedback buffer (if any) | delay and edge rate into the h1 tap | delay ↓, load on slicer ↑ | drive h1 directly from the slicer's regenerating nodes if the swing suffices | h1 loop margin ≥ 10 % UI at the slow corner |

**Tuning order**
1. C_sum inventory (slicers, taps, main, wire) → RD for τ.
2. Tap currents from h_k/RD; main current from linear headroom.
3. CM and headroom of every tail at max total tap current.
4. Tap-pair sizes for full switching; settling of each tap.
5. Closed-loop h1 timing at the slow corner; then noise and linearity.

**Recipes**
- h1 loop short by a few ps: move the h1 tap pair's drain connection close to the slicer, minimum-size the far-tap pairs, split the summer per phase — all cut C_sum without more current.
- Tap weight smaller than I_k·RD: the pair is not fully switched (increase gate swing or W) or the tail is in triode at low CM.
- Output CM too low with all taps on: complementary (PMOS) tap DACs injecting from the top, or constant-current taps with reduced RD.
- Tap settles slowly with a "foot": tail-node capacitance → cascode the DAC, shrink the tail node.
- Tap weights dither or stall during adaptation: non-monotonic or noisy tap DAC → see the current DAC card.
- Main path compresses on isolated pulses: degeneration ↑ and VGA target ↓; DFE needs the un-cancelled waveform to stay linear.

## Testbench and measurements

1. Main path: AC gain/bandwidth with all taps off and all on (C_sum is the same; check CM); DC sweep → `serdes_calc.py lin`.
2. Tap DAC: sweep every code at corners → V_k vs code (range, LSB, DNL/INL, monotonic); MC (classic spectre) for tap mismatch between phases.
3. Tap settling: toggle D[n−k] with the real driver edge → time for the summer output to reach 90 % and 95 % of V_k.
4. **Closed-loop h1 timing**: transient with real slicer + feedback, input pattern with worst-case transitions and smallest overdrive, slow corner / low VDD / hot. Sweep the h1 code: the eye at the slicer input (sampled at the clock edge) must improve monotonically up to the optimum. Margin = how much extra delay (inserted ideal delay element in the feedback) the loop tolerates before errors.
5. Eye with DFE on: PRBS through channel + CTLE + VGA + summer + slicers; plot the summer output folded at the UI, sampled value at the decision instant (the "DFE eye" is only valid at the sampling instant).
6. Noise: integrated output noise of the summer (adds to the slicer noise in the BER budget).
7. Output CM vs total tap current; supply sensitivity.

## Sanity ranges (bench bug if outside)

- Eye gets worse when a tap is enabled → wrong tap sign or the decision is delayed by one extra UI (the tap cancels the wrong cursor).
- Summer output CM drops by > 100 mV when taps turn on → tap currents not budgeted in the headroom.
- Tap voltage ≠ I_k·RD by > 20 % → tap pair not fully switched (logic swing too small) or tail in triode.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| h1 loop fails at slow corner | break-down of clk→Q, wire, τ, setup | RD ↓ (I ↑), C_sum ↓ (fewer/smaller slicers, per-phase summers), unroll h1 | power / slicer count |
| Tap not fully effective | settling error ε·h_k; partial switching of the tap pair | faster tap driver edge, smaller tap devices | driver power |
| Compression before cancellation | signal + ISI peak vs main-pair range | degeneration ↑, lower VGA target, more CTLE boost | noise |
| CM moves with adaptation | ΣI_k change | constant-current DAC | static power |
| Even/odd eyes differ | per-phase offset, tap mismatch, clock DCD | per-phase calibration, DCC | calibration logic |
| Burst errors | h1/h0 too large | more linear EQ (CTLE/FFE), FEC-aware | noise |

## Trade-offs

Number of taps and slicers vs C_sum (speed, power); direct vs unrolled h1 (analog settling vs slicer count); resistive vs integrating summer (linearity/simplicity vs power); DFE reliance vs error propagation.

## Worked example (20 Gb/s, UI 50 ps, half-rate, direct h1)

Slow-corner clk→Q 18 ps, setup 4 ps → 28 ps left → τ ≤ 28/2.3 = 12 ps. C_sum = 60 fF (2 data + 1 edge + 1 error slicer, 3 taps) → RD ≤ 200 Ω. h0 = 120 mV, h1 = 50 mV, h2 = 20 mV, h3 = 10 mV → I_1 = 250 µA, I_2 = 100 µA, I_3 = 50 µA; I_side ≥ (120+80) mV/200 Ω = 1.0 mA. CM drop = (2.0 mA + 0.40 mA)·200/2 = 240 mV → output CM = VDD − 0.24 V. If clk→Q grows to 28 ps at another corner: τ ≤ 7.8 ps → RD ≤ 130 Ω → 1.5× current → consider unrolling h1.
