# Block card: TX driver with FFE (SST / CML) and serializer output stage

Devices: N identical driver slices in parallel. SST slice = pull-up PMOS (or NMOS) + pull-down NMOS, each in series with a poly resistor; slice impedance N·Z0 so that all slices in parallel give Z0 = 50 Ω per side. CML driver = differential pair with tail current into 50 Ω loads. FFE: slices are assigned to taps (pre c₋₁, main c₀, post c₊₁, …); each tap group is driven by the data stream delayed by the tap index and with the tap's sign. Before the driver: final serializer mux (2:1 or 4:1), pre-drivers; at the pad: ESD + T-coil ([references/serdes/rx_frontend_passive.md](rx_frontend_passive.md)); driver supply from an LDO (swing control).

## When to use this topology

| Topology | Use it when | Weakness |
|---|---|---|
| SST (voltage-mode) | default: lowest static power (`VDD/(4·Z0)`), swing set by the regulated supply | impedance depends on device Ron (needs calibration); supply noise couples to the output; pre-driver power grows with rate |
| CML (current-mode) | very high rate, small swing, need supply-noise rejection and easy impedance (resistor) | 4× the current for the same swing (`Vppd/Z0`); headroom for the tail |
| Hybrid / DAC-based (current DAC into termination) | PAM4 and long FFE with fine resolution | linearity (RLM), power |

## Typical specs and limits

| Metric | Typical |
|---|---|
| Differential swing | 0.8–1.0 Vppd (long reach), 0.4–0.6 Vppd (short reach) |
| FFE taps | 3 (pre, main, post), sometimes 2 pre + 1–2 post; total boost 0–9.5 dB, step ≤ 0.5–1 dB |
| Output impedance | 50 Ω ±10 % per side after calibration, over the output-voltage range |
| Return loss | per standard mask (≤ −10 dB low f, ≤ −6 dB near Nyquist) |
| Rise/fall 20–80 % | 0.25–0.4 UI |
| TX jitter | RJ ≤ 0.01–0.015 UI rms; DCD + DDJ ≤ 0.05–0.1 UI |
| PAM4 RLM | ≥ 0.95 |

## Key equations

- Output for bit sequence d[n] ∈ ±1: `V(n) = V_peak·Σ c_i·d[n−i]`, with `Σ|c_i| = 1` (fixed peak: all slices always drive).
- Low-frequency (long-run) level = `V_peak·|Σ c_i|` (pre/post taps are negative) → **FFE boost = 20·log10(1/|Σc_i|)**. FFE lowers the low-frequency swing; the peak never increases. −6 dB boost halves the LF amplitude at the receiver.
- Slices per tap `n_i = |c_i|·N`; tap resolution = 1/N (N = 32–64 → 0.3–0.5 dB steps near 6 dB).
- SST: swing `Vppd = VDD_drv` (matched load), static current `VDD_drv/(4·Z0)`. With FFE, slices of opposite sign fight each other → supply current rises with boost (data dependent).
- CML: `I_tail = Vppd/Z0`; single-ended low level `VDD − Vppd/2` must keep the pair and tail saturated.
- Pad pole `1/(2π·(Z0/2)·C_pad)`; `C_pad` = driver drain + ESD + pad; driver drain capacitance grows with the number/size of slices → more drive strength = less bandwidth, worse return loss.
- Slice impedance split: `N·Z0 = R_poly + R_on`; a larger R_poly share (50–70 %) makes the impedance linear vs output voltage and less PVT-dependent, but needs wider transistors for the same total.
- Pre-driver dynamic power `≈ C_gate,total·VDD²·f_toggle` — scales with N and with rate.
- Final 2:1 mux: clock duty-cycle error ΔDC → output DCD = ΔDC·T_clk (even/odd UI unequal). 4:1 mux with quarter-rate clocks: phase-spacing error → 4-UI periodic jitter.

## Sizing procedure

1. Swing and standard → topology, driver supply. `python <skill>/scripts/serdes_calc.py txdrv --type sst --vppd <V> --taps <c-1,c0,c1> --slices <N> --cpad <C> --baud <rate>` → current, LF swing, boost, slices per tap, pad pole.
2. FFE range from the equalization budget. Check the **received** LF amplitude: `V_LF,rx = Vppd·|Σc|·(channel DC gain)` must still give the eye the RX needs — if not, reduce FFE and move boost to the RX CTLE.
3. N slices: resolution need (1/N) vs pre-driver power. Thermometer-coded identical slices for monotonic FFE and impedance calibration (calibration by enabling more/fewer slices or by tuning a series device, against an external/replica reference resistor).
4. Slice devices: choose R_poly share ~60 %; size PMOS/NMOS for `R_on = 0.4·N·Z0` at the slow corner with gate at full rail, L = Lmin. Check Ron variation across the output swing (triode operation).
5. Pre-drivers: fan-out ≤ 3–4 per stage, equal delay for all tap groups (delay mismatch between taps = data-dependent jitter); rise/fall symmetric (asymmetry → common-mode noise and DCD).
6. Pad: C_pad budget → pole ≥ 1.5 × Nyquist or add a T-coil.
7. Supply: LDO for the driver supply sized for the data-dependent current (worst pattern with FFE), with decap for the edge currents; pre-driver supply separate from the output supply if possible.
8. Serializer final stage: check setup/hold of the last mux at the fast and slow corners ([references/verification/timing_bench.md](../verification/timing_bench.md)); clock duty cycle correction before the final mux.

## Device-by-device tuning

| Device | Mainly sets | W ↑ | Other move | Stop when |
|---|---|---|---|---|
| Slice pull-up / pull-down transistors (voltage-defined switches) | R_on share of the slice impedance; drain C on the pad; edge symmetry | R_on ↓ → impedance more linear vs output voltage and less PVT-dependent (R_poly must rise to keep N·Z0); pad C ↑; pre-driver load ↑ | P/N ratio: set for **equal R_on** at mid-swing, not equal W → symmetric rise/fall, low common-mode noise | R_on share 30–50 % at the slow corner; impedance within ±10 % across the output swing |
| Slice series resistor R_poly | the linear part of the impedance; ESD ballast | (width) EM margin ↑, C ↑ | larger share → better linearity, bigger transistors needed | meets EM at the DC + data current |
| Pre-driver chain | output edge rate (rise/fall), data-dependent jitter, dynamic power | faster edges at the output: more bandwidth, more overshoot/crosstalk/SSN; power ↑ | fan-out 2–3 last stage; skew P and N pre-drivers slightly to avoid crowbar current in the slice | output 20–80 % edge 0.25–0.35 UI at slow corner, no overshoot > 10 % at fast corner |
| Final mux (2:1 / 4:1) | clk→Q, residual ISI at the mux output node, clock load | faster, more clock load | reduce mux-node C; equalize the two data paths | mux output fully settles within 1 UI at the slow corner |
| Impedance calibration devices | range and step of the output impedance | finer/more range, more pad C | calibrate by enabling extra slices or by an analog gate voltage on a series device | covers process ±20 % with ≤ 5 % step |
| CML pair (CML driver) | switching completeness; pad C; feedthrough via Cgd | switches with less input swing; C_pad ↑; Cgd feedthrough ↑ | `√2·Vov ≤ 0.7 × pre-driver swing` | fully switched at the slow corner |
| CML tail source | swing = I·(Z0/2)·2; headroom at the low output level | Vdsat ↓ (headroom ↑), C at the tail node ↑ (CM bounce at 2× data rate) | long L for rout/CM rejection | saturated at `VDD − Vppd/2` minus margin |
| Driver-supply decap | supplies edge currents; with the LDO sets supply droop per pattern | droop ↓ | — | droop ≤ 1–2 % of the swing for the worst pattern |

**Tuning order**
1. Slice impedance split and device sizes at the slow corner; calibration range.
2. P/N balance (equal R_on, equal edge times) → common-mode noise.
3. Pre-driver sizing for the edge rate at slow and fast corners.
4. Pad C and T-coil; return loss.
5. FFE tap accuracy (levels), then jitter (DCD, DDJ) with PRBS.
6. Supply/decap with the worst FFE pattern.

**Recipes**
- Rise ≠ fall → common-mode noise and DCD: adjust the P/N width ratio of the slices first, then pre-driver skew.
- Return loss fails only when driving high (or low): R_on share of that device too large → widen that transistor and raise R_poly.
- Jitter grows with FFE enabled: tap paths have unequal delay or the supply droops with the FFE pattern → equalize pre-driver paths, add decap.
- More swing needed than the supply gives: not available in SST — use a higher driver supply (thick-oxide slices) or CML with inductive loads.
- Too much power at high rate: fewer, larger-R slices (lower FFE resolution) or quarter-rate 4:1 final mux to slow the pre-drivers.

## Testbench and measurements

Load: ideal 50 Ω per side to the termination voltage (or 100 Ω differential), then the reference channel S-parameters + RX termination and C_pad model.

| Metric | How |
|---|---|
| Output impedance vs code and vs output voltage | DC: force the pad voltage across the swing with the driver static high and static low, measure I → R = ΔV/ΔI; per calibration code, per corner |
| Return loss | `sp` with the driver in each static state |
| Swing, FFE levels | transient with a pattern containing long runs and alternations (e.g. 8 ones, 8 zeros, 1010…): measure V_peak (transition bit) and V_LF (settled run) → boost = 20·log(V_peak/V_LF) per preset; check each tap sign/position by single-tap presets |
| Rise/fall, DCD | 1010 clock pattern: 20–80 % times, crossing points, even/odd UI widths |
| Data-dependent jitter | PRBS into ideal load: eye width at the crossing; then through the channel |
| Common-mode noise | `(VT("/txp")+VT("/txn"))/2` ripple pp |
| Supply current vs pattern | average and peak IDD for all-ones, 1010, PRBS, each FFE preset → LDO spec |
| PAM4 linearity | four static levels → `serdes_calc.py rlm` |
| Mismatch | MC (classic spectre): impedance, level mismatch, DCD |

## Sanity ranges (bench bug if outside)

- SST swing (Vppd) into a matched load differs from VDD_drv by > 10 % → impedance not 50 Ω (calibration code) or load not matched.
- Measured boost ≠ `20·log(1/|Σc|)` by > 0.5 dB → wrong slice allocation or a tap with the wrong sign/delay.
- Enabling FFE increases the peak swing → taps are adding slices instead of re-assigning (peak must stay constant).

## Debug table

| Symptom | Check first | Knob | Cost |
|---|---|---|---|
| RX eye small despite FFE | LF amplitude after channel; RX noise | less FFE + more CTLE; higher swing | RX noise/linearity; power |
| Return loss fails | C_pad; impedance code | T-coil; fewer/smaller slices; R_poly share ↑ | area; drive |
| Edges too slow | pad pole; pre-driver fan-out | T-coil, pre-driver sizing | power |
| DCD / even-odd jitter | clock duty at the final mux; P/N strength | DCC loop; resize | calibration |
| Data-dependent jitter | tap-group delay mismatch; supply droop with pattern | equalize pre-driver paths; decap/LDO bandwidth | area |
| Impedance varies with output level | R_on share too large | R_poly share ↑ | device width, C_pad |
| PAM4 RLM low | MSB/LSB slice mismatch, compression at outer levels | unit-slice matching, supply headroom | area |

## Trade-offs

**Drive capability vs equalization amount:** peak swing is fixed by the supply and Z0, so every dB of FFE is a dB less low-frequency signal at the RX. Slice count vs pre-driver power vs resolution; R_poly share vs device size (C_pad, bandwidth); SST power vs CML supply-noise immunity.

## Worked example (28 Gb/s NRZ, SST, 1.0 Vppd)

`txdrv --type sst --vppd 1.0 --taps -0.075,0.75,-0.175 --slices 40 --cpad 350f --baud 28G` → static 5 mA, 5 mW; LF swing 500 mVppd, boost 6.0 dB; slices 3/30/7 (per-slice 2 kΩ: e.g. 1.2 kΩ poly + 0.8 kΩ device); pad pole 18.2 GHz = 1.30 × Nyquist → **below 1.5 ×: add a T-coil** or cut C_pad to ≤ 300 fF. If the channel has 20 dB loss at Nyquist and ~3 dB at low frequency, the RX sees ≈ 500 mV × 0.7 = 350 mVppd at LF and ≈ 100 mVppd at Nyquist before RX EQ.
