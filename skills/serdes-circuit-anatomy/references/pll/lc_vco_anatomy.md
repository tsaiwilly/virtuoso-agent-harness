# LC VCO anatomy: cross-coupled LC core, binary capacitor bank, series varactor, amplitude detector

Device-level map of a common LC VCO topology for the clock generator of a half-rate CMOS SerDes: a cross-coupled core (NMOS-only or complementary) with its bias, capacitor bank, varactor and amplitude detector. Counts and code widths are illustrative ranges. Equations (phase noise, FoM, tuning range, start-up): `analog-design-methodology` (card `pll.md`).

## Role in the link

Makes the differential clock that the first divider turns into the lanes' half-rate I and Q clocks (with a /2 for quadrature, the VCO runs at the bit rate). Frequency is set by a binary capacitor bank (coarse, 4–6 bits, chosen once in open loop) and one analog control voltage from the loop filter (fine, inside the loop). Bank code up adds capacitance: frequency down. The sign of K_VCO depends on which varactor terminal the control drives (see "Varactor" below). The first divider (see [references/pll/pll_dividers_anatomy.md](pll_dividers_anatomy.md)) loads the tank directly.

**Common alternatives:**
- **NMOS-only pair with a tail (or fed through the inductor centre tap)**: swing up to about twice the supply and more headroom per device; half the gm per unit current; the tail needs a quiet bias (filter, or a 2·f0 noise filter). Fits low supplies and when large swing is needed.
- **Complementary core**: both pairs reuse the same current (twice the gm), swing limited by the supply or feed node; a symmetric waveform lowers flicker up-conversion.
- **Current-fed or voltage-fed**: a current source sets the core current (from the regulated supply, or from a higher supply through IO devices, pattern P2), and its output resistance rejects supply noise; a dedicated low-noise regulator feeding the core frees headroom and sets the amplitude by voltage, but its noise reaches the tank.

## Devices and connections

The table covers both core forms: NMOS-only (M_n with a tail or centre-tap feed) and complementary (M_n and M_p, one current source on the `feed` node).

| Device | Type | Connection (D / G / S) | Relative size | Function |
|---|---|---|---|---|
| M_n± | core NMOS, lowest-Vt flavour, Lmin | cross-coupled on the two tank nodes; S = ground (complementary) or the tail node (NMOS-only) | sized for a start-up loop gain of 2–3 at the worst corner | Negative resistance. |
| M_p± (complementary form) | core PMOS, lowest-Vt flavour, Lmin | cross-coupled on the same nodes; S = `feed` | start equal to M_n; adjust for waveform symmetry | Negative resistance; with M_n the same current gives twice the gm. |
| Tank inductor | usually an EM model outside the schematic | the two tank nodes (and a centre tap, if used) leave the block as pins | — | L, Q and coupling come from the EM model. |
| Core bias | current source (tail, or top source on `feed`), or a regulator on `feed` | sets the core current or voltage | `N_core` units (tens to a few hundred) for a current source | Sets amplitude and current; its noise is a phase-noise contributor. |
| C_fix | metal capacitor | each tank node → ground | small | Centres the range. |
| Band bank | binary weights 1, 2, 4 … unit cells per side, 4–6 bits | see the unit below | — | Coarse tuning. |
| Varactor | MOS varactor, often in series with a larger coupling capacitor | see below | coupling : varactor ratio set from the wanted Hz/V (often 5–20) | Fine tuning with a deliberately small gain. |
| Bias chain | reference current → mirror → the core current source | — | a fixed ratio, or a 2–4-bit current code for amplitude calibration | Core current; filter its gate lines locally. |

### Band-bank unit (one per side and per weight unit)

| Element | Connection | Function |
|---|---|---|
| Metal capacitor | tank node → bottom-plate node | The switched capacitance. |
| Main NMOS switch | bottom-plate node → ground, gate = band bit | Width trades Q when on against off-capacitance. |
| Differential switch (optional) | between the bottom plates of the two sides | The differential current crosses one switch instead of two to ground: higher Q for the same off-capacitance. |
| Off-state bias | large resistors (or small devices) from the bottom plate to a bias level, pattern P8 | Defines the node when the bit is off. Without it the node floats, set by leakage and swing. |

### Varactor (per side) and its bias

Tank node — coupling capacitor C_c (large) — middle node — varactor C_v (small) — control voltage. A large resistor ties each middle node to the varactor bias line, so the DC voltage across C_v is control minus bias, and C_c only couples. The series pair lowers and linearises K_VCO: C_eff = C_c·C_v / (C_c + C_v). **Sign:** if C_v grows as the control rises above the bias, frequency falls as the control rises (negative K_VCO); with the varactor turned round, K_VCO is positive. A bias change moves the frequency in the opposite direction to a control change. The bias comes from a quiet, filtered reference (for example a tapped ladder, pattern P11); a few selectable levels move the centre of the control range.

### Amplitude detector with replica (pattern P22)

| Stage | Devices | Function |
|---|---|---|
| 1. Sense point | the tank, or a buffered copy of it | The tank is simplest; a buffer adds less tank load but its gain enters the threshold. |
| 2. Detector | two source followers, gates = the two phases, sources joined on the peak node, with a current source and a capacitor | The node follows the peak of the two gates minus (or plus) `VGS`: a full-wave peak detector. |
| 3. Replica | two identical followers with gates at the common-mode voltage, same current | The zero-amplitude level. |
| 4. Threshold | derived from the replica level (for example the replica plus a programmable step) | Sets the amplitude at which the flag changes. |
| 5. Decision | RC filter on the peak node → comparator against the threshold → Schmitt buffer → 1-bit flag, level-shifted to the digital side | "Amplitude is above the threshold." Check the flag polarity by connection. |

## Critical nodes

1. **Tank nodes.** Everything is capacitance here: the pairs, bank units (on and off), varactor, C_fix, the divider coupling capacitors, wiring. Sets tuning range and frequency.
2. **`feed` (the common-mode node of the core: the tail node, the centre tap or the top source node).** Carries ripple at twice the frequency. Its impedance to ground at 2·f0 decides how much low-frequency noise is up-converted; a capacitor or a 2·f0 filter here is a design choice.
3. **Bottom-plate nodes of off units.** Bias them (pattern P8) or accept a floating node whose level depends on leakage and swing; it affects off-capacitance and device stress.
4. **Varactor middle nodes.** High-value resistors to the bias line. Noise on the bias line reaches the frequency directly; slow settling after a bias change comes from its filter.
5. **Bias gate lines.** Noise here is core-current noise: amplitude noise that the varactor turns into phase noise. Filter these lines locally.
6. **Control voltage.** Loop-filter node: see [references/pll/loop_filter_anatomy.md](loop_filter_anatomy.md).

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Core current up | Amplitude up until the swing reaches its limit (supply, `feed` node, ground) | Beyond the limit the pairs enter triode at the peaks: phase noise gets worse. The `feed` voltage moves: check core-device voltage. |
| Pair width up | More start-up margin | More fixed capacitance on the tank: top frequency and tuning range drop. |
| Band switch wider | Higher Q of the switched capacitor | More off-capacitance: smaller step, lower top frequency. |
| Differential switch wider | Lower loss for the differential current | More capacitance on the bottom plates; the two sides couple when off. |
| Varactor larger relative to C_c | Higher gain (Hz/V) | More noise sensitivity on the control and bias lines; band overlap grows. |
| Varactor bias level changed | Moves the centre of the control range | Also changes the DC voltage on the coupling capacitor (if it is a MOS capacitor). |
| Divider coupling capacitor larger | More drive for the divider | More tank load: lower top frequency and range. |
| Detector current up | Faster detector, less droop | `VGS` of detector and replica change together if the currents match; how well the threshold form cancels `VGS` decides how far the flag amplitude moves. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Band code (4–6 b) | bank switches, through buffers on the regulated supply | coarse frequency; code up = frequency down |
| Control voltage | varactor | fine frequency (loop); sign set by the varactor orientation |
| Varactor bias select (2–3 b) | bias level | centre of the control range |
| Core current code (optional, 2–4 b) | bias chain | amplitude |
| Amplitude threshold code | detector threshold | amplitude at which the flag changes |
| VCO enable | bias chain switches; parks the bias gate lines (pattern P14) | oscillator and its bias on / off |

## Build order for a new design

1. Get the inductor model first (L, Q at f0, self-resonance). Compute the total tank capacitance for the top and bottom frequency.
2. Choose the core form and bias (NMOS-only or complementary; current source or regulator). Size the pairs for start-up at the slow, hot corner with the bank fully on (lowest tank impedance): loop gain ≥ 2 to 3. In the complementary form start with equal NMOS and PMOS widths, then check the rise / fall symmetry of the waveform.
3. Sweep the core current (or feed voltage): find where the amplitude stops growing; bias just below that point.
4. Build the bank from one unit; choose the unit so that adjacent bands overlap by ≥ 30 % of the varactor range at every corner. Check Q with the bank fully on at the top frequency.
5. Add the varactor (with its coupling capacitor if used); set the ratio from the wanted gain (Hz/V). Check the gain across the control range and for each bias level, and note its sign.
6. Add the first divider's coupling capacitors **before** final tuning: they are part of the tank.
7. Phase noise with `pss` + `pnoise`; list the contributors; filter the bias lines that appear.
8. Add detector and replica; sweep the amplitude and record the flag threshold for each threshold code.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| No oscillation at slow / hot with all bank bits on | pair gm too small for the loaded tank | transient start-up, or loop gain from `pss` |
| Frequency gaps between bands | unit too large or varactor too small | tuning curves for every code at both corners |
| Phase noise much worse close to the carrier | noise on bias gate lines or varactor bias; waveform asymmetry | `pnoise` contributors; rise / fall symmetry |
| Frequency drifts after a band change | floating bottom-plate nodes settling slowly | long transient after the code change |
| Frequency drifts after a bias change | the varactor bias filter | transient of the bias line after the change |
| Loop runs to one rail | K_VCO sign assumed, not checked | one tuning curve against the control voltage |
| Flag never sets, clock is present | sensed node has less swing than the tank (buffer gain, loading), or threshold too high | transient on peak and replica nodes |
| Flag chatters | ripple on the peak node larger than the comparator hysteresis | peak-node waveform; RC value |

Trends to check on your own bench, not to assume: frequency and swing against the band code (adding capacitance at a fixed current lowers the tank impedance); the K_VCO sign and its shape across the control range; the ranked `pnoise` contributors near and far from the carrier.

## Evidence level

- **Standard** (well established for this topology): cross-coupled negative-resistance core; binary switched-capacitor bank; MOS varactor for fine tuning; a current-defined core rejects supply noise through the source's output resistance; amplitude sensed as detector minus replica.
- **Inferred** (follows from the structure; confirm for your design): the K_VCO sign from the varactor orientation; that a series coupling capacitor lowers and linearises the gain; the 2·f0 role of the `feed` node; the effect of floating bottom plates; flag polarity.
- **Measure first** (depends on process, sizing and rate): tuning curves and gain per band with the real inductor model, band overlap at every corner, start-up margin, phase noise with the real bias chain, amplitude against core current, detector threshold per code, device stress at the `feed` node.
