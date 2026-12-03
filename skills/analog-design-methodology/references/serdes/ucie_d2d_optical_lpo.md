# Block card: Chiplet D2D (UCIe / XSR) & Linear/Co-Packaged Optical (LPO / CPO)

Devices: **UCIe / Die-to-Die (`D2D`) Parallel Lane** (low-swing `VDDQ = 0.4–0.7 V` push-pull N-over-N or CMOS SST TX, forwarded differential clock lane + matched-delay clock tree + per-lane `PI / DCDL` deskew, `V_ref` / S2D receiver + capacitive/inductive **far-end crosstalk canceller `XTC`**, matched-delay dynamic clock gating); **`4:1` mux-driver (`100–224G` XSR/optical TX)**: a `4:1` mux merged into the output slices (SST or tailless CML) and driven by `1-UI` pulses, so only the pad node runs at full rate; optional pull-up current source to hold the output impedance, and a `T-coil`; **LPO / CPO Optical Front-End** (high-swing `1.5–4 Vppd` cascode / distributed / segmented `FFE` modulator driver for `SiPh MZM / MRM / TFLN`, and high-linearity shunt-feedback / Cherry-Hooper optical `TIA` with DC-photocurrent cancellation).

## When to use this topology

| Use it when | Choose something else when |
|---|---|
| In-package chiplet link (`UCIe 1.0–3.0` at `16–64 GT/s` NRZ, `HBM3/4`, `BoW`): `1–25 mm` silicon interposer/bridge or organic package where **`< 0.3–0.6 pJ/b`, `< 2 ns` latency, and `> 5–10 Tb/s/mm` shoreline density** dominate → **Single-Ended Forwarded-Clock D2D Link** | Off-package board/cable (`> 15 dB` loss, connectors, independent reference clocks) → differential CDR-based SerDes ([references/serdes/adc_dsp_receiver.md](adc_dsp_receiver.md)) |
| `112 – 224 Gb/s` PAM4 die-to-optical-engine (`XSR` `< 10 dB` loss) needing `< 1.2–2.2 pJ/b` without heavy `30-tap` DSP → **Differential XSR (`4:1` mux-driver TX + slice CTLE or 2–3 bit mini-ADC RX)** | `> 25 dB` copper backplane → full `6–7 bit` TI-ADC + DSP/MLSD ([references/serdes/adc_dsp_receiver.md](adc_dsp_receiver.md)) |
| `100G / 200G per lambda` pluggable or co-packaged optical link eliminating the `6–8 pJ/b` optical retimer DSP → **`LPO` (Linear Pluggable Optics) / `CPO` Linear Modulator Driver + Linear Optical TIA** | Long-haul coherent / high-dispersion fiber requiring chromatic-dispersion DSP → coherent ADC/DAC DSP |

## Typical specs and limits

| Metric | Typical | Comment |
|---|---|---|
| UCIe energy & latency | Adv. pkg (`<= 2 mm`): **`0.25 – 0.5 pJ/b`**; Std. pkg (`<= 25 mm`): **`0.5 – 1.0 pJ/b`**, `< 2 ns` | Raw BER **`<= 1e-15` to `1e-27`** (zero FEC latency, or ultra-light CRC/retry) |
| Forwarded-clock jitter tracking | Rejects PLL/supply jitter below `f_track = 1 / (2*pi * |dt_path|)` | **Keep clock-vs-data delay mismatch `|dt_path| <= 1–2 UI` (`< 30–60 ps`)** so correlated jitter up to `> 2 GHz` cancels. |
| Dense single-ended crosstalk (`FEXT`) | Raw `FEXT = -12 to -20 dB` (std pkg); after `XTC`: **`< -26 dB`** | Single-ended bump fields suffer Simultaneous Switching Noise (`SSN`) & capacitive/inductive `FEXT`. |
| `4:1` mux-driver (`100–224G`) | **Only 1 full-rate node (at the pad)**, `RLM >= 0.96` | A two-device stack (`1-UI` clock pulse + data) leaves no undriven intermediate node, so there is no pattern-dependent memory ISI |
| LPO / CPO Optical Driver & TIA | Driver: **`1.5 – 4.0 Vppd`**, **`THD <= -35 dB`**; TIA: `50–65 dBOhm`, **`THD <= -40 dB`** up to `1–2 mA_pp` | LPO has **NO optical DSP**: any compression or bandwidth droop in Driver/Modulator/TIA directly closes the host RX eye. |

## Key equations

- **Forwarded-Clock Correlated Jitter Transfer (`source-synchronous UCIe / HBM`):**
  When TX data and forwarded clock share the same TX PLL, phase error at the RX sampler due to TX jitter `phi_TX(f)` is **`Delta_phi(f) = phi_TX(f) * 2 * sin(pi * f * dt_skew)`** (`|= 0` at low frequency).
  *Trap:* if the RX puts a narrowband PLL in the forwarded clock path while data goes straight to the slicer, or adds `200 ps` (`6 UI`) of unmatched delay line on clock vs data, **`sin(pi * f * dt_skew)` hits `1` at `2.5 GHz`, converting benign `100 MHz – 2 GHz` supply jitter into catastrophic sampling error.** Match physical clock and data buffer trees.
- **Far-end crosstalk (`FEXT`) cancellation (`XTC` for dense UCIe / memory buses):**
  Capacitive/inductive mismatch coupling `(C_m * Z_0 - L_m / Z_0)` between adjacent single-ended traces produces a **derivative pulse `v_fext(t) = k_xt * d(v_agg)/dt`** right on data transitions. Differentiating the aggressor RX input through a programmable **high-pass cross-coupled capacitor bank `C_xtc`** into the victim RX summing node (`-s * C_xtc * R_load`) cancels `FEXT` without latency.
- **`4:1` mux-driver output impedance:**
  In a tailless / voltage-mode `4:1` mux-driver, pull-down FETs enter triode near `V_low`, dropping `R_out,down` below `50 Ohm`. Adding a **tunable pull-up current source `I_U` (isolated behind the pad T-coil)** lifts the output common mode `V_mid`, keeping `R_out = R_down || R_up,CS || R_term` flat within **`45–55 Ohm` across the entire `1 Vppd` PAM4 swing** without thin-oxide overvoltage stress.
- **Optical Modulator Driver & LPO Link Linearity:**
  - Mach-Zehnder (`MZM`) transfer is `sin(pi * V_drv / (2 * V_pi))` (`compressive` at high `V_drv / V_pi` -> pre-distort or keep swing `<= 0.55 * V_pi` for PAM4 `RLM >= 0.95`); Silicon Microring (`MRM`, `C_mrm ~ 25–50 fF`) needs a **thermal heater wavelength-locking loop** holding the optical Lorentzian slope point against self-heating.
  - Distributed / Segmented FFE Optical Driver: artificial LC transmission lines absorb large driver `C_gs` and `C_d` into a `50-Ohm` synthetic line (`f_cutoff = 1 / (pi * sqrt(L_unit * C_unit)) > 1.5 * f_baud`), enabling `3–4 Vppd` at `100 GBd`.

## Sizing procedure

1. **For UCIe / Forwarded-Clock Single-Ended Link (`16–64 GT/s`):**
   - Run `serdes_calc.py sevref` to choose termination (`VDDQ`-terminated, `VSS`-terminated, or unterminated for channels under `2 mm`) and optimal `V_ref`:
     ```text
     python <skill>/scripts/serdes_calc.py sevref --vddq 0.5 --ron 35 --rtt 50 --term vss --slew 10e12
     ```
   - Use **low `VDDQ` (`0.4–0.6 V`)** with **N-over-N SST driver** (regulated `VDDQ` <= `V_DD,core - V_THN`, or bootstrapped high-side NMOS gate: NMOS pull-up has `2.5x` smaller `C_pad` per Ohm than PMOS, slashing pad cap & pre-driver clock power).
   - Build a **replica forwarded-clock receiver identical to the data S2D front-end** so supply-induced delay shift (`PSIJ`) cancels between strobe and all `16–64` data lanes in the cluster; use per-lane `5–6 bit` `DCDL` (`+-0.25 UI` range) for static trace deskew + periodic runtime temperature retraining (`UCIe 3.0`).
   - On standard organic package (`10–25 mm`), add nearest-neighbor `+-C_xtc` (`5–30 fF` programmable bank) between adjacent RX inputs (`lane k-1` and `lane k+1` into `lane k`).
2. **For a `100–224G` `4:1` mux-driver (`XSR` / host-to-LPO TX):**
   - **Never use a triple-stacked NMOS `4:1` MUX (`clk1 + clk2 + data` in series)** above `50 GBd`: internal stack capacitances retain previous-bit charge (`memory DDJ`) and `3*R_on` kills bandwidth.
   - Use **NOR/NAND `1-UI` (`25 %` duty) pulse generators** driving a **two-device stack (`1-UI clk + data`) `4:1` mux-driver** directly at the pad, segmented into `32–64` unit DAC/FFE slices (`5–8` FFE taps, `1/8`-rate retimed data), with a **bridged T-coil** (`serdes_calc.py tcoil`) isolating pad + ESD (`300–450 fF`).
3. **For Linear Optical (`LPO` / `CPO`) TIA & Driver:**
   - Optical TIA: size input FET (`C_gs1 ~= 0.4 * C_pd`, `C_pd = 30–70 fF` for `50–100 GHz` Ge/III-V PD) using `analog_calc.py nodal --mode tia` + shunt/series inductive peaking + **automatic gain control (`AGC` variable shunt FET + DC photocurrent sink `0.1–3 mA`)** so `THD <= -40 dB` across `-12 to +2 dBm` optical input power.
   - High-swing Driver (swing above `2 x V_max` of the thin-oxide CMOS/FinFET devices): use **cascode stacked FETs with dynamically biased cascode gates** (a capacitive divider splits the output swing equally so every stacked `V_DS` and `V_GD` stays `<= V_max`) so no junction ever exceeds the foundry `V_max`.

## Device-by-device tuning

| Block / Element | Role | Larger / More | Side effect / other move | Stop when |
|---|---|---|---|---|
| N-over-N TX pull-up/down (`UCIe`) | `R_on = 35–50 Ohm`, `VDDQ` power `∝ C*VDDQ^2` | tighter `R_on` match | `C_pad` & pre-driver clock load ↑ | `0.25–0.5 pJ/b` with `S11 <= -12 dB` |
| Clock-vs-Data path delay match `|dt_path|` | correlated jitter rejection BW `1/(2*pi*|dt|)` | **smaller `|dt_path|` rejects jitter to higher `f`.** | add matched dummy loads/gates in clock/data path so both have **identical `FO4` count & supply domain.** | `|dt_path| <= 1.0 UI` across PVT |
| `C_xtc` (`FEXT` canceller cap bank) | cancels derivative `FEXT` from `lane k+-1` | cancels stronger package coupling | over-cancellation inverts crosstalk sign & loads `RX` input slightly | eye width/height maximized with orthogonal PRBS on neighbors |
| `1-UI` pulse generator (`4:1` mux-driver TX) | `25 %` non-overlapping MUX window | wider pulse → higher output swing | **pulse `> 1.0 UI` overlaps adjacent phase → direct inter-phase short & huge ISI.** | pulse width `= 0.95–1.00 UI` calibrated by `QEC/PW` loop |
| Cascode gate cap divider (high-swing LPO driver) | equalizes `V_DS1 == V_DS2` during `2–3 V` swing | safer oxide reliability across swing | wrong ratio puts `70 %` of `V_out` across one transistor (`breakdown / HCI degradation!`) | `max(|V_GS|, |V_GD|, |V_DS|) <= 1.05 * VDD_nom` in transient. |
| Optical TIA `AGC` shunt & `I_dc` loop | prevents PAM4 `RLM` compression at high OMA | extends overload to `+3 dBm` | `AGC` shunt changes TIA input impedance (`moves feedback pole -> compensate C_f simultaneously!`) | `RLM >= 0.95` & `THD <= -38 dB` from `OMA_min` to `OMA_max`. |

**Tuning order**
1. Pad/bump + ESD + T-coil (`serdes_calc.py tcoil --c 350f --r 50`): verify `S11 / Sdd11` return-loss mask first.
2. UCIe: verify single-ended `V_ref` noise/coupling, simultaneous switching noise (`SSN`: fire **`15` aggressors `1->0` while `1` victim holds `1` or transitions**, including package power/ground inductance `L_pkg`), `XTC` code sweep, and clock-to-data correlated supply-noise injection (`10 MHz – 1 GHz` sine on `VDD`).
3. `4:1` mux-driver TX / LPO driver: verify `R_out(V_out)` linearity across full swing (`pull-up I_U` on), `4`-phase `EOJ` (`< 0.01 UI`), PAM4 `RLM >= 0.96`, and stacked-cascode `V_DS/V_GD` reliability waveforms.

**Recipes**
- **UCIe single-lane bench has `0.7 UI` eye, then 16-lane bundle collapses to `0.25 UI`:** **Simultaneous Switching Noise (`SSN` / ground bounce `L_gnd * N * dI/dt`) + `FEXT`**. Add on-die `VDDQ` metal-insulator-metal decap right under the bump array, stagger lane clock phases slightly across sub-clusters, use **data-bus inversion (`DBI`) / balanced coding**, and enable `C_xtc`.
- **LPO optical link has big outer PAM4 eyes and a squashed top eye (`RLM = 0.82`):** optical `MZM` `sin()` compression OR VCSEL/MRM thermal/Lorentzian nonlinearity + TIA input saturation. Pre-skew TX PAM4 inner levels (`asymmetric level DAC` in host/driver) and engage TIA linear `AGC`.
- **`4:1` mux-driver TX eye alternates height every `4` symbols:** `1` of the `4` `1-UI` pulse phases is narrower (`width mismatch` from `QEC` error in `CK_I & CK_Q` AND gate). Run `DCC` + `QEC` before enabling `4:1` data.

## Testbench and measurements

Bench A — **Multi-lane `.s4p` / `.s16p` Crosstalk + Package PDN `SSN` Bench (UCIe) / Electro-Optical Linear Cascade Bench (LPO):**
| Metric | How |
|---|---|
| `SSN` + `FEXT` stressed eye (`UCIe`) | `1` victim + `>= 4` neighbor lanes through multi-port package model + `L_vddq / L_vss` bump inductance, asynchronous/worst-case aligned PRBS. |
| Correlated jitter rejection (`UCIe`) | Inject `50 mVpp` supply sine (`1 MHz .. 2 GHz`) on shared `VDD`: measure RX sampling margin vs frequency. |
| `RLM`, `THD`, & Oxide Stress (`LPO / 4:1 TX`) | `4`-level static & dynamic pattern (`serdes_calc.py rlm`), two-tone `THD`, and transient max `|V_GD|, |V_DS|` check across every stacked FET. |
| Energy efficiency (`pJ/b`) | `(P_TX + P_RX + P_clk_lane / N_lanes + P_cal) / (N_lanes * Data_Rate)` — include clock lane amortized over cluster. |

## Sanity ranges

- Simulating UCIe / HBM single-ended links with ideal `0-H` ground and `0` neighbor lanes → **misses `70 %` of the real eye closure (`SSN` + `FEXT` + `V_ref` bounce)**.
- Modeling an optical photodiode in an LPO TIA bench as a pure ideal current source without `C_pd` (`35–60 fF`), bondwire/flip-chip `L_interconnect`, and DC average photocurrent (`I_avg = I_pp / 2` in unipolar IM/DD) → **completely wrong TIA stability, DC operating point, and overload behavior**.

## Debug table

| Symptom | Check first | Knob (one at a time) | Cost |
|---|---|---|---|
| Victim eye closes ONLY when neighbors toggle simultaneously | `FEXT` (`derivative glitch at edge`) vs `SSN` (`rail bounce`) | `FEXT`: step `C_xtc`; `SSN`: add local `VDDQ` decap & raise `R_poly` share | Small cap area |
| Forwarded-clock link fails `100 MHz` supply ripple | Unmatched delay or different supply between clock & data buffers. | Equalize `FO4` buffer stages & share regulated supply between strobe & data | Layout discipline |
| `4:1` mux-driver TX fails `Sdd22` return loss on `-1` level only | Pull-down NMOS entering deep triode at `V_low` | Enable pull-up current source `I_U` (`lifts V_mid`) & adjust `R_lin` split | Few `mW` |
| Optical TIA clips on `+1 dBm` optical input (`unipolar I_pd > 0!`) | Average DC photocurrent `I_avg` railing TIA output. | Enable low-frequency DC-current-cancellation sink loop (`f_hp ~ 50 kHz`) | `1` slow servo op-amp |

## Trade-offs

UCIe gives **about an order of magnitude better `pJ/b` and latency than long-reach SerDes** by trading single-pair copper reach for fine-pitch parallel wires, **shifting the analog challenge from `35-dB` ISI equalization to `SSN`, `FEXT`, and `< 1 UI` clock-data delay matching**. `LPO` saves `~50 %` module power by deleting the optical DSP, **at the cost of strict end-to-end analog linearity (`THD <= -38 dB`) across host TX, driver, modulator, and TIA**.

## Worked example

**Target:** `32 GT/s` (`UI = 31.25 ps`) UCIe single-ended lane (`VDDQ = 0.50 V`, `VSS`-terminated `R_TT = 50 Ohm`, N-over-N TX `R_on = 35 Ohm`, pad+ESD `C_pad = 220 fF`, edge slew `10 V/ns`).
1. **Levels & `V_ref`:** run `python <skill>/scripts/serdes_calc.py sevref --vddq 0.5 --ron 35 --rtt 50 --term vss --slew 10e12`:
   - `V_high = 294.1 mV`, `V_low = 0.0 V` (`swing = 294 mV`), optimal **`V_ref = 147.1 mV` (`0.294 * VDDQ` → selects PMOS / low-VT input S2D stage)**, `V_ref` timing sensitivity `= 0.10 ps / mV`.
2. **Pad T-coil:** run `python <skill>/scripts/serdes_calc.py tcoil --c 220f --r 50 --f 16e9`:
   - Without T-coil: `-3 dB` pole is `14.5 GHz` (`< 16 GHz` Nyquist) and `S11 = -5.7 dB` (**fails** `-10 dB` return-loss mask).
   - Bridged T-coil (`L_1 = L_2 = 247 pH`, `k = 0.40`, `C_B = 22 fF`) extends `-3 dB` bandwidth `2.72x` to **`39.3 GHz`** with flat group delay.
