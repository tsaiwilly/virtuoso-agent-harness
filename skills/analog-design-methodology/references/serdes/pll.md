# Block card: PLL for SerDes clocking (charge-pump PLL; notes for digital PLL)

Transistor-level map of an LC PLL (which device does what, start sequence): `serdes-circuit-anatomy` (card `pll_chain_map.md`).

Devices: PFD (two flip-flops + reset delay) → charge pump (UP/DN current sources I_cp with switches) → loop filter (R in series with C1, C2 in parallel: type-II, third order) → VCO (ring: delay cells or inverters with current/voltage control; LC: tank + cross-coupled pair + varactor, coarse capacitor bank) → divider N → PFD. Supplies from low-noise LDOs. Digital PLL equivalent: bang-bang or TDC phase detector → digital loop filter (proportional gain Kp, integral gain Ki) → DCO.

## When to use this topology

| Choice | Use it when | Weakness |
|---|---|---|
| LC VCO | RJ target ≤ ~200–300 fs rms at ≥ 16–25 GBd, narrow frequency range | inductor area, tuning range 15–30 %, coupling/pulling |
| Ring VCO | wide range, small area, multi-phase outputs for free | 15–30 dB worse phase noise at the same power, high supply sensitivity → needs wide loop bandwidth and a quiet LDO |
| Analog charge-pump loop | default, well understood, low in-band noise | large C1 (area), CP mismatch/leakage spurs |
| Digital PLL (BBPD + DLF + DCO) | scaled nodes, small area, programmable Kp/Ki | bang-bang limit cycle, DCO quantization, loop latency |
| Sub-sampling / reference-sampling / double-sampling PLL | 112G/224G PAM4 clocking with tens-of-fs jitter targets, where `N²` CP/divider noise is intolerable ([references/serdes/sspll_quadrature_clocking.md](sspll_quadrature_clocking.md), `serdes_calc.py sspll`) | narrow capture window → mandatory frequency-locked loop with a dead-zone detector |
| DTC-based fractional-N (background DTC-gain calibration) or cascaded PLL sharing one modulator | fine fractional step / SSC with tens-of-fs RJ and low near-integer spurs ([references/serdes/fractional_pll_dtc_cascaded.md](fractional_pll_dtc_cascaded.md), `serdes_calc.py fracpll`) | DTC supply-droop memory & LMS convergence (or a 2nd VCO in the cascaded form) |
| MDLL / sub-harmonic injection-locked clock multiplier (`ILCM`) | inductorless ring multiplier with sub-ps jitter (`f_inj ~ f_ref/4`), or a low-power LC sub-harmonic ILCM ([references/serdes/mdll_ilcm_dll_clocking.md](mdll_ilcm_dll_clocking.md), `serdes_calc.py ilcm`) | `f_ref` spur unless the frequency-tracking loop holds the error to tens of ppm; requires a clean crystal input |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Integrated RJ (e.g. 1 MHz … f_baud/2, or the standard's CDR-weighted band) | 100–500 fs rms |
| Loop bandwidth f_c | LC: 0.3–2 MHz; ring: 5–20 MHz; always ≤ f_ref/10 |
| Phase margin | 55–70° (jitter peaking < 1–2 dB) |
| Reference spur | ≤ −50 to −60 dBc |
| K_vco | LC: 50–500 MHz/V per band (with coarse bands); ring: 1–10 GHz/V |
| VCO FoM | LC: −180 to −195 dBc/Hz; ring: −150 to −165 dBc/Hz |
| Lock time | 10–100 µs incl. band calibration |

## Key equations

- Loop gain `L(s) = (I_cp·K_vco/N)·(1+s·R·C1) / (s²·(C1+C2)·(1+s·R·C1·C2/(C1+C2)))` (K_vco in Hz/V).
- Bandwidth `f_c ≈ I_cp·R·K_vco/(2π·N)`; zero `1/(2π·R·C1)`; third pole `≈ 1/(2π·R·C2)`. Design for PM: zero at `f_c/γ`, pole at `f_c·γ`, `γ = tan(PM)+sec(PM)` (PM 60° → γ = 3.73, C1/C2 = γ²−1 ≈ 13).
- `ω_n = √(I_cp·K_vco/(N·C1))`, `ζ = (R·C1/2)·ω_n`. In Kp/Ki language: proportional path gain `Kp ∝ I_cp·R`, integral path `Ki ∝ I_cp/C1`; `f_c ∝ Kp`, zero frequency `= Ki/Kp`; stable when the zero is ≥ 3–4 × below f_c.
- Noise shaping: reference, PFD/CP and divider noise are multiplied by N (20·log N) and **low-pass** filtered by the loop; VCO noise is **high-pass** filtered. Minimum jitter: put f_c where the VCO's free-running phase noise equals the in-band floor. Noisy VCO (ring) → wide f_c; clean VCO (LC) with noisy reference → narrow f_c.
- CP noise: in-band floor falls ~3 dB per doubling of I_cp (scale C1, C2 up and R down to keep the loop).
- Loop-filter resistor: `v_n = √(4kT·R)` on V_ctrl, converted by K_vco → phase noise `L(Δf) = 10·log(K_vco²·4kT·R/(2·Δf²))`; lower K_vco or R reduces it.
- Reference spur from ripple ΔV (peak) on V_ctrl: `spur = 20·log(K_vco·ΔV/(2·f_ref))` dBc. Ripple comes from CP up/down mismatch, leakage, charge injection; C2 attenuates it.
- VCO FoM `= L(Δf) − 20·log(f0/Δf) + 10·log(P/1 mW)`; phase noise improves 3 dB per 2× power at best.
- RMS jitter from phase noise: `python <skill>/scripts/analog_calc.py jitter pn.csv --fc <f0> --f1 .. --f2 ..`.
- Digital PLL: BBPD linear gain `K_bb = 1/(√(2π)·σ_Δt)`; proportional step should be comparable to the random jitter per reference cycle (too small → slow, VCO noise dominates; too large → limit-cycle jitter); `Ki ≤ Kp/32…Kp/256`; every cycle of loop latency adds limit-cycle amplitude `(1+2D)` × step.

## Sizing procedure

1. Specs: f_out, f_ref → N; integrated jitter and band; spur; power.
2. VCO first: simulate phase noise (`pss`+`pnoise`) and K_vco curve at the power budget. Compute FoM; if far from the typical range, fix the VCO before the loop.
3. Estimate the in-band floor (reference + CP + divider, × N²). Choose f_c at the crossover with the VCO noise, capped at f_ref/10.
4. `python <skill>/scripts/serdes_calc.py pll --design --fc <f_c> --pm 60 --kvco <Hz/V> --icp <A> --n <N> --fref <f_ref>` → R, C1, C2, ζ, R noise, lock time.
5. C1 too large for the area budget or series `R*I_cp` step ripple drives CP out of compliance → switch to **dual-path split `Kp/Ki` (`serdes_calc.py pll --dual-path --design --fc <f_c> --pm 65 --kvco <Kvco_I> --kvco-p <Kvco_P> --icp <I_KP> --iki <I_KI> --n <N>`)**, where `Ki` drives a pure capacitive `C_I` (no series resistor) on `VCTRL_I` and `Kp` drives a separate `R_P || C_P` held near mid-supply on `VCTRL_P`: a much smaller integrating capacitor and lower resistor noise; size both with `pll --dual-path`.
6. Charge pump: match UP/DN currents within 1–2 % across the V_ctrl range that is used; long-L cascoded sources, low gm/ID (6–8); minimum PFD reset pulse just long enough to remove the dead zone. Usable V_ctrl range (both sources saturated) × K_vco must cover temperature drift after band calibration.
7. K_vco: use coarse bands so K_vco is the smallest value that still covers drift; band overlap ≥ 30 %. **Check the fine-tune span after its turn-on dead zone:** a V-to-I fine path has little slope until its device turns on, so subtract that dead span from the nominal control range to get `ΔV_ctrl,eff`. The effective span `K_vco(mid) * ΔV_ctrl,eff` must still cover one coarse step with margin (for example ≥ 1.3–1.5 ×); verify every adjacent band transition across `V_ctrl`.
8. Supplies: VCO and CP on dedicated LDOs; LDO noise × supply pushing (Hz/V) is a phase-noise source like the R noise — add it to the budget.

## Device-by-device tuning

| Device | Mainly sets | Larger / more | Other move | Stop when |
|---|---|---|---|---|
| Ring VCO delay-cell transistors | frequency `f ≈ I/(2·N·C·V_swing)`; phase noise ∝ kT/P | scale W and current together: same frequency, phase noise −3 dB per 2× power | L: minimum for speed; slightly longer L (1.5–2 × Lmin) lowers 1/f noise corner at some speed cost. **Equal rise and fall times** (P/N ratio) minimize 1/f noise up-conversion | FoM within the typical range; frequency range covers corners with margin |
| Ring VCO control device (current source / varactor / supply regulator device) | K_vco, supply sensitivity, 1/f noise injection | K_vco ↑, tuning range ↑, noise sensitivity ↑ | split: coarse digital bank + small analog K_vco; large-area long-L device for low 1/f | K_vco just covers temperature drift + margin |
| LC VCO cross-coupled pair | negative resistance gm ≥ (2–3)/R_p for start-up; parasitic C (tuning range); 1/f up-conversion | start-up margin ↑, C ↑ (range ↓), 1/f noise ↓ (area) | L near minimum; thick-oxide if swing > VDD | starts at slow/hot with ≥ 2× margin |
| LC VCO tail / bias | amplitude: current-limited `A ≈ (4/π)·I·R_p` until it reaches ~VDD (voltage-limited) | amplitude ↑, phase noise ↓ until voltage-limited; beyond that noise gets worse and power is wasted | tail filter (LC at 2·f0) or resistor/no-tail bias to remove tail 1/f noise | bias at the edge of current- and voltage-limited regimes |
| Capacitor-bank switches (LC VCO) | Q of each bank capacitor (R_on) vs off-capacitance (C_off → tuning range) | R_on ↓ (Q ↑), C_off ↑ (range ↓) | `R_on·C_off` is fixed by the technology: size for bank Q ≥ 2–3 × inductor Q at the top frequency; bias source/drain high when off | band overlap ≥ 30 % at all corners |
| Varactor | K_vco | K_vco ↑ → noise from V_ctrl, R, CP couples more | small analog varactor + bands | K_vco minimal |
| Charge-pump current sources (UP PMOS, DN NMOS) | I_cp, UP/DN matching vs V_ctrl, noise | (W·L) matching ↑; (L) rout ↑ → mismatch vs V_ctrl ↓ | low gm/ID (Vdsat 150–250 mV) for noise; cascode or a replica-feedback loop that servo-matches UP to DN at the actual V_ctrl | mismatch ≤ 1–2 % over the used V_ctrl range |
| Charge-pump switches | charge injection, clock feedthrough → ripple and spur | R_on ↓, injection ↑ | minimum size; switch at the **source** side of the current sources, or steer the unused current to a dummy node held at V_ctrl by a unity buffer | V_ctrl ripple spur within spec |
| PFD reset delay | removes the dead zone; sets CP on-time (noise, spur) | no dead zone; more CP noise and mismatch ripple | just longer than the CP turn-on time at the slow corner | — |
| Loop-filter R, C1, C2 | f_c, PM, R noise, area | see `serdes_calc.py pll` | MOS capacitors: leakage and voltage dependence → use MOM/MIM or thick-oxide devices | leakage ripple negligible |
| Divider first stage | maximum input frequency | speed ↑, power ↑ | CML or TSPC first stage, then CMOS | works at fast VCO + slow divider corner with 20 % margin |

**Tuning order**
1. VCO alone: frequency range, K_vco, phase noise, start-up, supply pushing.
2. Charge pump: current, matching vs V_ctrl, switch injection.
3. Loop filter from `serdes_calc.py pll --design`; R noise check.
4. Closed loop: lock, ripple/spur, stability at K_vco and I_cp extremes.
5. Jitter budget; then power trim on the VCO.

**Recipes**
- Jitter dominated by VCO 1/f³ region: equalize rise/fall, enlarge tail/bias devices, or widen the loop bandwidth.
- Spur too high: CP mismatch at the locked V_ctrl → servo-matched CP; reduce K_vco; add C2 (watch PM).
- LC VCO fails to start at slow/hot: more pair gm (W or current), check tank Q with the bank at max capacitance.
- Tuning range short: shrink the cross-coupled pair and the bank switch widths (less fixed C), accept slightly lower Q.
- Loop bandwidth varies 2× over corners: make `I_cp·K_vco` constant by calibrating I_cp per band.

## Testbench and measurements

| Item | How |
|---|---|
| VCO phase noise, K_vco, frequency range | `pss` + `pnoise` at several V_ctrl and bands, corners; tuning curve by V_ctrl sweep; supply pushing: f vs VDD. Frequency, duty and swing of a transient: `analog_calc.py clock`. Phase noise in dBc/Hz, device shares, 1/f³ corner and a `freq,l_dbc` file: `results_to_csv.py pnoise` (`virtuoso-design-sim`). FoM: `analog_calc.py fom vco --pn .. --f0 .. --offset .. --p ..` |
| Charge pump | DC: UP and DN currents vs V_ctrl (mismatch %), leakage with both off; transient: charge per PFD cycle at zero phase error |
| PFD/CP transfer | phase error sweep → average output current (dead zone, linearity) |
| Loop gain | phase-domain model (Verilog-A or the formula) with extracted K_vco(V), I_cp, R, C1, C2 → Bode: f_c, PM at min/max K_vco and I_cp corners (`serdes_calc.py pll` evaluate mode) |
| Closed loop | transistor-level transient from start-up: lock, V_ctrl ripple (→ spur), cycle slips; frequency step response → compare ζ with the model |
| Jitter budget | `serdes_calc.py pll --design ... --vco-pn <freq,l_dbc file> --inband <dBc/Hz> --fout .. --f1 .. --f2 ..` → jitter from the VCO (high-pass), the in-band floor (low-pass) and the loop-filter R, the total, and which part to attack |
| Divider, PFD speed | slow corner at max VCO frequency |
| Mismatch | MC / DC-mismatch (classic spectre) for CP current mismatch and static phase offset |

## Sanity ranges (bench bug if outside)

- Simulated ring-VCO FoM better than −170 dBc/Hz or LC better than −197 → noise sources disabled or wrong pnoise sideband setup.
- PM from the model > 80° → C2 missing; PM < 30° → zero above f_c (R or C1 too small).
- V_ctrl settles at a rail → band selection wrong, divider not toggling, or the loop sign is wrong. Check the loop sign before closing the loop.
- Start-up check: if the VCO bias has a slow RC filter (`τ_filt = R_filt·C_filt` comparable to or longer than the lock time), verify that the bias filter settles within the lock budget after the supply ramp. If not, pre-charge the filter node, split the filter capacitor between the supply and ground, or enable the VCO before the loop.
- A supply-controlled inverter ring has K_vco of tens of GHz/V (tens of GHz/V is typical): the loop-filter R noise alone then gives ps of jitter. Add coarse bands or a V-to-I stage before judging the loop.

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| Integrated jitter high, dominated in-band | reference, CP, divider noise | I_cp ↑ (with C ↑), cleaner reference, f_c ↓ | area, lock time |
| Jitter high, dominated out-of-band | VCO noise | f_c ↑ (≤ f_ref/10), VCO power ↑, LC instead of ring | power, area |
| Jitter peaking | PM, ζ | C1/C2 ↑, R ↑ (re-design with `pll --design`) | R noise |
| Spurs at f_ref | CP mismatch, leakage, V_ctrl ripple | match CP, C2 ↑, lower K_vco | PM, range |
| Supply-induced jitter | VCO pushing × LDO noise/PSRR | better LDO, supply-regulated/replica-biased VCO | headroom, power |
| Loop unstable at one corner | K_vco and I_cp variation (f_c moves ∝ both) | calibrate I_cp ∝ 1/K_vco, more PM | calibration |
| DPLL limit-cycle jitter | Kp step vs random jitter, latency | Kp ↓, latency ↓, finer DCO | tracking bandwidth |

## Trade-offs

Bandwidth: suppress VCO noise (wide) vs suppress reference/CP noise and spurs (narrow). Area (C1) vs noise (I_cp, R). K_vco: tuning range vs noise sensitivity. LC vs ring: jitter vs area and multi-phase. Kp vs Ki: bandwidth/tracking vs peaking and dither.

## Worked examples

1. **12 GHz LC PLL (`N = 96`):** f_ref 125 MHz, f_out 12 GHz, LC VCO K_vco = 1 GHz/V, I_cp = 200 µA, target f_c = 2 MHz, PM 60°: `pll --design --fc 2M --pm 60 --kvco 1G --icp 200u --n 96 --fref 125M` → R = 6.5 kΩ, C1 = 45.7 pF, C2 = 3.5 pF, zero 536 kHz, third pole 7.5 MHz, ζ = 1.0, R noise 10.4 nV/√Hz, f_ref/f_c = 62.5 ✓. If K_vco is 1.5 GHz/V at the fast corner: `pll --kvco 1.5G --icp 200u --n 96 --r 6.498k --c1 45.7p --c2 3.535p` → f_c = 2.85 MHz, PM = 58° (still fine; the jitter optimum has moved, so re-check the noise budget, or calibrate I_cp ∝ 1/K_vco to hold f_c).

2. **Ring PLL with a V-to-I fine path:** a heavily degenerated fine tuner (small K_vco) saves loop-filter area and 1/f noise. Check the fine path for a dead zone near its turn-on voltage at the slow corners: it can shrink the effective span below one coarse-band step and leave gaps between bands. The span left after the dead zone, `K_vco(mid)·ΔV_ctrl,eff`, must cover one coarse step with margin (for example ≥ 1.3–1.5 ×). A low-pass filter on the bias mirror cuts its 1/f and thermal noise; keep the filter corner low enough that the filter resistor's own noise stays below the mirror noise, and keep the loop bandwidth ≤ f_ref/10 (re-run `pll --design` after changing K_vco).
