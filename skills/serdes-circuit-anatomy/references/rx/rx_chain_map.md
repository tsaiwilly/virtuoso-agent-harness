# RX chain map: one lane from pads to parallel data

Whole-RX view of a common half-rate CMOS SerDes receiver lane (roughly 10–32 Gb/s): block order, supply domains, clock and control flow, and the coupling between blocks. Counts are written as symbols; the tables list the usual choices. Read this before an RX block card.

## Signal path

```
pads -> termination (trimmed units) -> AC coupling (on-chip or external) + common-mode bias
     -> optional input select (line or loopback)
     -> CTLE: one to three stages (options: low-frequency EQ, bandwidth extension)
     -> optional VGA (or gain control inside the CTLE or the summer)
     -> two DFE summers (even, odd): taps 2..N and offset added as currents
     -> half-rate slicers on each summer output: data, edge (CDR), error (adaptation)
          first tap: switched reference at the slicer, current into the summer, or speculative (unrolled)
     -> retimer (aligns decisions; feeds taps 2..N back to the summers)
     -> demultiplexer: two half-rate streams -> W-bit word (1:2 stages, one 1:K stage at low rate)
     -> level shift -> parallel words to the digital CDR and adaptation
```

| Step | Card |
|---|---|
| Termination, AC coupling, idle detector | [references/rx/rx_input_termination.md](rx_input_termination.md) |
| CTLE | [references/rx/ctle_anatomy.md](ctle_anatomy.md) |
| Summers and taps 2..N | [references/rx/dfe_summer_anatomy.md](dfe_summer_anatomy.md) |
| Slicers, first tap, reference DACs | [references/rx/slicer_first_tap_anatomy.md](slicer_first_tap_anatomy.md) |
| Sampling clock generation | [references/rx/phase_interpolator_anatomy.md](phase_interpolator_anatomy.md) |

The demultiplexer mirrors the TX serializer: 1:2 stages near the half rate, one 1:K stage at the low rate, the same cell types (transmission-gate flip-flops, clocked-inverter latches, quadrature divide-by-2, odd or even divide-by-K). See [references/tx/serializer_stages.md](../tx/serializer_stages.md) for those cells. Edge and error samples go through the same tree or are decimated (only some phases kept) to save power.

| Word width W | TX serializer | RX demultiplexer (per half-rate stream, 1:W/2) |
|---|---|---|
| 16 | 16:1 = 4:2:2 | 1:2, 1:4 (or 1:2, 1:2, 1:2) |
| 20 | 20:1 = 5:2:2 or 10:2 | 1:2, 1:5 |
| 32 | 32:1 = 8:2:2 | 1:2, 1:2, 1:4 |
| 40 | 40:1 = 10:2:2 | 1:2, 1:2, 1:5 |

## Architecture choices

| Choice | Common options | When each fits |
|---|---|---|
| Clocking | half-rate (I/Q clocks, two slicer parities); quarter-rate (four phases, four parities) | Quarter-rate relaxes slicer and summer speed at higher rates, at the cost of more clock phases, loads and skew to calibrate. |
| CTLE | source-degenerated stage with one of several loads (resistor, inductive or T-coil peaked, active inductor, TIA), a Cherry-Hooper or AC-coupled two-stage form; options such as low-frequency EQ or bandwidth extension | See the CTLE card. |
| First DFE tap | direct: switched reference at the slicer, or fast current feedback into the summer; speculative (loop-unrolled): two slicers at ±h1 per parity, select by the previous bit | Direct saves slicers and clock load; speculative removes the 1-UI feedback loop. |
| Remaining taps | taps 2..N with N typically 3–10; floating taps (selectable position) for reflections | N follows the channel's post-cursor length. |
| Summer | current-mode with resistive or TIA load; integrating (charge-domain) | See the summer card. |
| Slicer set | data + edge + error per parity; one roaming error slicer shared over phases | A baud-rate CDR (Mueller-Müller type) needs no edge slicers. |
| Sampling clock | phase interpolators driven by a digital CDR; a per-lane PLL or injection-locked oscillator | PI-based CDR suits a shared PLL; per-lane oscillators trade area for jitter tracking. |

## Clock path

```
low-swing differential half-rate clocks I and Q from the clock generator on a shared line
  (the lane either taps the line high-impedance or terminates it: choose by line length and number of taps)
  -> clock receivers (often the same circuit as the TX clock receiver)
  -> optional rate divider / selector (quadrature kept)
  -> phase interpolators: one for data and error, one for edge (or one PI plus a fixed 90° offset)
  -> clock buffers -> data and error slicers / edge slicers
  -> /2 stages and one /K divider -> demultiplexer clocks (word clock = half-rate clock / (W/2))
digital CDR -> phase codes -> interpolators
```

Clock receiver: [references/tx/tx_clock_path_dcc.md](../tx/tx_clock_path_dcc.md). Where the I and Q clocks are made: [references/pll/pll_chain_map.md](../pll/pll_chain_map.md).

## Supply domains

| Domain | Made by | Feeds |
|---|---|---|
| High supply (IO devices) | external | regulator inputs, bias generation, current DACs, reference buffers; current sources where a block uses supply-independent bias (P2) |
| Regulated lane supply or supplies | one or more regulators (or the core supply) | the analog chain, slicers, clock path, retimer, demultiplexer |
| Core digital supply | external | controls only (level-shifted) |

The usual rule is separate regulated domains for noisy and sensitive loads, typically the clock path apart from the data path. Common arrangements: one shared lane regulator with local decoupling; separate clock and data regulators; a small per-lane regulator for the clock only. Size each regulator for its own load. Bias style per block: from the regulated supply (simple) or from current sources on the high supply (supply-independent gain, needs headroom), pattern P2. Regulator: [references/common/ldo_anatomy.md](../common/ldo_anatomy.md). Bias: [references/common/bias_and_level_shift.md](../common/bias_and_level_shift.md). Patterns: [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md).

## Where the performance is decided

| Performance | Decided mainly by | Second |
|---|---|---|
| Input return loss | termination units and pad capacitance (ESD, T-coil if used) | AC-coupling capacitor plate |
| Noise (input-referred) | CTLE input pair and its tail | CTLE sink devices, summer pair |
| High-frequency boost | CTLE degeneration R and C codes; load bandwidth | bandwidth extension, if used |
| Mid-band (long tail) correction | low-frequency EQ, if used | later DFE taps |
| Linearity | CTLE degeneration and summer gain setting | TIA or load swing |
| First post-cursor cancellation | first-tap loop (timing-critical) | reference buffer impedance, or summer settling for a current-form first tap |
| Taps 2 to N | summer tap cells and their settling | retimer delay |
| Slicer sensitivity and offset | slicer input devices and integration or injection timing; offset references | summer gain |
| Sampling phase resolution and linearity | interpolator DAC and mixer-load bandwidth | clock receiver edge rate |
| Sampling jitter | clock receiver, interpolator buffer, clock supply | coupling from slicer kickback |
| Common-mode stability | summer common-mode loop; a matched sink for every current injected at a summing node (P3) | input common-mode buffer |

## Coupling between blocks

| If you change | These blocks must be re-checked | Reason |
|---|---|---|
| CTLE output common mode or swing | summer input pair headroom and linearity | DC-coupled. |
| Summer output common mode | slicer input device current, reference common mode, offset codes | Dynamic slicer inputs are DC-coupled; a tail-less input stage depends on common mode directly. |
| Summer gain setting | first-tap and level references (they are in volts at the summer output), adaptation | Reference-to-signal ratio changes. |
| Slicer input device size | summer load and bandwidth, kickback, reference line ripple | Several slicers hang on each summer output. |
| Number of slicers or their clock load | clock buffers, dummy loads, interpolator output buffer | Every phase must see equal load. |
| Reference DAC range | slicer reference-pair ratio | Tap gain = ratio × reference. |
| Bias current | every gm, every TIA, DAC full scales | One generator. |
| Common-mode reference voltage | summer loop target, reference DAC midpoint, slicer disabled-state gates | They must be the same voltage. |

## Calibration and adaptation hooks

| Hook | Circuit feature | Used for |
|---|---|---|
| Output short (squelch) on the linear stages | zero differential signal | offset calibration of each stage in turn |
| Offset trim at one or more points (CTLE, summers, slicers) | trim currents or reference pairs | offset removal |
| Error slicer with level reference | `±h0` reference pair | amplitude target for gain and tap adaptation |
| Edge slicers | second interpolator phase | CDR phase detection |
| Analog test multiplexer | bias and common-mode nodes, each through a series resistor | bring-up |
| Loopback input | near-end path from the TX | self-test without a channel |
