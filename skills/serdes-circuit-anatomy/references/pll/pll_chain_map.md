# Clock generator chain map: reference clock in, four half-rate phases out to the lanes

Whole view of a common LC-PLL clock generator for a half-rate CMOS SerDes (one per group of lanes): loop order, supply domains, bias distribution, start sequence, and the coupling between blocks. Counts and code widths are illustrative ranges, not one design. Read this before a card in `references/pll/`. Loop equations and budgets: `analog-design-methodology` (card `pll.md`, tool `serdes_calc.py pll`).

## Loop path

```
reference clock pin                                  feedback clock
  -> input buffer                                      (divider domain)
  -> level shift, if the detector supply differs       -> matched level shift
  -> phase-frequency detector  <-------------------------------------------+
  -> charge pump (current set by a code)                                   |
  -> loop filter (C_p in parallel with R_s + C_s) = control voltage        |
  -> varactor of the LC VCO (at the bit rate when a /2 makes I and Q)      |
  -> AC coupling -> first divide-by-2 (half rate, I and Q)                 |
  -> AC coupling -> CMOS conversion (4 phases)                             |
        one phase -> prescaler /P -> 2/3-cell chain -> retiming flip-flop -+
                     optional side divider -> slow clock for the digital side
```

Feedback ratio N = f_VCO / f_ref = P × (2^n + code), with P = 2–8 (the first /2 included) and n = 4–7 cells; a pulse-swallow counter (N = P·M + S) is the main alternative. Details and a worked example: [references/pll/pll_dividers_anatomy.md](pll_dividers_anatomy.md). The control voltage usually reaches the varactor with no buffer. Stop the clocks into the detector in open loop, and keep the two clock paths matched (gates and level shifts alike): a delay difference between them is a static phase offset.

Quadrature alternatives: a VCO at the bit rate followed by a /2 (this map); a quadrature VCO at the half rate; a half-rate VCO with a polyphase filter or a delay line for Q. Quarter-rate lanes need eight phases (a /4, or a /2 of each quadrature phase).

**Loop polarity: trace it, never assume it.** Follow each clock to its detector input, then which input sets "up", which current "up" connects to the filter, and the sign of K_VCO. Positive K_VCO: a late feedback edge must give "up". Negative K_VCO (frequency falls as the control voltage rises): an early feedback edge must give "up". Pin names on an instance can be swapped in the parent; see the reading-mistakes table in [references/method/reading_a_reference_netlist.md](../method/reading_a_reference_netlist.md).

| Step | Card |
|---|---|
| Detector, charge pump | [references/pll/pfd_charge_pump_anatomy.md](pfd_charge_pump_anatomy.md) |
| Filter, open-loop preset | [references/pll/loop_filter_anatomy.md](loop_filter_anatomy.md) |
| Oscillator, bank, varactor, amplitude detector | [references/pll/lc_vco_anatomy.md](lc_vco_anatomy.md) |
| All dividers | [references/pll/pll_dividers_anatomy.md](pll_dividers_anatomy.md) |

## Output path

```
4 CMOS phases (half rate)
  -> optional output divider (/1 or /2: rate select)
  -> one clock driver block per lane group -> line -> lanes (each lane taps or terminates the line)
```

Card: [references/pll/clock_distribution_driver.md](clock_distribution_driver.md). Lane side: [references/tx/tx_clock_path_dcc.md](../tx/tx_clock_path_dcc.md), [references/rx/rx_chain_map.md](../rx/rx_chain_map.md).

## Start sequence

The start order can be kept by the digital side (independent enable pins, ready flags polled) or by an on-chip sequencer (flags gate the next enable). Both must follow the dependencies: bandgap → currents → regulators → PLL.

| Step | State | What is active |
|---|---|---|
| 1 | High supply present | Supply monitor runs; flags false; every flag-gated level shifter in its safe state. |
| 2 | Both supply flags true | Controls pass. Reference enabled → ready flag. Master current generator enabled → ready flag. |
| 3 | Regulators on | Divider and driver supplies. |
| 4 | VCO on, track off = **open loop** | Charge pump off; detector clocks stopped; filter held at the preset voltage; the band code is stepped while a divided clock is counted against the reference; the amplitude flag, if used, is read. |
| 5 | Track on | Preset released, charge pump on, loop locks. |
| 6 | Output divider and clock drivers on | Lanes receive the clock. |

### Enable rules

The assignment of enables to blocks is a design choice; these rules hold for any assignment:
- **Every control that crosses a supply domain has a safe state** while the other supply is not valid: a flag-gated level shifter (pattern P13), or its block held in reset. Decide what each shifted control means in that state.
- **Every derived enable gets a truth table**, with a safe meaning for every state (an open-loop signal decoded from other enables is the usual example; see the loop filter card).
- **VCO off means a defined filter**: the control voltage is discharged, and the preset and the pump are off so nothing drives against the discharge.
- **Open loop means no detector edges**: the clocks into the detector are stopped and the pump is off while the band is chosen.
- **A disabled driver is high impedance**, so other drivers on the same line still work.

Cards: [references/common/power_on_reset_anatomy.md](../common/power_on_reset_anatomy.md), [references/common/bandgap_master_bias_anatomy.md](../common/bandgap_master_bias_anatomy.md).

## Supply domains

| Domain | Made by | Typical feeds |
|---|---|---|
| High supply (IO devices) | external | regulator inputs, reference, master current generator, supply monitor; bias mirrors; detector, charge pump and loop filter when they use this supply (the other choice is the core supply); current sources where a block uses supply-independent bias (P2) |
| Regulated clock supply or supplies | one or more regulators | dividers, CMOS conversion, band-switch buffers, clock drivers |
| Core digital supply | external | control inputs; every crossing into another domain goes through a level shifter with a defined safe state |

The usual rule is separate regulated domains for noisy and sensitive loads. Common arrangements: one PLL regulator for everything clocked; a separate regulator for the line drivers (they draw the line current at the clock rate); a dedicated low-noise regulator for the oscillator. Two ways to supply the oscillator core: **current-fed** through a current source (supply rejection = that of the source, pattern P2), or **voltage-fed** from a low-noise regulator (amplitude set by voltage; the regulator's noise reaches the tank). Regulators: [references/common/ldo_anatomy.md](../common/ldo_anatomy.md).

## Bias distribution

One master current generator, one output per consumer (outputs in integer multiples of a unit current): no shared bias wire between consumers. Typical consumers: the VCO bias chain (usually the largest share); the charge-pump unit (a simple multiple of the reference current, so loop gain follows the reference trim); amplifiers, ladders and buffers in the loop; the regulators; one output per TX and RX lane group; test buffers. Currents that should track the VCO amplitude (detector, divider) can be taken from the VCO bias chain or from the master generator; choose per block.

Filter each mirror gate line locally (RC). Bring bias lines to the test multiplexer through series resistors so that a probe does not load them. Output list and sizing: [references/common/bandgap_master_bias_anatomy.md](../common/bandgap_master_bias_anatomy.md).

## Where the performance is decided

| Performance | Decided mainly by | Second |
|---|---|---|
| Out-of-band jitter | VCO phase noise: tank Q, core current, noise on mirror gates and varactor bias | first-divider and conversion noise |
| In-band jitter | charge-pump current noise × overlap time; reference path and its level shifter | feedback divider chain (unless retimed) |
| Reference spur | charge error per cycle: up / down match, dummy-node tracking, filter leakage | reset delay setting |
| Lock range | band overlap; preset voltage against charge-pump and varactor range | varactor bias level |
| Loop bandwidth and peaking | charge-pump code × resistor select × varactor gain at the lock voltage | MOS capacitor voltage dependence |
| I/Q accuracy at the lanes | load symmetry of the first divider and of the output divider; line and tap loads | cross-coupled inverters |
| Supply-induced jitter | driver supply ripple; regulator noise at the self-biased inverters | supply noise through the VCO bias or feed |

## Coupling between blocks

| If you change | Then re-check |
|---|---|
| VCO core current | amplitude and flag threshold, first-divider drive, voltage on the core's feed node |
| First-divider coupling capacitors | tank frequency and range |
| Charge-pump current code | filter resistor select (damping), replica match |
| Filter capacitor type or size | leakage → static phase offset; lock time |
| Preset voltage | chosen band, lock voltage, charge-pump match there |
| Feedback code | reference spur position relative to the loop bandwidth; cell-chain timing |
| Output divider setting | lane clock rate and every lane's duty loop; path delay (the divided path is longer). Keep the load on the CMOS phases the same in both settings |
| Driver unit count or supply | line swing at each lane's receiver; lane receiver bias point |
| Reference trim | **every** current on the chip, the regulator outputs, the charge-pump current |

## Test access

An analog test multiplexer selects one node at a time (buffered reference, regulated supplies, VCO bias lines, control voltage, supply flags, the monitor's thresholds) and a unity-gain buffer drives the pad. Put a series resistor in front of every source so the probe does not load the node, and make sure an unselected path neither leaks nor couples into a sensitive node such as the control voltage.

## Evidence level

- **Standard** (well established for this architecture): charge-pump PLL with a passive filter and an LC VCO; /2 for quadrature; open-loop band selection before the loop closes; one bias output per consumer; separate regulated domains for noisy and sensitive loads; test paths isolated by series resistors.
- **Inferred** (follows from the structure; confirm for your design): your enable assignment and the start order above; which term dominates each performance row; the coupling list.
- **Measure first** (depends on process, sizing and rate): loop polarity and lock, K_VCO and band overlap, every entry of "Where the performance is decided", supply-induced jitter, closed-loop behaviour.
