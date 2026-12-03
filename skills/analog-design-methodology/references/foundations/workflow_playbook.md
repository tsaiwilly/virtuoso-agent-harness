# Workflow playbook: from a vague request to sign-off

For any block. It answers four questions: what does the user want, what is the next step, when to ask, when to stop.
The stage list and its calculators are in `SKILL.md`; this file is about not getting lost between the stages.

## 1. The turn loop (every turn, also after "continue")

1. `python <skill>/scripts/design_flow.py next --dir <work folder>` (or read the `design-flow` block from the workspace hook; ignore older plans in chat). No state file and multi-step work: `design_flow.py init --dir <work folder> --cell <cell>`.
2. Load the needed skill when its rules are not in context (reload after compaction): Virtuoso/Spectre → `virtuoso-design-sim`; sizing, tuning, judging → this skill; library/SKILL lookup → `virtuoso-control`.
3. Do that one step; never jump ahead to a later stage.
4. `design_flow.py gate <ID> --evidence "<result file or one line of measured proof>"`. A gate without evidence is not done. A result file named in the evidence must exist on this machine (path relative to the work folder); for a file that stays on the simulation host write its full path there (`/...`) and keep the measured number in the text. A step that does not apply: `design_flow.py skip <ID> --reason "..."` (it is reported as NOT RUN).
5. Long job started or a decision taken: `design_flow.py note "<what runs, where the results go>"`.
6. End the turn with the status block of section 8.

Memory rule: what is not in `design_state.md` is forgotten at the next compaction. Numbers, file names and decisions go into the file, not only into the chat.

## 2. Read the request

| The user says (examples) | It means | Do first | Ask only |
|---|---|---|---|
| "design / make / redo / optimise a `<block>`", 「做一顆…」「重做」「優化到好」 | full flow S1 → S9 | inspect the library and any existing cell, testbench, Maestro view; read the block card; `design_flow.py init` | section 3, one round |
| "continue", 「繼續」 | resume, do not restart | `design_flow.py next`; do the printed step. Work in flight but no state file: `design_flow.py init`, then close in order only the gates you can prove now; the first you cannot prove is the next step | nothing, unless the step is blocked by a user decision |
| "how is it going", 「做得如何」「現在狀況」 | a short honest status | `design_flow.py status`; add the numbers measured since the last report | nothing |
| "X may be relaxed / raised, keep going", 「…可以提高，持續推進」 | a spec or limit changed | update `spec.json` and section 1; `design_flow.py reopen <first gate the change touches> --reason ...`; it lists the later gates that stay NOT RUN: reopen each one whose skip reason no longer holds; continue | only if the new limit has no number |
| "did you follow the rules? is there a Maestro view?" | an audit of the real state | read the cell, the netlist and the Maestro view now (not the notes); compare with the gate list; fix gaps | nothing |
| "check / verify `<cell>`" | verification only | `design_flow.py init --mode verify`; S4 bench proof → S5 → S7 | which specs and limits apply |
| "why does `<metric>` fail", "debug" | S4 bench check, then S6 | prove the bench and the operating point before touching sizes | the symptom, if it was not given |
| "what is / explain / compare" | an answer | answer from the cards; no tools, no cell writes | nothing |
| "run the corners", "sign off" | S7 | `design_flow.py next`: open gates before S7 come first | supply rails, if not recorded |

One sentence can hold two of these. Do the status or the audit first, then the work.

## 3. Inspect, ask, or assume

| Unknown | Who knows | Action |
|---|---|---|
| bridge up, Virtuoso version, libraries, cells, pins, CDF names, existing corners and variables | Virtuoso | **inspect**: never ask the user for something a read-only call returns |
| writable library; DUT cell name; edit in place or copy to which name | user | **ask** before the first write |
| limits of the specs that decide the design (the 3–5 that set power, speed, noise) | user | **ask**, with a proposed value from the card "Typical specs and limits" as the first option |
| which spec gives way when two conflict; what to minimise | user | **ask** once at S1.4; again only when a real conflict is measured |
| supply rails: normal / low / high of every voltage source | user or the Maestro view | read Maestro; else **ask** |
| load, source impedance, input common mode, clock or data rate | user | **ask** when the block card needs it and no document gives it |
| secondary limits (PSRR, area, start-up time ...) | nobody yet | **assume** a card value, mark it `ASSUMED`, continue; list all `ASSUMED` rows in the next status |
| device flavour, L, bias scheme, finger geometry | you | **decide** from the LUT and the card; record the reason. These are design choices, not questions |

How to ask (use the question tool when there is one):
- One round, at most 3 questions; each with 2–4 options; your recommended option first and marked; one line per option on what it costs.
- Ask about decisions, not about methods. "Meeting `<metric>` at `<condition>` costs about 2x current: relax the limit / allow the current / reduce the load?" is a decision. "Which API should I use?" is not for the user.
- While waiting, keep doing the steps that do not depend on the answer. A blocked gate is written down, not worked around.
- Never ask the same thing twice: answers go to `design_state.md` section 0/1 and to the Project Context of `AGENTS.md`.

## 4. What counts as done

- A gate closes on a measurement that exists as a file or a quoted number: `check_and_save` error count, an audit verdict, a `spec_check.py check` table, a history name with its point logs read, a PNG that was looked at. "Should work" and "simulation finished" close nothing.
- **The Virtuoso cell is the design.** A sweep on a hand-edited or generated netlist is exploration: fast, useful, `UNCHECKED`. Before any number is reported as a result: write the sizes into the cell, export a fresh netlist from the cell, re-measure from that netlist (gate S6.2). If the two disagree, the cell wins and the difference is a finding.
- A `PASS` exists only at the conditions that were run. Nominal only is "nominal PASS, corners NOT RUN".

## 5. Stuck: three failed tries, or "the spec cannot be met"

Three logged tries in a row that did not help: `ESCALATE`. The same gate open for 5 turns, or 4 new scripts without closing it: `STALLED`. A try logged `--kept yes` buys two more turns, at most three times. Twice the budget: `STOP`.

- **`STALLED`: go down its list and act on the first line that is true.** (1) a result you already have meets every hard limit → close the gate with it; (2) the gate does not apply → `skip` or `exception`; (3) a tool fails → fallback, then the exact error to the user; (4) the numbers miss a limit → one more try that changes a fixed assumption; (5) none of these → ask the user. Lines 1–4 are your decision. Asking is the last line, not the first.
- **`STOP`: one action, then end the turn:** `gate` with a passing result, `skip`, or ask the user; once the user answers, record it with `design_flow.py decide --gate <ID> --user "<choice>"` to unlock the gate.
- **A metric that is only minimised or maximised has no limit.** It cannot keep a gate open: the first point that meets the hard limits closes S3.2 or S6.1; a better point is the work of S8.

When the numbers miss a limit (line 4):

1. **List what you kept fixed** (section 5d): device flavour and L; finger geometry; bias scheme (voltage-defined drifts over corners, current-defined does not); load and its definition; supply and headroom split; topology; measurement definition; parasitic estimates. A limit found with one of these frozen is the limit of that choice, not of the technology. A row is reviewed only when its alternative was computed or simulated once and the number is written down.
2. **Bound it with a calculator before more simulation**: `analog_calc.py ftlimit`, `analog_calc.py dcpath`, the card's "Key equations". If the bound says the spec is reachable, a fixed assumption is wrong; change the cheapest one first.
3. **Read the card again**: "Debug table", "When to use this topology", "Trade-offs".
4. **Then ask**, with 2–3 options and the measured cost of each: relax which spec to what value / how much more power or area / which topology.

Do not write "physical limit" or "not achievable" before steps 1–3 are recorded. A fourth sweep of the same knobs on a finer grid is the signal to escalate. A hand-design prediction that misses a limit is also a result: log it and escalate; do not replace the hand design by simulation sweeps.

## 6. Unknown API, tool error, or a result that looks wrong

1. Look the symptom up in the troubleshooting table of `virtuoso-design-sim` and apply the listed action once.
2. Use the wrapper before raw SKILL: `vb_helpers.py` functions and the skill scripts already hold the verified call order (session always closed, result read back). Hand-written SKILL that opens a Maestro session and does not close it blocks the next call.
3. A function or option name you are not sure of: `virtuoso-bridge skill-find <word>` then `skill-info <function>`. Never guess a name; never report "this version cannot do it" without that lookup.
4. Two failed attempts on the same step: stop, take the documented fallback (for example the standalone Spectre path instead of Maestro), record the gate evidence with the path used, and tell the user the exact error text.
5. A number that is too good, zero spread, or identical across corners is `INVALID` until the bench is proven: stimulus reaches the DUT pins, the model section really changed, the output expression is the intended one.

## 7. Work folder and legacy files

- One script per purpose. To try another value, add a parameter to the existing script; do not write `opt7.py` next to `opt6.py`. List the scripts and result files in use in section 8 of `design_state.md`.
- No calculation in the chat or in ad-hoc code when a calculator has the formula: `analog_calc.py`, `serdes_calc.py`, `spec_check.py` (MCP `run_tool` when offered).
- Files that are older than `design_state.md`, or not listed in its section 8, are **legacy**: earlier attempts made without these rules. Read them only for facts (cell names, a model path), never copy their code, numbers or naming habits, and do not delete them unless the user asks.
- Private data (PDK model paths, site host names, device sizes copied from a reference) stays in the work folder; it does not go into shared notes or skills.

## 8. Status block (end of a turn, or when the user asks)

```text
Stage: S<n> <name> (<closed>/<total> gates)
Done since last report: <what was measured or built, with the numbers>
Result now: <metric = value vs limit, at which conditions>; NOT RUN: <what has no data>; ASSUMED / rule exceptions: <list or none>
Next: <the gate that `design_flow.py next` prints>
Need from you: <the open decision, with options> | nothing
```
Say "nominal only" when corners are not run. Never list a plan item as done.

## 9. Before saying "done"

- [ ] `design_flow.py next` prints "all gates closed", or every open gate is named in the report.
- [ ] Every number in the report comes from a netlist exported from the saved cell.
- [ ] All `spec.json` conditions ran, each point log was read, the worst-case table is pasted in section 6.
- [ ] `ASSUMED` rows and `NOT RUN` gates are listed for the user.
- [ ] No Maestro session left open in edit mode; no script left running.

## 10. A circuit that fits no card, no calculator or no label

Cards, calculators and recognition tools cover common circuits; the user's circuit may be none of them. They aid your judgement, they do not limit it.

1. **Read the circuit before choosing a card.** `netlist_anatomy.py show`, `nets`, `roles`, `constraints` on the exported netlist. Write how it works in three lines in section 2: the signal path, what sets each bias, what closes each loop. If you cannot write them, read more before changing a size.
2. **A tool that lists nothing has not proven that nothing is there.** `roles` prints the devices it could not label and `constraints` prints the devices it could not pair: name their role yourself from their nets. A label says how devices are wired, not what they do.
3. **Take the method from the closest card, never its numbers.** The order of the steps, the bench and the debug questions carry over; typical values, ranges and worked examples belong to that card's circuit. A value you borrow is a proposal: mark it `ASSUMED`.
4. **No calculator subcommand for this circuit:** use the general ones (`analog_calc.py nodal`, `dcpath`, `feedback`, `gmid`, `noise`, `pelgrom`) and write the equations you rely on in section 3, each with its assumption. Check the first result with one simulation before building on it.
5. **A gate whose usual proof has no meaning here** (a DC operating point of an oscillator, a mismatch run of a purely digital block): give the equivalent proof for this circuit and say so in the evidence, or `skip` it with the reason. Do not force the circuit into the proof of another circuit.
6. **A rule that does not fit:** write it down, do not only say it: `design_flow.py exception --rule "<rule or gate>" --why "<why it does not fit this circuit>" --instead "<what you did instead>"`. `next` and `status` then print it; name it in every report. Ask the user first when the exception changes a result. Rules that protect the user's data and designs (writable library, no overwrite, corners, honest status) and the user's own fixed rules get no exception without the user's yes.
