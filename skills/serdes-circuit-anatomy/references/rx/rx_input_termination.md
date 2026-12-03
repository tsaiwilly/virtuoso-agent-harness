# RX input anatomy: ground termination, AC coupling, idle detector

Device-level map of a common RX input topology for a half-rate CMOS SerDes: what sits between the pads and the CTLE input. Budget and return-loss equations: `analog-design-methodology` (card `rx_frontend_passive.md`).

## Role in the link

Terminates each pad with a trimmed 50 Ω, blocks the pad DC level, sets the CTLE input common mode, and reports electrical idle.

**Common alternatives:**
- **Termination to ground + on-chip AC coupling** (this card): the receiver sets its own common mode, and a ground-referenced load lets the far-end TX detect the receiver. Costs a large on-chip capacitor whose plate loads the pad.
- **Termination to a decoupled common-mode node, DC-coupled**: no coupling capacitor and no baseline wander; the CTLE input range must cover the TX common mode.
- **External AC coupling** (board or package capacitor): no on-chip capacitor; the on-chip network keeps the termination, `R_b` and the common-mode bias.

## Devices and connections

| Device | Type | Connection | Relative size | Function |
|---|---|---|---|---|
| R_u + M_u (termination unit) | poly R in series with a core NMOS switch to ground (low leakage matters more than speed here) | pad → R → switch → ground | `N_u` identical units (tens) | One slice of the termination. Switch at the ground end: full gate drive, and its capacitance is hidden behind R. |
| Coarse group | units gated only by the termination enable | — | a fixed share of `N_u` | Coarse value. |
| Trim groups | binary groups, 3–5-bit code; separate codes for the P and N pads are common | — | the rest of the units | Trim to 50 Ω and trim P/N mismatch. |
| R_hz + switch | long poly R and NMOS to ground | pad → ground | — | Weak pull-down in the high-impedance mode. |
| C_ac | MOM capacitor | pad → internal input node | large | DC block. |
| R_b | long series poly string | internal input node → `Vcm` | very high value | Sets the DC level; with C_ac it makes the high-pass corner. |
| `Vcm` generator | bias current into a poly string (pattern P11) → op-amp as unity buffer → decoupling | — | — | Low-impedance common-mode voltage for both sides. |
| Op-amp | two-stage Miller op-amp with a nulling resistor, or a single-stage OTA when the decoupling capacitor is meant to be the dominant pole | — | — | Stable with the large decoupling load. |
| Idle detector | two offset comparators (P−N and N−P against a programmable threshold), or a rectifier and one comparator → OR → qualification delay (skewed-inverter delay line or a counter) → level shift | pads → digital flag | — | Flags "no signal" only after the amplitude stays below threshold for the chosen time. |

Pattern numbers refer to [references/patterns/recurring_circuit_patterns.md](../patterns/recurring_circuit_patterns.md).

## Critical nodes

1. **Pads.** Capacitance of ESD, units, coupling-cap plate and idle comparators limits return loss. A T-coil, if used, separates the ESD capacitance from the termination.
2. **Internal input node (after C_ac).** High impedance at DC: leakage of the CTLE input switch or gate shifts the common mode by `I_leak × R_b`.
3. **`Vcm`.** Shared by both sides: any signal current into it converts differential to common mode.

## How the devices affect each other

| Change | Direct effect | Side effect |
|---|---|---|
| More units on | Lower termination resistance | Pad capacitance barely changes: the switches are behind R. |
| Switch wider | Smaller part of 50 Ω is MOS (less PVT variation) | More capacitance at the R–switch node: small effect. |
| C_ac larger | Lower high-pass corner (less baseline wander) | More plate capacitance on the pad: worse return loss. |
| R_b larger | Lower corner | More sensitivity to leakage; slower start-up of the common mode. |
| Idle threshold up | Detects idle earlier | False idle on low-amplitude data after a long channel. |

## Controls

| Control | Acts on | Effect |
|---|---|---|
| Termination enable | coarse group and trim logic | on / off |
| P code, N code (3–5 bits each) | trim groups | value and balance |
| High-Z enable | weak pull-down | receiver-detect and power states |
| Common-mode buffer enable | op-amp bias | power-down |
| Idle threshold and idle delay (2–3 bits each), idle enable | comparators, delay select | detector behaviour |

## Build order for a new design

1. Choose the unit so that the all-on value is 20 % below target at the fast corner and the minimum-code value is 20 % above target at the slow corner.
2. Make the MOS switch below 15 % of the unit resistance at the slow corner.
3. Choose C_ac and R_b: corner frequency below data rate / 10 000 for scrambled data.
4. Build `Vcm` and check op-amp phase margin with the full decoupling load.
5. S-parameter or AC run: return loss of the pad with all parasitics.
6. Add the idle detector last; check it against the smallest valid amplitude.

## Checks and failure signs

| Sign | Likely cause | Check |
|---|---|---|
| Common mode at the CTLE input drifts with temperature | leakage into the high-impedance node | DC at hot corner |
| Baseline wander on long runs | corner too high | long-run pattern transient or AC corner |
| Differential-to-common-mode conversion | `Vcm` impedance too high or P/N codes unequal | AC with differential drive, probe `Vcm` |
| Idle flag chatters | delay too short or threshold at the signal level | transient with burst data |

## Evidence level

- **Standard** (well established for this topology): unit termination with the switch at the ground end; binary trim on top of a coarse group; `R_b`–`C_ac` high-pass with a buffered `Vcm`; amplitude detector qualified by a delay.
- **Inferred** (follows from the structure; confirm for your design): how many units to leave untrimmed for your PVT spread; whether P and N need separate codes.
- **Measure first** (depends on process, sizing and rate): resistance per code, return loss, corner frequency, detector threshold and delay.
