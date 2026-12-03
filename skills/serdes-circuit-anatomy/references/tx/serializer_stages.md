# Serializer anatomy: W:1 as one low-rate K:1 stage plus 2:1 stages, one path per DAC bit

Device-level map of a common CMOS serializer topology for a half-rate SerDes transmitter. Symbols and common rate plans: [references/tx/tx_chain_map.md](tx_chain_map.md). Timing budget method: `analog-design-methodology` (card `clocking_datapath_timing.md`).

## Role in the link

Converts parallel words at 1/W of the bit rate into the two half-rate streams that the final mux of each driver slice selects. When the driver is a B-bit segmented DAC, there are **B identical serializer paths side by side** (one per DAC bit, or one per slice group when the MSBs are decoded to thermometer groups before serialization).

**Common alternatives:**
- **All-2:1 tree** (W a power of two): every stage is the same 2:1 cell and every divider a /2; simplest timing and reset, more stages and clock buffers.
- **CML final stage**: a current-mode 2:1 (or 4:1) mux before a CML or SST driver at the highest rates; less supply-sensitive, more static power.
- **Quarter-rate final 4:1**: four clock phases select four quarter-rate streams in the slice; lower clock frequency, needs accurate quadrature.

## Devices and connections

**Mandatory skeleton** (W = K × 2^m; rates relative to the bit rate). Every serializer of this kind has these stages in this order; the cell form of each stage is a design choice.

| Stage | Rate | Job | Common cell forms (pick one) |
|---|---|---|---|
| Input retime | 1/W | Capture the word on the serializer's own clock; defined state when disabled | flip-flops, or a pair of latches on two phases of the /K clock |
| K:1 mux (one per output stream) | 1/W → K/W | Select the K inputs in turn | K clocked inverters or K transmission gates on one shared node, selected by K phases, plus an output inverter and a pull device for the disabled state; a K-bit shift register loaded in parallel; or a small tree of 2:1 cells when K is a power of two |
| Retime after each mux | rate of that mux | Present stable data to the next stage | master-slave flip-flop: transmission-gate, clocked-inverter (C²MOS) or sense-amplifier type |
| 2:1 stages (m − 1 of them) | … → 1/2 | Each doubles the rate | two clocked inverters or two transmission gates on a shared node, plus an output inverter |
| Final 2:1 | 1/2 → 1 | Inside each driver slice, see [references/tx/sst_driver_slice.md](sst_driver_slice.md) | transmission gates or clocked inverters |

A 2:1 mux passes each input during half a clock period, so its two inputs must be offset by half a period: one of the two streams passes one extra latch (a half-cycle latch) before each 2:1 stage, and each stream is then stable while it is selected. A clocked inverter is data PMOS + clock PMOS + clock NMOS + data NMOS in series; on a shared node only the selected one drives. Faster (lower-Vt) devices are usually kept to the last one or two stages.

**Optional cells and where they can sit:**

| Cell | Possible positions | Trade-off |
|---|---|---|
| Level shift into the serializer supply | before the input retime | needed when the digital and serializer domains differ |
| Binary-to-thermometer decode of the MSBs | before serialization (word rate), between stages, after the last 2:1, or inside the slice | early: slow logic but more serializer paths and clock load; late: fewer paths, but the decoder runs fast and its delay must match the binary bits |
| True / complement generation | in the last flip-flop (a differential latch with both outputs), an inverter plus a delay-matched transmission gate, or two lines held complementary by cross-coupled inverters (pattern P9) | the two edges must line up: their skew becomes duty error at the pad |
| Mode or static-level control | in the slice pre-driver, in a separate cell before the slice, or in the digital (static words) | see [references/tx/tx_output_auxiliaries.md](tx_output_auxiliaries.md) |
| Half-cycle latch or delay cell | at any rate change where hold fails | a delay buys hold margin and costs setup margin |
| Fan-out buffers per DAC bit | after the last shared stage | size each so every bit sees the same fan-out and arrives at the same time |

**Clock generation for the stages:**

| Block | Common forms | Output |
|---|---|---|
| Divide-by-2 (quadrature) | two latches in a loop (clocked-inverter, transmission-gate or CML latches); optional small cross-coupled keepers between opposite phases (pattern P9); reset forces a known start state | 4 phases at 1/4 rate from the half-rate clock. |
| Divide-by-K | counter + decode (ripple or synchronous), or a Johnson ring (modified for odd K) | K select phases and the retime clock at 1/W rate. |
| Phase buffers | equal inverter chains on every phase line | Equal delay to every K:1 mux. |
| Separate clock branches (optional) | flip-flop clock and mux clock buffered separately from one source | Mux loading does not move the flip-flop clock. |
| Reset synchroniser | resettable flip-flops on the fast clock release the dividers in a fixed order | Deterministic phase relation between the divided clocks after reset. |

Add small ideal capacitors (a few fF) on internal nodes as wire estimates before the first timing run (pattern P15 in [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md)).

## Critical nodes

1. **Shared node of each mux.** All unselected inputs hang on it as drain capacitance. The K:1 node is the slowest node of the serializer; that is why the large ratio sits at the lowest rate.
2. **True and complement streams into the final mux.** Skew between them becomes duty error at the driver.
3. **Divider outputs and the reset release.** If the 1/W-rate clock starts on a different fast-clock edge after each reset, the word boundary moves.
4. **Clock-to-data path at every rate change.** Setup margin = period of the faster clock − clock-to-Q of the slower stage − mux delay − setup of the next flip-flop.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Clocked inverter wider | Faster shared node | More drain load from the K − 1 unselected branches: gain is less than linear. |
| More mux inputs on one node (larger K) | Fewer stages and dividers | Slower node. Use large ratios only at low rate; 2:1 near full rate. |
| Lower-Vt devices in early stages | Faster | Leakage. Faster Vt flavours are usually kept to the last one or two stages. |
| Delay cell added at a rate change | More hold margin there | Less setup margin. |
| Thermometer decode moved earlier | Decoder runs at a lower rate | More serializer paths: more clock load, area and power. |
| Unequal buffer fan-out between DAC bits | Different arrival time per bit | Level-dependent jitter at the pad: MSB and LSB edges do not line up. |
| Reset released asynchronously | — | Random word alignment and possible mux glitch. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Enable per stage (retime, K:1, flip-flops, 2:1) | pull devices and forced states | staged power-up; defined levels when off |
| Reset | dividers and synchroniser | phase alignment |
| Rate select | clock divider before the serializer (see [references/tx/tx_clock_path_dcc.md](tx_clock_path_dcc.md)) | full rate or divided rates |

## Build order for a new design

1. Choose W and the split from the word width and the clock tree: one /2 per 2:1 stage, one /K divider for the low-rate stage (odd K needs an odd divider).
2. Design one path for one bit with ideal clocks; check function at the slow corner.
3. Add real dividers and the reset synchroniser; check the word boundary over tens of resets.
4. For every rate change compute setup and hold margin (item 4 of "Critical nodes"); insert a half-cycle latch or a delay cell where hold is negative.
5. Choose where the thermometer decode and the true/complement generation sit; replicate the path per DAC bit (or per group); size the last buffers so every bit has the same fan-out.
6. Add wire estimates; repeat timing at slow and fast corners.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Bit errors that depend on reset | divider phase not deterministic | repeated-reset transient |
| Errors only at the fast corner | hold violation at a rate change | fast corner, low temperature |
| Errors only at the slow corner | K:1 node too slow, or setup violation at the flip-flop after it | slow corner, low supply |
| Level-dependent edge position | per-bit delay mismatch, or decoder delay not matched to the binary bits | overlay of single-bit toggles |
| Duty error at the pad with a perfect clock | true/complement skew | measure skew between the two streams at the final mux inputs |

## Evidence level

- **Standard** (well established for this topology): clocked-inverter and transmission-gate muxes, master-slave flip-flops, a half-cycle latch before each 2:1, one path per DAC bit, a reset synchroniser for word alignment.
- **Inferred** (follows from the structure; confirm for your design): where the thermometer decode and the true/complement generation cost least; which outputs need an extra latch or a delay cell; the stage from which lower-Vt devices pay off.
- **Measure first** (depends on process, sizing and rate): all setup and hold margins, per-bit delay match, true/complement skew.
