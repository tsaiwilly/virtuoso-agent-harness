# Design state: <cell name>

Start of every turn: `design_flow.py next --dir <this folder>`. End of every step: `design_flow.py gate <ID> --evidence "..."`.
This file is the memory of the design: a new chat or a compacted context continues from here, not from recollection.

## Now (one line: what is running or decided, where the results are)
- State created:

## Gates (change only with `design_flow.py gate | skip | reopen`; the first open gate is the next step)
- [ ] S1.1 target recorded: library, DUT cell, tb cell, edit mode, bridge profile
- [ ] S1.2 spec.json written: unit, limit, conditions and measurement definition for every metric
- [ ] S1.3 supply rails (normal/low/high per source) and >= 17 corners confirmed
- [ ] S1.4 user confirmed the ASSUMED limits and which spec may be traded first
- [ ] S2.1 topology chosen with a one-sentence reason; rejected alternatives noted
- [ ] S3.1 PDK device names, pins and CDF inspected; gm/ID table available or marked EKV
- [ ] S3.2 sizing table from the calculators; predicted specs and headroom pass
- [ ] S4.1 DUT built from PDK devices: check_and_save 0 errors, audits clean, PNG looked at
- [ ] S4.2 symbol and separate tb_<cell> built: sources, loads and probes only in the testbench
- [ ] S4.3 fresh netlist exported from the cell: pin order, rails, stimulus, load and models checked
- [ ] S4.4 bias proven: DC operating point matches the hand design (op_table), or each phase / the steady state of a clocked or oscillating block
- [ ] S5.1 nominal run valid (logs read) and judged: results CSV, spec_check check and pred
- [ ] S5.2 plot of the key waveform or curve looked at (PNG)
- [ ] S6.1 every nominal FAIL fixed or escalated to the user; every try is in the iteration log
- [ ] S6.2 final sizes written into the Virtuoso cell; fresh netlist exported; nominal re-measured from it
- [ ] S7.1 all spec.json conditions (>= 17 corners) run from the cell; every point log ok
- [ ] S7.2 spec_check worst-case table over all conditions: no FAIL
- [ ] S7.3 mismatch / Monte Carlo run with classic spectre, or skipped with a reason
- [ ] S7.4 Maestro view holds the outputs, specs and all corners, or skipped with a reason
- [ ] S8.1 no THIN margin left; OVER margins reviewed for power and area
- [ ] S9.1 report delivered: verdict, worst-case table, final sizes, files, NOT RUN list

## 0. Target
- Library / DUT cell / testbench cell: `<lib>` / `<cell>` / `tb_<cell>`
- Edit mode agreed with user: `<in place | copy named ...>`
- Bridge connection (profile) / Virtuoso working directory: `<default or name>` / `<getWorkingDir()>` — with several Virtuoso connected, pass `--profile <name>` to every script
- PDK + device types/flavors (inspect the real PDK model/cell names — process-specific VT levels, core/IO oxide, native/RF/deep-well; for example low-, regular- and high-Vt flavours, thin-oxide core and thick-oxide IO; Lmin): `<inspect>`
- Testbench voltage sources (`source_name`: `normal_V` / `low_V` / `high_V` — ask the user per rail or follow Maestro, save in `AGENTS.md`): `<ask>`
- Process & temperature corners (`>= 17` corners: `tt_vnom_85` + `{ss,ff,sf,fs} x {vlow,vhigh} x {-40,125}`, or the user's Maestro setup): `<corners file>`
- Spec file: `spec.json`
- (optional) VNC endpoint (`<host>:<display>`, synced to `AGENTS.md`, NEVER a password):

## 1. Spec summary (ASSUMED items need user confirmation)
| metric | limit | unit | conditions | source (user / ASSUMED) |
|---|---|---|---|---|

Priority when specs conflict (from the user): 

## 2. Topology choice
- Chosen: 
- Why (one sentence, from the block card table):
- Rejected alternatives and why:

## 3. Hand design (paste the calculator output below)
| device | role | type | bias (current-defined / voltage-defined) | gm/ID | L | W | fingers x m | ID | Vdsat | source (LUT / EKV) |
|---|---|---|---|---|---|---|---|---|---|---|

Predicted metrics (one row per metric of `spec.json`; a prediction that misses its limit is a result: log it, do not sweep):
| metric | predicted | limit | passes? | from (calculator command) |
|---|---|---|---|---|

## 4. Bench check (S4 gate)
- [ ] All rails/bias connected, readback matches
- [ ] Every device ID within ±30% of hand value, intended region (clocked or oscillating block: each phase or the steady state instead)
- [ ] Stimulus at DUT input matches plan
- Maestro history / raw dir:

## 5. Iteration log (one row per simulation; add rows with `design_flow.py log`)
| # | change (one knob) | hypothesis -> predicted direction | result | kept? | history |
|---|---|---|---|---|---|
| 0 | baseline | - | | yes | |

## 5b. Sensitivity matrix (paste `spec_check.py sens` output; redo after large changes)

## 5c. Self-loading check (critical nodes)
| node | C_self / C_total | pole | comment |
|---|---|---|---|

## 5d. Fixed assumptions (review every row before writing "cannot meet the spec")
A row is reviewed only when the alternative was computed or simulated once and its number is written here. "Not tried" is an honest entry; "yes" is not.
| assumption | value now | why fixed | alternative tried | its measured result (or "not tried") |
|---|---|---|---|---|
| device flavour and L | | | | |
| finger geometry (W per finger, fingers, m) | | | | |
| bias scheme (current-defined / voltage-defined) | | | | |
| load and its definition | | | | |
| supply / headroom split | | | | |
| topology | | | | |
| measurement definition of the failing metric | | | | |

## 5e. Rule exceptions (a rule or gate proof that does not fit this circuit; add rows with `design_flow.py exception`; listed in every report)
| rule or gate | why it does not fit this circuit | done instead | date |
|---|---|---|---|

## 5f. User decisions (choices recorded with `design_flow.py decide`; listed in `status` and every report)
| gate | user's decision | date |
|---|---|---|

## 6. Latest spec_check worst-case table
(paste here)

## 7. Open items / NOT RUN
- 

## 8. Active files (the only scripts, netlists and result files in use — anything else in the folder is legacy)
| file | purpose |
|---|---|
