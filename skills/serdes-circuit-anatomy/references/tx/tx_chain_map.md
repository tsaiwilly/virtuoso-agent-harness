# TX chain map: one lane from parallel data to pads

Whole-TX view of a common half-rate CMOS SerDes transmitter (roughly 10–32 Gb/s): block order, supply domains, clock and control flow, and the coupling between blocks. Read this before a TX block card. Ratios are written as symbols; the rate-plan table lists common choices.

## Signal path

```
parallel words (B DAC bits x W bits, rate 1/W of the bit rate)
  -> input retime -> K:1 mux -> 2:1 stage(s)            (per DAC bit; rates 1/W -> K/W -> ... -> 1/2)
  -> [in each driver slice] final 2:1 mux -> pre-driver -> output switches -> series R
  -> pads
```

Optional cells, placed where each design needs them (positions and trade-offs in the serializer card): level shift into the serializer supply, thermometer decode of the MSBs, true/complement generation, mode or static-level control, half-cycle latches and delay cells at rate changes.

Symbols: W = word width, K = ratio of the one low-rate stage, W = K × 2^m with m 2:1 stages (the last of them is the final mux inside each slice), B = DAC bits of the segmented driver (3–6 typical), G = slice groups (B, or more when the MSBs are thermometer-coded).

| Step | Card |
|---|---|
| Input retime to the last 2:1 stage, optional cells | [references/tx/serializer_stages.md](serializer_stages.md) |
| Driver slices | [references/tx/sst_driver_slice.md](sst_driver_slice.md) |
| Mode control, idle hold, receiver detect, loopback | [references/tx/tx_output_auxiliaries.md](tx_output_auxiliaries.md) |

## Rate plan: common choices

| Word width W | Split (K, then 2:1 stages) | Divider for the low-rate stage | When it fits |
|---|---|---|---|
| 16 | 4:2:2 | /4 (two /2) | power-of-two clocking only; simplest reset alignment |
| 20 | 5:2:2, or 10:2 | /5 or /10 (odd or even counter) | 8b/10b-style word widths |
| 32 | 8:2:2, or 4:2:2:2 | /8 | 64b/66b or 128b/130b data through a gearbox |
| 40 | 10:2:2, or 5:2:2:2 | /10 or /5 | wide, slow parallel interface |

Rule: large ratios only at low rate (a shared mux node with K inputs is slow), 2:1 near full rate. **Quarter-rate alternative:** four quarter-rate clock phases and a 4:1 final mux in the slice; the clock runs at half the frequency but needs accurate quadrature (duty and I/Q correction), and the last 2:1 stage disappears.

## Clock path

```
low-swing differential half-rate clock on a shared line
  (the lane either taps the line high-impedance or terminates it: choose by line length and number of taps)
  -> clock receiver (CML, AC-coupled inverter or gm-TIA) -> CMOS clock
  -> rate select (full rate, divided rates for lower data rates)
  -> duty-cycle corrector (per phase)
  -> buffer tree (phases held complementary)
       -> serializer clock  -> /2 stages -> /K divider of the low-rate stage -> stage clocks
       -> final-mux clock   -> every driver slice
       -> synchroniser clock
duty sense (at the pads, or on a replica after the last buffer) -> comparator -> digital -> duty code
```

Alternatives: CML clock buffers all the way to the slices (more static power, less supply sensitivity); a local divider from a full-rate clock; analog duty correction set by an integrating loop. Card: [references/tx/tx_clock_path_dcc.md](tx_clock_path_dcc.md). Where this clock is made and how it is driven onto the line: [references/pll/pll_chain_map.md](../pll/pll_chain_map.md).

## Supply domains

Separate regulated domains for noisy and sensitive loads are common, typically clock versus data path; size each regulator for its own load. Finer or coarser splits are design choices, for example one shared lane regulator, a per-lane clock regulator, a separate serializer domain, or a driver on a fixed supply with only the termination trimmed.

| Domain | Made by | Feeds | Why separate |
|---|---|---|---|
| High supply (IO devices) | external | regulators, bias generator, current sources, common-mode buffers, detect comparators | — |
| Clock supply | regulator sized for the clock load | clock receiver, dividers, duty corrector, clock buffers | Data-dependent current must not modulate the clock (jitter). |
| Data-path supply (one domain, or split into serializer and driver) | regulator(s) sized for the load | serializer stages, final muxes, pre-drivers, driver | The driver supply sets the output swing and carries a data-dependent load; the serializer draws large switching current at sub-rates. |
| Core digital supply | external | control inputs only | Every control is level-shifted into its target domain. |

Regulator and capacitor array: [references/common/ldo_anatomy.md](../common/ldo_anatomy.md). Bias and level shifters: [references/common/bias_and_level_shift.md](../common/bias_and_level_shift.md).

## Where the performance is decided

| Performance | Decided mainly by | Second |
|---|---|---|
| Output swing | driver supply voltage (regulator trim) | ratio of driver resistance to line |
| Return loss | trim arrays + series R; pad capacitance of everything on the pad | off-state auxiliaries |
| Level spacing (FFE accuracy) | slice group matching and wiring resistance to the pads | per-bit delay match in the serializer |
| Random jitter | clock receiver and the slowed edge inside the duty corrector | clock supply noise |
| Even-odd (duty) jitter | duty corrector code; true/complement skew in the serializer | final-mux clock loading |
| Data-dependent jitter | mux node RC in the slice; pre-driver; driver supply ripple | coupling between the serializer and driver supplies |
| Word alignment | reset synchroniser and divider start order | — |
| Power | SST driver static current through the line, then clock buffers | regulator quiescent, leakers |

## Coupling between blocks

| If you change | These blocks must be re-checked | Reason |
|---|---|---|
| Number or size of driver slices | final-mux clock buffer, last flip-flop fan-out, driver regulator load and capacitor, pad capacitance | Each slice is a clock load, a data load and a pad load. |
| Driver supply voltage | swing, trim codes, mode-control timing, common-mode reference (often a divider of this supply) | Everything on this supply scales. |
| Clock buffer strength | clock regulator load, duty calibration result | Edge rates change the correction gain. |
| Data rate setting | duty calibration, serializer enable timing | Different divider path, different duty error. |
| Pad network (ESD, auxiliaries) | return loss, receiver-detect time constants, duty sense filter | All share the pads. |
| Bias current value | regulator loop, clock receiver gain, buffers, comparators | One generator feeds all. |

## Typical power-up order

1. High supply and core supply valid signals asserted (level shifters leave safe state).
2. Bias generator enabled; wait for its ready flag.
3. Regulators enabled; outputs settle.
4. Clock receiver and dividers enabled; reset released through the synchroniser.
5. Duty calibration with a clock pattern.
6. Serializer stages enabled from slow to fast; driver trim enable last.

Derive the order for your design from its enables and flags, and confirm it with a power-sequencing transient.
