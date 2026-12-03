# Block card: CDR (clock and data recovery) loop

Devices (digital PI-based CDR, the default for multi-lane SerDes): phase detector from slicer outputs — **bang-bang / Alexander** (data + edge samples, 2× oversampling) or **baud-rate / Mueller-Müller** (data + error samples) → deserialize and sum/vote early-late over M UI → digital loop filter: proportional gain **Kp** and integral (frequency) gain **Ki** → phase accumulator → **phase interpolator (PI)** code → PI mixes two PLL phases (I/Q) into the sampling clock. Alternatives: analog CDR (PD + charge pump + VCO in the loop), forwarded-clock receiver (PI/DLL deskew only, no frequency tracking).

## When to use this topology

| Choice | Use it when | Weakness |
|---|---|---|
| PI-based digital CDR (shared PLL) | multi-lane, each lane tracks its own phase/ppm | PI nonlinearity, loop latency, quantized phase |
| Bang-bang (Alexander) PD | robust lock, independent of equalization | edge samplers and quadrature clock phases (2× sampler count and clock power) |
| Baud-rate (Mueller-Müller) PD | save the edge samplers (reuse error slicers) | lock point depends on the pulse response (h₁ = h₋₁): interacts with CTLE/DFE adaptation |
| Analog VCO-based CDR | single lane, lowest latency | one VCO per lane, pulling, no digital flexibility |
| Hybrid CDR: low-latency proportional path + digital integral path | high-rate deserialized PAM4 RX (56G and above) where digital latency would eat the phase margin; wide `JTOL` with little jitter peaking and dither | a fast analog or local-delay `Kp` path (a few UI of latency) next to the digital `Ki` accumulator |
| Jitter-attenuating retimer CDR | retimers that need BOTH wide `JTOL` AND jitter transfer well below unity in band | requires a feedforward phase-subtraction path |
| Referenceless single-loop CDR (frequency detector + PD) | multi-rate optical/backplane links with no external reference clock pin | needs a jitter-tolerant rotational or quadricorrelator FD + seamless hand-off to the phase loop |
| Forwarded clock + per-lane deskew | DDR / UCIe / source-synchronous ([references/serdes/ucie_d2d_optical_lpo.md](ucie_d2d_optical_lpo.md)) | no frequency tracking; jitter correlation depends on delay mismatch between clock and data paths |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Loop bandwidth | f_baud/1000 … f_baud/2500 (e.g. 4–30 MHz); set by the jitter-tolerance mask corner |
| Jitter tolerance | above the mask: e.g. ≥ 0.1–0.15 UIpp at high frequency, rising 20 dB/dec below the corner |
| Frequency offset | ±100–300 ppm (plus up to 5000 ppm SSC in some standards → needs the Ki path) |
| Loop latency | 10–50 UI total (slicer → deserializer → vote → filter → PI) |
| PI resolution / INL | 1/64–1/128 UI per step; INL ≤ 1–2 LSB, monotonic |
| Recovered-clock dither | ≤ 0.01–0.03 UIpp |
| Jitter peaking | ≤ 1–2 dB |

## Key equations (per loop update, every M UI; e = sum of M early/late votes)

- Update: `phase += Kp·e + freq`, `freq += Ki·e` (units: UI).
- Linearized bang-bang PD gain: `Kpd = 2·TD/(√(2π)·σ_j)` votes per UI of phase error (TD = transition density ≈ 0.5, σ_j = rms jitter at the PD in UI). **The loop gain depends on the input jitter**: less jitter → higher gain → wider bandwidth.
- Bandwidth `f_c ≈ Kp·Kpd·f_baud/(2π)`; damping `ζ = (Kp/2)·√(Kpd·M/Ki)` → for a target ζ: `Ki = Kpd·M·Kp²/(4ζ²)`; keep ζ ≥ 1.5–2.
- Latency D (in updates) costs phase margin `≈ 360°·f_c·(D+0.5)·M/f_baud`.
- Bang-bang limit cycle (when the loop is quieter than its own step): dither `≈ (1+2D)·(max phase step per update)` peak-to-peak → reduce latency first, then Kp.
- Frequency tracking: proportional path alone tracks up to `Kp·(M_eff/M)·10⁶` ppm (slew limit) with a static phase lag; the Ki path removes the lag. SSC needs Ki fast enough for the frequency ramp `df/dt`.
- Jitter tolerance at frequency f: `JTOL(f) ≈ (timing margin of the eye)·|1 + L(jf)|` → 20 dB/dec (first order) or 40 dB/dec (with Ki) below f_c.
- PI: output phase `≈ atan2(w_Q, w_I)` for sinusoidal inputs; linear mixing requires the input edges to overlap: rise time ≳ phase spacing (slow the PI inputs or use more input phases: 8 instead of 4). Phase step = spacing/2^bits.
- Mueller-Müller timing function: `e·d` correlation `∝ h₁ − h₋₁` → locks where pre- and post-cursor are equal; any equalizer change moves the lock point (see the alternatives that lock on a chosen cursor ratio or on minimum MSE in [references/serdes/adaptive_loops_com.md](adaptive_loops_com.md)).
- **Hybrid CDR with a low-latency proportional path:** in a high-rate deserialized RX (`M = 32..64 UI`, `D_dig = 4..6` updates `= 128–384 UI`), digital latency costs `360° * f_c * tau_dig` of phase margin, which shows up as jitter-transfer peaking and limit-cycle dither. Routing early/late votes directly from the front-end latches to a fast analog proportional path (charge pump, varactor or local delay line, `tau_prop` of a few UI) while keeping `Ki` in the slow digital loop gives `L_hyb(jw) = (w_c / jw)*e^(-jw*tau_prop) + (w_c*w_z / (jw)^2)*e^(-jw*tau_dig)`: the phase margin and peaking are then set by the short proportional delay, and the dither drops with it (check with `serdes_calc.py cdrpi`).
- **Decoupling `JTOL` from jitter transfer in retimers:**
  A classic single-loop CDR obeys `JTOL(f) / Eye_HF = |1 + L(jf)|` and `JTRAN(f) = |L(jf) / (1 + L(jf))|`: widening `f_c` for `JTOL` passes input jitter up to `f_c` on to the retimed TX. Two ways around it: (1) a jitter-attenuating retimer estimates the low-frequency recovered phase modulation inside the CDR and subtracts a scaled copy on the retimer TX PI (jitter transfer pushed below unity in the low-frequency band while `JTOL` stays wide); (2) inject a phase correction into the oscillator only when the phase error leaves a threshold window, which extends high-frequency `JTOL` without disturbing the steady-state jitter transfer.
- **Filtering PAM4 transitions for the phase detector:**
  Among the `12` PAM4 symbol transitions, `6` (`+-3 <-> -+3`, `+-1 <-> -+1`, `+3<->+1`, `-3<->-1` with 3 edge slicers) cross their thresholds symmetrically at `-0.5 UI`, whereas skewed transitions (`+3 <-> -1`, `-3 <-> +1`) cross `V_th = 0` early or late by a fraction of a UI set by the edge shape (pattern-dependent jitter, PDJ). With vote summation, keeping the symmetric transitions plus only the skewed votes whose direction is unambiguous, or the symmetric transitions only, removes most or all of this PDJ and raises high-frequency `JTOL`. The calculator models four choices: `all`, `symmetric-only`, `symmetric+unambiguous` and `all-deskewed` (an idealised bound) (`serdes_calc.py cdrpi --baud 56e9 --pam 4 --pam4-filter symmetric+unambiguous`).
- **Referenceless frequency acquisition (quadricorrelator-type frequency detector + cycle-slip detector):**
  Without a reference clock, a plain `BBPD` has a pull-in range of only a few thousand ppm. Pair a jitter-tolerant rotational or quadricorrelator frequency detector (active when cycle slips occur) with an automatic lock-detector hand-off that gates the frequency detector off once the frequency error is within a few hundred ppm, so its false votes on random jitter never corrupt the steady-state `BBPD` phase lock.

## Sizing procedure

1. Jitter-tolerance mask → loop bandwidth f_c (≈ mask corner frequency × 1–2). ppm/SSC spec → need for Ki.
2. Count latency D (updates) for the architecture and deserialization factor M.
3. `python <skill>/scripts/serdes_calc.py cdr --kp <Kp> --ki <Ki> --baud <f> --decim <M> --latency <D> --sigma-ui <σ_j>`: choose Kp for f_c, Ki for ζ ≈ 2, check phase margin ≥ 60°, dither within the jitter budget, ppm range ≥ 3 × the spec.
4. Re-run with σ_j at its minimum and maximum expected value (clean vs stressed input): bandwidth scales as 1/σ_j — the loop must be stable at the lowest jitter and still track at the highest.
5. PI: bits from the dither/jitter budget (LSB ≤ 1/64 UI typical); design it with [references/serdes/phase_interpolator.md](phase_interpolator.md) (architecture, edge-rate control, uniform steps over corners).
6. Phase-detector choice fixes the slicer count → feed back to the summer/clock loading ([references/serdes/slicer_ber.md](slicer_ber.md)).
7. Order of adaptation: CDR locks first with default EQ; then DFE/CTLE adaptation with a much smaller loop gain (≥ 10× slower than the CDR) so the loops do not fight (especially with a baud-rate PD).

## Device-by-device tuning

The CDR loop is digital; its "devices" are gains, word lengths and pipeline stages. Transistor-level tuning of the phase interpolator is in `references/serdes/phase_interpolator.md`; of the samplers in `references/serdes/slicer_ber.md`.

| Knob | Mainly sets | Larger | Smaller | Stop when |
|---|---|---|---|---|
| Kp (proportional gain) | bandwidth, tracking of jitter and ppm, dither, phase margin vs latency | bandwidth ↑, low-frequency jitter tolerance ↑; dither ↑, more input-noise transfer, PM ↓ with latency | quieter clock; may fail the low-frequency tolerance mask | bandwidth ≈ mask corner; dither within the jitter budget |
| Ki (integral gain) | frequency-offset and SSC tracking; damping | tracks SSC ramp; ζ ↓ → jitter peaking | ζ ↑; static phase error during SSC | ζ ≥ 1.5–2; SSC phase error ≤ 0.05 UI |
| Decimation M (UI per update) | update rate, filtering of votes | easier timing, more latency in UI | — | update logic closes timing |
| Vote vs sum of early/late | step size per update | (sum) faster slewing, more dither | (majority vote) constant small step | — |
| Pipeline latency D | phase margin, dither `(1+2D)·step` | timing closure easier | PM ↑, dither ↓ | D as small as timing allows: remove registers before lowering Kp |
| Phase accumulator fractional bits | resolution of Kp, Ki | finer gains | — | Ki representable (often 2⁻¹⁰…2⁻¹⁶ of an LSB) |
| PI resolution | quantization of the phase | finer step, larger PI | — | LSB ≤ 1/64 UI |
| Gain scheduling (acquisition vs tracking) | lock time vs steady-state jitter | — | start with large Kp/Ki, reduce after lock | lock time and dither both met |

**Tuning order**
1. Latency count, M.
2. Kp for bandwidth at nominal input jitter; check at min/max jitter (gain ∝ 1/σ_j).
3. Ki for ζ and SSC.
4. Dither and jitter tolerance in the behavioral model.
5. Adaptation-loop gains ≥ 10× slower than the CDR.

**Recipes**
- Passes with a stressed (jittery) input but rings with a clean input: BB gain rose → lower Kp or add dither-based gain control.
- Fails SSC: raise Ki; if ζ then drops, raise Kp too and cut latency.
- Dither too large at the required bandwidth: reduce D; use sum instead of vote with smaller Kp; finer PI.
- Lock point drifts when the DFE adapts (baud-rate PD): slow the adaptation, or switch to the Alexander PD.

## Testbench and measurements

| Item | How |
|---|---|
| PI transfer | transient per code (all codes, both PI quadrants/octants): output delay via `cross()` → phase vs code → INL/DNL, monotonicity, amplitude and duty cycle vs code; corners and MC (classic spectre) |
| PI jitter and supply sensitivity | `pss`+`pnoise` at a few codes; supply tone → output phase |
| Phase-detector transfer | sweep data-to-clock phase with a PRBS → average early−late (gain around lock, with realistic jitter) |
| Loop dynamics | behavioral model (Verilog-A/SystemVerilog or script) with the extracted PD gain, PI INL, latency: step in phase and frequency (ppm) → lock time, ζ, dither; sinusoidal jitter sweep → jitter tolerance and jitter transfer |
| Transistor-level closure | short closed-loop transient with real slicers, deserializer and PI at one or two ppm offsets: lock acquisition, no cycle slips, dither amplitude; verify the latency count |
| Interaction | CDR + DFE/CTLE adaptation enabled together in the behavioral model: lock point stable |

Transistor-level transient cannot show jitter tolerance (needs ≥ 10⁶ UI): use the behavioral loop with extracted block parameters.

## Sanity ranges (bench bug if outside)

- Recovered phase walks away steadily → PD polarity inverted (early/late swapped) or PI code direction reversed.
- Dither ≫ (1+2D)·step → latency is larger than counted, or Ki too large (ζ < 1).
- PI output amplitude collapses at mid codes → input phases not overlapping/too fast, or weights not summing to a constant.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Fails low-frequency jitter tolerance | f_c, Ki path | Kp ↑, Ki ↑ | dither, peaking |
| Fails high-frequency jitter tolerance | eye timing margin, dither, PI INL | EQ/eye width, Kp ↓, latency ↓ | tracking |
| Jitter peaking / slow ringing | ζ | Ki ↓ or Kp ↑ | ppm tracking |
| Large dither | latency D, step size | pipeline less, vote instead of sum, Kp ↓ | bandwidth |
| Loses lock with ppm offset / SSC | slew limit of Kp path, Ki range and saturation | Ki ↑, wider frequency register | peaking |
| Bandwidth changes with channel | Kpd ∝ 1/σ_j | gain scheduling / adapt Kp | logic |
| Lock point off-center (MM PD) | pulse-response asymmetry h₁ vs h₋₁ | TX pre-tap, CTLE setting, phase offset code | EQ interaction |
| Spurs/DJ at PI code rollover | PI INL, quadrant-boundary mismatch | calibrate I/Q (phase spacing), more PI bits | area |

## Trade-offs

Kp: tracking bandwidth and ppm range vs dither and noise transfer. Ki: frequency/SSC tracking vs damping (peaking). Latency: pipelining for timing closure vs phase margin and dither. Bang-bang vs baud-rate PD: robustness vs sampler count. PI resolution vs area/linearity.

## Worked example (32 GBd, M = 8, D = 3 updates, σ_j = 0.02 UI)

Target f_c ≈ baud/1600 = 20 MHz: `cdr --kp 0.0002 --ki 4e-7 --baud 32G --decim 8 --latency 3 --sigma-ui 0.02` → Kpd = 20, f_c = 20.3 MHz, ζ = 2.0, PM = 80° (latency costs 6°), dither 0.011 UIpp, proportional ppm range 200 ppm → for a ±300 ppm spec the Ki path must carry the offset (it does: integral action). With D = 8: PM 71°, dither 0.027 UIpp → near the budget: cut latency before lowering Kp.

For **96G PAM4 (`48 GBd`, `M = 32`, `D_dig = 5 = 160 UI`)** comparing a pipelined digital PI-CDR vs a **hybrid CDR with a `2-UI` proportional path + jitter-attenuating retimer (8 dB) + 7-bit integrating PI**: run `python <skill>/scripts/serdes_calc.py cdrpi --baud 48e9 --fclk 12e9 --kp 0.00025 --ki 6e-7 --decim 32 --latency 5 --prop-latency-ui 2 --retimer-atten-db 8 --pam 4 --pam4-filter symmetric+unambiguous --pi-mode integrating4 --pi-bits 7 --iq-err-deg 0.4 --ppm 200` → pipelined loop suffers `PM = 47.8°`, `+2.16 dB` peaking and `0.096 UIpp` dither, whereas the **`2-UI` proportional path** restores **`PM = 88.7°`, `+0.14 dB` peaking (`-7.86 dB` jitter transfer with the retimer subtraction), and `0.009 UIpp` dither**.
