# Divider chain anatomy: current-mode first divider, CMOS conversion, programmable feedback divider, output divider

Device-level map of a common divider chain for the clock generator of a half-rate CMOS SerDes: every divider between the VCO and the phase detector, and between the VCO and the clock outputs. Counts and code widths are illustrative ranges. Timing and jitter budgets: `analog-design-methodology` (cards `pll.md`, `clocking_datapath_timing.md`).

## Role in the link

```
VCO (differential, at the bit rate)
  -> AC coupling -> first divide-by-2                 -> half rate, 4 phases (I, Q)
  -> AC coupling -> self-biased inverters (x4)        -> CMOS, 4 phases
       -> output divider (/1 or /2) -> 4 phases to the clock drivers
       -> one phase -> gate -> prescaler toggles -> n-stage 2/3 chain -> retiming flip-flop -> phase detector
                                   -> optional side divider -> slow clock for the digital side
```

Feedback ratio from the VCO: N = P × (2^n + code), with prescaler P = 2–8 (the first /2 included), n = 4–7 cells and code = 0 … 2^n − 1. Example: a 25 Gb/s lane with the VCO at 25 GHz and a 156.25 MHz reference needs N = 160 = 8 × (16 + 4): the first /2 plus two toggle stages (P = 8), four 2/3 cells, code 4. The step in VCO frequency is P × f_ref; a larger P eases the cell speed but coarsens the step.

**Common alternatives:**
- **First /2: CML latch pair (this card) or CMOS / TSPC divider.** CML is fastest and draws constant current but needs a CML-to-CMOS stage; a true-single-phase-clock or static CMOS /2 saves power and gives full swing but needs a large input swing and runs out of speed first. An injection-locked divider reaches the highest frequency over a narrow range.
- **Feedback: 2/3-cell chain (this card) or pulse swallow.** The chain is modular and every cell sees a lower rate; a pulse-swallow counter (dual-modulus prescaler P/P+1, program counter M, swallow counter S, N = P·M + S) has one fast cell and slower counters.
- **Retime or not.** A flip-flop that re-samples the chain output with a fast clock removes the jitter that the cells add; some designs omit it and accept that in-band noise.

## Devices and connections

### First divider (current mode, regulated supply)

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| Coupling capacitors (x2) | metal | tank node → clock-pair gate | — | Removes the VCO common mode. Part of the tank load. |
| Gate bias | a large resistor from each gate to a quiet common-mode voltage (for example I × R with a capacitor, pattern P11) | — | — | Sets the clock-pair gate voltage independent of the VCO. |
| Clock pair (per latch) | core NMOS, lowest-Vt flavour, Lmin | sources on the tail; drains = sources of the sampling and holding pairs | about half to equal the latch pairs | Steers the tail between sampling and holding. |
| Sampling pair | same type | gates = outputs of the other latch; drains = this latch's outputs | — | Tracks. |
| Holding pair | same type, cross-coupled on the outputs | — | often equal to the sampling pair | Regenerates. |
| Loads | poly resistors to the regulated supply | — | — | Swing = tail × R. |
| Tail (per latch) | core NMOS mirror with an enable; gate parked when off | — | — | Sets the swing (tail × R) and the speed. Its reference is a fixed or programmable bias current, or one that tracks the VCO current; choose by whether the swing should follow the oscillator. |
| Dummies | dummy devices on internal nodes so all four outputs see equal load | — | — | Pattern P16. |

The second latch takes the opposite clock phase and feeds back inverted: outputs are in quadrature.

### Current mode to CMOS conversion (one per phase pair)

| Stage | Devices | Function |
|---|---|---|
| Coupling | metal capacitor per phase | Removes the divider's output common mode (pattern P21). |
| First inverter | core, low-Vt flavour; feedback resistor (opened when disabled) | Self-biased at its threshold: the small swing is centred on the point of highest gain. |
| Common-mode link (optional) | resistive link between the two inverter inputs of a pair | Keeps the two bias points equal. |
| Chain | further inverter stages; small cross-coupled inverters between the two phases (pattern P9) | Full swing, phases held complementary. |
| Park | small devices that force each input to a defined level when disabled | Defined, complementary state when off. Keep their load equal on every phase (pattern P16). |

The phase that feeds the feedback divider gets an extra load; give the other three phases an identical dummy load (pattern P16).

### Feedback divider (regulated supply, CMOS)

| Stage | Devices | Function |
|---|---|---|
| Gate | NAND with enable | Stops the divider input when off. |
| Prescaler | toggle flip-flops (transmission-gate master-slave, inverted output to input), lowest-Vt flavour in the fastest stage | Divide by 2 per stage at the highest CMOS rates. |
| 2/3 cell (x n in series) | latches plus NAND gating | Divides by 2, or by 3 once per output cycle when its code bit is 1 and its modulus input is active. |
| Modulus chain | each cell's modulus output → modulus input of the cell before it; last cell's input tied active | Total = 2^n + code. Extension logic can widen the range downwards. |
| Output | last cell's output → retiming flip-flop (recommended) → clock gating and any level shift into the detector (see the PFD card) | The edge that the detector sees. Without retiming it carries the jitter of every cell in series. |
| Flip-flops | master-slave transmission-gate latches with asynchronous reset | Reset forces a known state; hold it while the divider is off so the count starts cleanly. |
| Digital-side clock (optional) | a side divider from a prescaler output, own enable | A slow clock for the digital side, outside the loop. |

### Output divider (/1 or /2, quadrature)

| Stage | Devices | Function |
|---|---|---|
| Input gates | tri-state inverter per phase, with park devices | Enable. |
| Divide-by-2 | ring of four clocked inverters with cross-coupled keeper inverters between opposite phases (pattern P9) and a reset device per node | Quadrature at half the input rate; reset defines the start quadrant. Cut its clock when the bypass is selected. |
| Selector | tri-state inverters per output | Bypass or divided. |
| Output | two inverter stages with cross-coupled inverters between complementary phases (pattern P9) | Four phases to the drivers. |
| Dummy loads | buffers on the phases that do not clock the divide-by-2 | Equal load on all four inputs. |

## Critical nodes

1. **Clock-pair gates of the first divider.** Amplitude and common mode decide whether the divider follows at the top frequency. The self-oscillation frequency of the divider should sit near the middle of the VCO range.
2. **First-divider outputs.** `R × C` here limits the maximum frequency; the four nodes must be loaded equally or I/Q is not 90°.
3. **Inputs of the self-biased inverters.** Small swing on a high-impedance bias: supply noise on the regulated supply becomes jitter here first.
4. **Output of the last 2/3 cell (or of the retiming flip-flop).** The edge that the phase detector sees.
5. **The four output phases.** Any unequal load after the selector is a quadrature error for every lane.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Tail current up | Larger swing, faster latch | More power; the self-oscillation frequency moves. If the tail tracks the VCO current, a VCO amplitude change moves it too. |
| Load resistor up | Larger divider swing | Lower maximum frequency; common mode drops. |
| Holding pair wider than the sampling pair | Stronger regeneration, wider low-frequency range | Higher self-oscillation amplitude, more capacitance, lower top frequency. |
| Coupling capacitor to the divider up | More clock drive | More tank load (see [references/pll/lc_vco_anatomy.md](lc_vco_anatomy.md)). |
| Feedback resistor of the self-biased inverter up | Lower corner of the AC coupling: cleaner at low rates | Slower start after enable; more sensitive to leakage. |
| Cross-coupled inverter size up | Better complementary alignment | Slower edges, more power; too large and it latches. |
| Feedback code changed | New ratio | The swallow timing of the first cells changes: check the fastest cell at the maximum input rate for every code. |
| Prescaler P up | Slower 2/3 cells | Coarser frequency step (P × f_ref); fewer cells for the same N. |
| Output divider switched between /1 and /2 | Output rate | Phase relation to the lanes restarts (the reset defines the start state); the divided path is longer, so the delay to the lanes changes. Keep the load on the CMOS phases the same in both settings. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Feedback code (n bits, 4–7) | code inputs of the 2/3 cells | 2^n to 2^(n+1) − 1 |
| Divider enable | input gate, flip-flop resets, first-divider bias, conversion cells | on / off; resets held while off |
| Open-loop control | clock gating at the detector input | no feedback edges at the detector in open loop |
| Output divider select, enable | selector, clock gates, resets | /1 or /2; outputs parked |
| Side divider enable and ratio | side chain | slow clock for the digital side |

## Build order for a new design

1. First divider with an ideal clock: find the self-oscillation frequency and the input sensitivity curve (minimum amplitude against frequency).
2. Add the coupling capacitors and bias network; drive from the real VCO; check at the highest and lowest band.
3. Self-biased inverter: DC bias point, then gain and duty of the CMOS output for the smallest divider swing.
4. Toggle flip-flop at the maximum rate, slow corner; then one 2/3 cell in both modes; then the chain for the lowest, highest and in-use codes.
5. Retiming flip-flop: setup and hold against the chain delay for every code.
6. Output divider: quadrature error and duty in both settings with equal loads; then with the real loads.
7. Jitter of the whole feedback path with `pss` + `pnoise` at the phase-detector input.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Loop locks to a wrong frequency | first divider or a toggle flip-flop miscounting at the top band | divider alone, input sensitivity |
| Divider output present with VCO off | first divider self-oscillating | transient with the VCO disabled |
| I/Q error of the lane clocks | unequal load on a phase, missing dummy | phase measurement at the selector output |
| Duty error after conversion | self-bias point not at the inverter threshold; coupling corner too high | DC of the inverter input, duty against rate |
| Wrong ratio for some codes only | modulus chain timing | chain simulation for those codes at the slow corner |
| In-band phase noise above the charge-pump estimate | jitter of the cell chain (output not retimed) | `pnoise` at the phase-detector input |

## Evidence level

- **Standard** (well established for this topology): CML /2 with sampling and holding pairs for quadrature; AC-coupled self-biased CMOS conversion; 2/3-cell chain with N = 2^n + code; dummy loads for equal phases; ring /2 with keepers for the output divider.
- **Inferred** (follows from the structure; confirm for your design): the ratio formula for your chain (trace the code bit order and the modulus tie-off); that keeper inverters make the ring static; whether the first-divider tail should track the VCO current.
- **Measure first** (depends on process, sizing and rate): input sensitivity of the first divider, maximum rate of each CMOS stage at the slow corner, quadrature and duty at the outputs, jitter added by the feedback chain.
