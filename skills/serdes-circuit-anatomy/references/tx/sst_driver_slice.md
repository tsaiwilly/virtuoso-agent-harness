# TX driver anatomy: sliced voltage-mode (SST) driver with a final 2:1 mux in every slice

Device-level map of a common segmented SST driver topology for a half-rate CMOS SerDes transmitter. Equations (swing, FFE weights, return loss): `analog-design-methodology` (card `tx_ffe_driver.md`).

## Role in the link

Takes two half-rate data streams per slice group, multiplexes them to full rate with the half-rate clock, and drives the 100 Ω differential line with a trimmed 50 Ω per side. The driver is a **DAC**: the FFE is computed in the digital domain and arrives as a multi-bit code per bit time.

**Common alternatives:**
- **Fully thermometer-coded slices**: all slices equal, each assigned to an FFE tap by a selection matrix; flexible tap allocation, but more slices, clock loads and decode logic.
- **Analog FFE by slice allocation**: each slice group is driven by a delayed copy of the data with its own sign; no digital FIR, tap weights set by how many slices each tap gets.
- **CML driver**: current steering into resistive loads; easier swing control and better supply rejection, about 4× the power of SST for the same swing.

## Devices and connections

**Slice organisation (all line outputs tied to the same two pads):**

| Group | Weight (units) | Driven by | Function |
|---|---|---|---|
| LSB groups | 1, 2, 4, … (binary) | binary DAC bits | Binary weights. |
| MSB groups | equal groups of 2^k units | thermometer-decoded MSBs | Thermometer coding: smaller worst-case glitch and timing error. |

N_total = total active weight (12–32 units typical). Each unit is designed for N_total × 50 Ω per side so that all units in parallel give 50 Ω.

**Inside one slice, from data to pad:**

| Stage | Device | Connection | Relative size | Function |
|---|---|---|---|---|
| Local clock inverters (×2) | core, lowest-Vt flavour, Lmin | half-rate clock and complement → local `ck`, `ckb` | small: a local buffer | Sharpen and isolate the clock per slice. |
| Final 2:1 mux (×2: true and complement path) | two transmission gates: even data on `ck`, odd data on `ckb`; outputs joined | → mux node | sized for mux-node RC < UI/10 | Makes full-rate data. Purely passive: the mux node is driven by the previous flip-flop through the gate. |
| Pre-driver (×2) | inverter | mux node → SST gates | fan-out 2–3 into the SST gates | Restores edges; sets the output rise time. |
| SST inverters (×2) | PMOS + NMOS, Lmin; one driven by data, one by complement | drains → series resistor → pad | largest devices of the slice; PMOS widened only enough to equalise pull-up and pull-down resistance (process-dependent) | Switches. |
| Series resistor (×2) | poly | inverter output → pad | — | The linear part of the 50 Ω. |
| Pull-up trim array | PMOS units, binary-weighted (4–6 bits), gates = P code | supply → pull-up rail `V_PU` = **shared source node of both PMOS switches** | unit = a fraction of one switch | Trims pull-up resistance. Shared by both halves (pattern P10). |
| Pull-down trim array | NMOS units, binary-weighted (4–6 bits), gates = N code | pull-down rail `V_PD` = shared source node of both NMOS switches → ground | unit = a fraction of one switch | Trims pull-down resistance. |

**Common options:**
- **Impedance trim**: binary arrays on the shared switch sources (this table, pattern P10); parallel trim legs switched on or off per side in each slice; or the switch resistance set by a regulated pre-driver or driver supply.
- **Final mux form**: transmission gates (this table), clocked inverters, or a mux merged into the pre-driver as clock-gated logic.
- **Segmentation**: finer thermometer groups give smaller glitches and switching steps, at the cost of more decode, routing and clock load.
- **Fractional LSB slice**: if used, it can scale the whole slice or only its output stage. Check its edge timing and its clock load against the full slices.
- **Dummy clock loads** (pattern P16): where a clock branch drives fewer slices than the others, so every branch sees the same load.

**Trim code path:** P and N trim codes, gated by enable, buffered through a tapered chain to the array gates. Enable low turns every trim device off: the driver output is high impedance.

## Critical nodes

1. **Mux node.** Driven only through a transmission gate: its RC and the clock edge define data-dependent jitter. Annotated wire C here is the first thing to minimise.
2. **Pre-driver output (SST gates).** Rise time here sets the output edge rate and the crowbar current.
3. **`V_PU`, `V_PD`.** Carry the full slice current continuously. They should not move when data switches: they are the virtual supplies of the switches.
4. **Pads.** All slices, ESD, the common-mode switches, receiver-detect comparators and any loopback tap load them: return loss.
5. **Half-rate clock inputs of all slices.** Every slice mux (and any dummy load) is a clock load: together they set the clock buffer and its duty cycle (see [references/tx/tx_clock_path_dcc.md](tx_clock_path_dcc.md)).

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Trim code up (more units on) | Lower output resistance | None on timing: the arrays are static. Pull-up and pull-down trims are independent: unequal values shift the output common mode. |
| Series resistor larger share of 50 Ω | Better linearity, less PVT variation | Switches and arrays must be wider (lower resistance): more pre-driver load and more pad capacitance. |
| SST switch wider | Lower switch resistance | Pre-driver must grow; more crowbar current; more gate-drain feedthrough to the pad. |
| Pre-driver stronger | Faster output edge | More supply noise; overshoot on short channels. |
| Mux gate wider | Lower mux RC | More load on the half-rate clock and on the previous flip-flop. |
| Clock duty error | Even and odd bits get different widths | Shows as even-odd jitter at the pad: corrected by the duty-cycle loop. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| DAC code per bit time (from the serializer) | which groups drive 1 or 0 | output level = FFE |
| P trim, N trim (4–6 b each) + enable | arrays | termination value; enable low = high-Z |
| Slice mode (from the mode control, see [references/tx/tx_output_auxiliaries.md](tx_output_auxiliaries.md)) | data, static high, static low per group | idle, common-mode and detect states |

## Build order for a new design

1. Choose N_total from FFE resolution: N units give N + 1 levels per polarity.
2. Split N_total × 50 Ω into series resistor, switch and trim array. A common start: about 60 % resistor, 15 % switch, 25 % array at mid code.
3. Size the array so that mid code is nominal and the full range covers ±20–30 %.
4. Put both PMOS sources on one node and both NMOS sources on one node (pattern P10); check DC resistance for pull-up and pull-down separately with the pad at mid-supply.
5. Size the pre-driver for fan-out 2 to 3; then the mux gate for an RC below 1/10 UI.
6. Add wire capacitance estimates on the mux node, pre-driver output and pad (pattern P15).
7. Transient with all units: eye, rise time, even-odd jitter, supply current ripple.
8. Add the optional cells you chose (Common options, and any loopback tap from [references/tx/tx_output_auxiliaries.md](tx_output_auxiliaries.md)); re-check clock load balance.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Output common mode not at half supply | pull-up and pull-down resistance unequal | DC, pad forced to mid-supply, both codes swept |
| Even-odd jitter | clock duty error or unequal mux gates | 0101 pattern, measure alternate widths |
| Levels not evenly spaced | group sizes or wiring resistance to the pads unequal | DC sweep of the DAC code |
| Return loss fails only at high frequency | pad capacitance | S11 or AC |
| Supply ripple at the bit rate | `V_PU`/`V_PD` moving: array too resistive vs. decoupling | transient on `V_PU`, `V_PD` |

## Evidence level

- **Standard** (well established for this topology): segmented SST slices with binary LSBs and thermometer MSBs, a final 2:1 TG mux per slice, series resistor + switch + trim per side, enable-gated trim for high-Z; trim arrays shared on the switch sources (pattern P10) as one common trim form.
- **Inferred** (follows from the structure; confirm for your design): which trim form suits the process; the 60/15/25 split is a starting point only (resistor values need the process sheet resistance).
- **Measure first** (depends on process, sizing and rate): resistance per code, swing, eye, return loss; level spacing over the DAC code, edge timing of every slice group, clock load balance.
