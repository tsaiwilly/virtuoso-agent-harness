# TX output auxiliaries anatomy: mode control, common-mode hold, receiver detect, loopback tap

Device-level map of the circuits that commonly share the TX pads with the driver in a half-rate CMOS SerDes transmitter. They carry no high-speed data, but each one loads the pads and each one decides what the pads do when data is not being sent.

## Role in the link

| Block | Job |
|---|---|
| Mode control | Lets each driver slice group send data, hold a static level, or turn both output switches off (high-Z). |
| Common-mode hold | Keeps both pads at the common-mode voltage when the driver is high-Z (electrical idle). |
| Receiver detect | Steps the pad common mode and measures how fast the pads follow: a far-end receiver (and its AC cap) makes the step slow. |
| Loopback tap | Sends a copy of the TX output to the RX input for self-test. |

**Common alternatives:**
- **Idle common mode from the driver itself**: all slices set to a mid level (half pull-up, half pull-down) instead of separate buffers; no extra pad load, but the driver stays powered in idle.
- **Receiver detect by timing**: count the time until the pad crosses a threshold instead of comparing once after a fixed wait; more logic, less sensitive to the wait-time choice.
- **Loopback in the digital domain only**: serializer output fed back to the deserializer before the analog front ends; no analog load, but no analog path is tested.

## Devices and connections

**Mode control (per slice group, between the last serializer stage and the output switches).** Common forms: logic gates in the pre-driver that combine data with the mode controls; a small multiplexer that selects data or a static level; or transmission gates for data plus weak devices that park or force the gate nodes. It can sit in the slice or in a separate cell (see [references/tx/serializer_stages.md](serializer_stages.md)).

| State | What the output switches must do | Common way to get it |
|---|---|---|
| Data | follow the data with the same delay as the plain path | data reaches both switch gates |
| Static high or static low | hold one level per group | force the data input, or force both switch gates |
| High-Z | both switches off | separate PMOS and NMOS gate drives: PMOS gate high, NMOS gate low |
| Decode | — | small logic maps the mode bits to the static controls of each group, then level shift |

**Common-mode hold.**

| Device | Connection | Function |
|---|---|---|
| Reference divider | resistor string from the driver supply to ground, enable switch in series, filter capacitor on the tap | Half-supply (common-mode) reference. |
| Unity-gain buffers | one per pad, or one shared buffer through matched resistors; a two-stage op-amp with Miller compensation is typical | Drive the pads in idle. |
| Pad switches | IO switch between each buffer and its pad | Connect only in idle/detect: in data mode the buffers are isolated from the pads. |

**Receiver detect.** Step the pad common mode, then compare the pad voltage with a threshold a fixed time after the step (or measure the time to cross it).

| Device | Connection | Function |
|---|---|---|
| Step source | moves the buffer reference to a second level (or moves the driver's mid level) | Makes the common-mode step. |
| Threshold | divider level between the start and the end of the step, filtered | Level the pad must reach in the wait time. |
| Comparator | pad, through a series sense resistor, against the threshold; input protected against pad transients | "Reached" or "not reached". The resistor isolates the pad from the comparator input capacitance. |
| Logic | level shift to the core domain; combine the pad results | Detect flag. |

**Loopback tap (optional), two common sources:**

| Source | Path toward the RX input | Trade-off |
|---|---|---|
| A replica of the driver output that does not reach the pads | a buffer into the RX input | no pad load; tests the driver path but not the pads |
| Tap on the pads | a switch or buffer from the pads to the RX input | tests more of the path; adds pad capacitance |

## Critical nodes

1. **Pads.** Every block here adds capacitance or leakage: pad switches (off-state), sense resistors, ESD.
2. **Mode-control nodes in the data path.** In data mode they carry half-rate data through a gate or a transmission gate: the same RC concern as a mux node.
3. **Buffer outputs behind the pad switches.** With the switch on, the op-amp sees the whole line and the far-end AC capacitor: its stability depends on that load.
4. **Detect threshold and the timing of the comparison.** The decision is "has the pad reached the threshold after time T".

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| Pad switch wider | Lower resistance in idle, faster step | More off-state capacitance on the pad in data mode: return loss. |
| Buffer drive stronger | Faster common-mode step | Less difference between "receiver present" and "absent" unless the wait time shrinks too. |
| Sense resistor larger | Less pad loading | Slower comparator input: adds to the measured time. |
| Mode-control gates wider | Less data delay | More load on the last serializer stage. |
| Driver high-Z leakage | — | In idle the buffers must supply it: common mode drifts if the buffer is weak. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Mode bits (including a loopback mode) | mode decode → static controls and data-mode enable | data / idle / common mode / detect / loopback |
| Common-mode enable, pad-switch enable | buffers and switches | idle hold |
| Detect step enable | step source | common-mode step |
| Detect enable | comparator and logic | detection |
| Loopback enable | loopback source and buffer | self-test path |

## Build order for a new design

1. List every state the pads must take (data, idle, detect-low, detect-high, off) and the driver, buffer and switch setting for each: one table.
2. Mode control: verify each state in DC, then data-mode delay against the plain path.
3. Common-mode buffer: stability with the pad switch on, line load from 0 to the largest AC capacitor; then step response.
4. Receiver detect: transient with and without the far-end load; choose the wait time in the middle of the two crossing times, at slow and fast corners.
5. Loopback: gain and bandwidth of the loopback buffer with the RX input as load.
6. Return to the driver: re-check return loss with all auxiliaries attached and off.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Glitch on the pads when leaving idle | buffer still connected when the driver turns on | state sequence transient |
| Detect reports "present" with an open line | wait time too long or threshold too low | corner sweep of the two crossing times |
| Common mode in idle differs from data mode | divider reference vs. driver pull-up/pull-down imbalance | DC both states |
| Buffer oscillates in idle | large AC capacitor load, no isolation | stability with load sweep |
| Return loss worse than the driver alone | off-state pad switches and sense network | S11 with and without |

## Evidence level

- **Standard** (well established for this topology): pad states set by mode control, driver high-Z and common-mode buffers; receiver detect as a common-mode step plus a timed threshold compare; every auxiliary loads the pads.
- **Inferred** (follows from the structure; confirm for your design): the mapping of mode bits to link states; whether one comparator per pad or one on the pad common mode should decide detection.
- **Measure first** (depends on process, sizing and rate): step time constants, thresholds, buffer stability with the line and far-end capacitor, return loss with all auxiliaries attached.
