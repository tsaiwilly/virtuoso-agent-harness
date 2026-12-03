#!/usr/bin/env python3
"""Design-flow tracker: says which stage the design is in and the ONE next step (no bridge, standard library only).

The state lives in <work folder>/design_state.md, so it survives a new chat and a compacted context.

  design_flow.py init   --dir <work> --cell <cell> [--lib <lib>] [--mode design|verify]   create the state file (never overwrites)
  design_flow.py next   [--dir <work>]                         current stage, next gate, how to do it, what to ask, warnings
  design_flow.py gate   <ID> --evidence "<file or one line>"   close a gate (earlier gates must be closed first)
  design_flow.py skip   <ID> --reason "<why>"                  close a gate as NOT RUN (it stays visible in the report)
  design_flow.py reopen <ID> --reason "<why>"                  reopen this gate and every later one (spec or cell changed)
  design_flow.py decide [--gate <ID>] --user "<choice>"        record the user's choice on an open gate (resets its stall budget once)
  design_flow.py log    --change "<one knob>" --why "<hypothesis -> expected direction>" --result "<numbers>" --kept yes|no
  design_flow.py note   "<what is running now / where the results are>"
  design_flow.py status [--dir <work>]                         short progress block for the user
"""
import argparse
import csv
import datetime
import json
import locale
import os
import re
import subprocess
import sys
import time

STATE = "design_state.md"
SIDE = ".design_flow.json"     # bookkeeping of this tool: creation time, which gate has been next since when, how many turns
STAGES = {
    "S1": "Spec", "S2": "Topology", "S3": "Hand design", "S4": "Build and prove the bench", "S5": "Nominal measurement",
    "S6": "Tune", "S7": "Corners and mismatch", "S8": "Right-size", "S9": "Report",
}
# (gate id, title written in design_state.md, how to do it)
GATES = [
    ("S1.1", "target recorded: library, DUT cell, tb cell, edit mode, bridge profile",
     "Inspect first (virtuoso-control skill): `virtuoso-bridge status`, list the libraries and cells. Ask the user only what cannot be "
     "inspected: writable library, DUT cell name, edit in place or copy to which name. Write the answers in '0. Target' and in the "
     "Project Context of AGENTS.md."),
    ("S1.2", "spec.json written: unit, limit, conditions and measurement definition for every metric",
     "Copy <skill>/templates/spec_example.json to spec.json in the work folder (its numbers are placeholders, not requirements). "
     "One row per metric in section 1: source `user` for a value the user gave; a value the user did not give: propose one from the "
     "block card ('Typical specs and limits') and mark it ASSUMED. Limits belong to the user and differ per project."),
    ("S1.3", "supply rails (normal/low/high per source) and >= 17 corners confirmed",
     "Existing Maestro corners first: `vb.read_maestro_corners_and_vars` (virtuoso-design-sim skill). None: ask the user (normal, low, high) "
     "for every voltage source of the testbench, then `netlist_tool.py pvt17 --rail VAR=NOM,LOW,HIGH ... --out corners17.json` and put "
     "the corner names in the `conditions` list of spec.json."),
    ("S1.4", "user confirmed the ASSUMED limits and which spec may be traded first",
     "Ask once, at most 3 questions, each with 2-4 options and your recommended option first: (1) are the ASSUMED limits right "
     "(show each proposed value and what a tighter or looser one costs; ask what the block is used for when that decides a limit), "
     "(2) which spec may be relaxed first if they conflict, (3) what to minimise (power, area, noise). "
     "Confirmed rows become source `user`; rows the user left open stay ASSUMED and are listed in every report."),
    ("S2.1", "topology chosen with a one-sentence reason; rejected alternatives noted",
     "Read 'When to use this topology' in the block card (`skill_search.py search <block> topology`). Fill section 2. "
     "No card fits, or the topology is the user's own: say so, write how it works in three lines (signal path, what sets each "
     "bias, what closes each loop), and take only the method from the closest card, not its numbers."),
    ("S3.1", "PDK device names, pins and CDF inspected; gm/ID table available or marked EKV",
     "virtuoso-design-sim skill: `inspect_cell_info.py --lib <pdk lib> --cell <device> --sizing` for every device type used. "
     "`gmid_lut.py netlist|build|show` for the table (first use of this PDK)."),
    ("S3.2", "sizing table from the calculators; predicted specs and headroom pass",
     "Follow 'Sizing procedure' in the block card with `analog_calc.py` / `serdes_calc.py`; headroom with `analog_calc.py dcpath`. "
     "Fill section 3 (device table + predicted metrics). No mental arithmetic. No card or no calculator for this circuit: write "
     "the equations you use (general tools: `analog_calc.py nodal`, `dcpath`, `feedback`, `gmid`, `noise`), state every assumption, "
     "and check the first numbers with one simulation. The prediction still misses a spec after two "
     "sizing passes: that IS the result. Record both passes with `design_flow.py log`, start no simulation sweep, and do the "
     "ESCALATE steps (what was kept fixed -> bound with a calculator -> ask the user)."),
    ("S4.1", "DUT built from PDK devices: check_and_save 0 errors, audits clean, PNG looked at",
     "Load the virtuoso-design-sim skill and read `references/dut_and_symbol.md`. Supplies, ground and bias are PINS; no source, load or gnd "
     "symbol inside the DUT. Then `audit_dut.py`, `schematic_layout_check.py audit`, `export_view_image.py` and read the PNG."),
    ("S4.2", "symbol and separate tb_<cell> built: sources, loads and probes only in the testbench",
     "`symbol_gen.py`, then the bench from `references/testbench_recipes.md` (virtuoso-design-sim skill). Export the PNG of both and read it."),
    ("S4.3", "fresh netlist exported from the cell: pin order, rails, stimulus, load and models checked",
     "Export the netlist of tb_<cell> now (not an older file) and run `netlist_tool.py info <input.scs>`."),
    ("S4.4", "bias proven: DC operating point matches the hand design (op_table), or each phase / the steady state of a clocked or oscillating block",
     "Static circuit: DC run, then `op_table.py --op <raw dir> --expect expected_id.csv`. Clocked, switched or oscillating circuit: "
     "it has no single DC point; prove each phase (reset, evaluate, hold) or the periodic steady state (start-up, amplitude, common "
     "mode) with a transient and read the PNG. A miss on a proven bench is a design finding: `reopen S3.2`."),
    ("S5.1", "nominal run valid (logs read) and judged: results CSV, spec_check check and pred",
     "Maestro (`create_and_run_maestro.py`) or `run_spectre.py`. Read the point logs (`vb.maestro_point_logs` / spectre.out: 0 errors). "
     "`results_to_csv.py` -> `spec_check.py check --spec spec.json results.csv`, then `spec_check.py pred`."),
    ("S5.2", "plot of the key waveform or curve looked at (PNG)",
     "`wave_plot.py bode|tran|eye|hist ... --out <file>.png`, then read the PNG: is the measured number the feature you meant?"),
    ("S6.1", "every nominal FAIL fixed or escalated to the user; every try is in the iteration log",
     "One knob per try, from 'Device-by-device tuning' in the block card. Record each try with `design_flow.py log`. "
     "Sweeps on hand-edited netlists are exploration only (UNCHECKED). No FAIL at nominal: close this gate with the S5.1 table."),
    ("S6.2", "final sizes written into the Virtuoso cell; fresh netlist exported; nominal re-measured from it",
     "`vb.set_cdf_params` or design variables -> check_and_save -> export the netlist again -> rerun S5.1 on THAT netlist. "
     "Numbers from a netlist that the cell did not produce do not count."),
    ("S7.1", "all spec.json conditions (>= 17 corners) run from the cell; every point log ok",
     "Maestro: `maestro_corners.py --matrix corners17.json` then run; or standalone: `netlist_tool.py corners` + `run_spectre.py`. "
     "Never a 3-corner shortcut."),
    ("S7.2", "spec_check worst-case table over all conditions: no FAIL",
     "`results_to_csv.py` -> `spec_check.py check`; paste the table into section 6. A FAIL: `reopen S6.1` and tune at the failing corner."),
    ("S7.3", "mismatch / Monte Carlo run with classic spectre, or skipped with a reason",
     "`references/spectre_standalone.md` (virtuoso-design-sim skill): dcmatch or montecarlo, classic spectre only; `spec_check.py yield`. "
     "No matching-sensitive spec: `skip S7.3 --reason ...`."),
    ("S7.4", "Maestro view holds the outputs, specs and all corners, or skipped with a reason",
     "`maestro_corners.py --show` lists what the view really contains. The user does not use Maestro: `skip S7.4 --reason ...`."),
    ("S8.1", "no THIN margin left; OVER margins reviewed for power and area",
     "`spec_check.py check`: fix THIN first, then trade OVER (> 3x target margin) with `spec_check.py sens`. Any size change: `reopen S6.2`."),
    ("S9.1", "report delivered: verdict, worst-case table, final sizes, files, NOT RUN list",
     "`design_flow.py status` gives the skeleton. Add the limiting corner, the final W/L/ID table, cell names, CSV/PNG/history paths."),
]
ORDER = [g[0] for g in GATES]
TITLE = {g[0]: g[1] for g in GATES}
HOW = {g[0]: g[2] for g in GATES}
VERIFY_SKIPS = ("S2.1", "S3.2", "S6.1", "S6.2", "S8.1")   # an existing design that is only checked, not changed
GATE_LINE = re.compile(r"^- \[( |x|X|~)\] (S\d\.\d)\b(.*)$")
FILE_TOKEN = re.compile(r"[\w./\\:-]+\.(?:csv|png|json|scs)\b")   # result files that must really exist
MAX_SCRIPTS = 30
STALL_TURNS = 5        # `next` asked in this many turns while the same gate stayed open
STALL_GAP = 600        # seconds: `next` calls closer together than this are the same turn
STALL_SCRIPTS = 4      # new .py files in the work folder since that gate became the next step
MAX_DECISIONS = 2      # at most two user-decision resets on the same open gate before it must close, skip, or reopen earlier
TRY_GATES = ("S3.2", "S6.1", "S8.1")       # gates that are reached by trying: every try belongs in the iteration log
CLAIM = re.compile(r"physical (?:limit|frontier)|frontier|not achievable|cannot (?:meet|reach)|impossible|"
                   r"物理極限|物理极限|做不到|無法達|无法达", re.I)
ESCALATE_STEPS = """  1. Write every FIXED assumption in section '5d. Fixed assumptions' (device flavour, L, finger geometry, bias scheme, load,
     supply and headroom, topology, measurement definition, parasitic estimate).
  2. Change the cheapest fixed assumption once: calculator first, then one simulation.
  3. Read 'Debug table' and 'When to use this topology' in the block card again; check the technology limit (`analog_calc.py ftlimit`).
  4. Still failing: ask the user with 2-3 options, each with its measured cost (relax which spec / more power or area / other topology).
  Do not report 'physical limit' before steps 1-3 are written in design_state.md."""
ESCALATE = "ESCALATE: 3 tries in a row did not help. Stop tuning these knobs.\n" + ESCALATE_STEPS
STALLED = """STALLED: {gate} has been the next step for {turns} turn(s){age}; {scripts} new script(s) since then. More of the same will not close it.
  Go down this list and act on the FIRST line that is true. Do not write another script or start another sweep before that.
  1. A result you already have (measured or predicted) meets every hard limit of this gate
       -> close the gate with it now: design_flow.py gate {gate} --evidence "<that result>". A better point is not needed here; that is S8.
  2. The gate has no meaning for this circuit, or the user said to leave it out
       -> design_flow.py skip {gate} --reason "..."   (an equivalent proof instead: design_flow.py exception ...).
  3. A tool or an API call is what fails -> the documented fallback once, then show the user the exact error text.
  4. The numbers miss a limit -> ONE more try, and it must change a FIXED assumption of section '5d. Fixed assumptions'
       (device flavour, L, bias scheme, load, topology, measurement definition), not the same knobs on a finer grid. One run, then `log` it.
  5. None of the above closes it -> ask the user: what blocks {gate} in one line, 2-3 options, the measured cost of each. Then end the turn.
  You decide lines 1-4 yourself. Only line 5 goes to the user."""
STOP = """STOP: {gate} has been the next step for {turns} turn(s){age}; {scripts} new script(s) since then. Analysis is over for this gate.
  In this turn do exactly ONE of these three, then end the turn:
  (a) a result that meets every hard limit exists -> design_flow.py gate {gate} --evidence "<that result>"
  (b) the gate does not apply -> design_flow.py skip {gate} --reason "..."
  (c) otherwise -> ask the user: what blocks {gate} in one line, 2-3 options, the measured cost of each; once the user answers, record it with design_flow.py decide --gate {gate} --user "<what the user chose>"
  No new script, no new sweep, no new model, no further reading."""
UNSOURCED = ("spec.json has {0} limit(s), but section '1. Spec summary' names the source of only {1}. Every limit is the user's decision: "
             "add one row per metric with source `user` (the user gave or confirmed it) or `ASSUMED` (your proposal from the block card), "
             "then ask the user about the ASSUMED ones with options.")
INTAKE = """No design_state.md in '{d}'.
  A single question, a read-only check or one command needs no state file: just do it.
  Multi-step work (build, size, tune, verify a circuit):
  1. Inspect, do not ask: `virtuoso-bridge status`; libraries and cells; an existing schematic, testbench or Maestro view.
  2. Ask the user only what inspection cannot tell (one round, <= 3 questions, options with your recommendation first):
     writable library and cell name; edit in place or copy; the limits of the specs that matter; supply rails (normal/low/high).
  3. `design_flow.py init --dir <work folder> --cell <cell>` (add `--mode verify` when the design itself must not change),
     then `design_flow.py next`.
  Work already in flight without a state file: init, then close in order only the gates you can prove now (a result file,
  a fresh read of the cell). The first gate you cannot prove is the next step. Older scripts and numbers are legacy."""


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def quoted(path):
    return f'"{path}"' if " " in path else path


def template_path():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", STATE)


def gates_block(mode="design"):
    lines = ["## Gates (change only with `design_flow.py gate | skip | reopen`; the first open gate is the next step)"]
    for gid, title, _ in GATES:
        if mode == "verify" and gid in VERIFY_SKIPS:
            lines.append(f"- [~] {gid} {title} | NOT RUN: verification-only task, the design is not changed")
        else:
            lines.append(f"- [ ] {gid} {title}")
    return lines


class StateError(Exception):
    """design_state.md cannot be used as it is; the message says what to do."""


class State:
    def __init__(self, folder):
        self.folder = folder
        self.path = os.path.join(folder, STATE)
        with open(self.path, "rb") as fh:
            data = fh.read()
        marked = data[:2] in (b"\xff\xfe", b"\xfe\xff")
        try:
            if marked or b"\x00" in data:
                raise UnicodeDecodeError("utf-8", data, 0, 2, "UTF-16")
            raw = data.decode("utf-8")
        except UnicodeDecodeError:
            # Written by a shell or editor that did not use UTF-8. PowerShell 5.1: `Out-File` and `>` write UTF-16 with a
            # byte order mark, `Set-Content` writes the code page of the machine.
            if marked or b"\x00" in data:
                tries, how = (["utf-16"] if marked else ["utf-16-le", "utf-16-be"]), "UTF-16"
            else:
                tries, how = (["mbcs"] if os.name == "nt" else [locale.getpreferredencoding(False)]), "the code page of this machine"
            raw = None
            for enc in tries:
                try:
                    raw = data.decode(enc)
                except (UnicodeDecodeError, LookupError):
                    continue
                if "\x00" not in raw and "\ufffd" not in raw:
                    break
                raw = None                             # a wrong guess shows as NUL characters: never write that back
            if raw is None:
                raise StateError(f"{self.path} is not UTF-8 text. Save it as UTF-8 (PowerShell 5.1: Set-Content -Encoding UTF8) and run again.")
            with open(self.path + ".bak", "wb") as fh:  # the bytes as they were, in case the guess was wrong
                fh.write(data)
            with open(self.path, "w", encoding="utf-8", newline="") as fh:
                fh.write(raw)
            print(f"NOTE   {self.path} was not UTF-8 (read as {how}); it is UTF-8 now, the original is in {STATE}.bak. Save it as UTF-8.")
        self.eol = "\r\n" if "\r\n" in raw else "\n"
        self.lines = raw.replace("\r\n", "\n").split("\n")

    def save(self):
        with open(self.path, "w", encoding="utf-8", newline="") as fh:
            fh.write(self.eol.join(self.lines))

    def gates(self):
        """{gate id: (line index, mark, rest of line)} for the gate lines present in the file."""
        out = {}
        for i, line in enumerate(self.lines):
            m = GATE_LINE.match(line)
            if m and m.group(2) in TITLE and m.group(2) not in out:
                out[m.group(2)] = (i, m.group(1).lower(), m.group(3).strip())
        return out

    def section(self, heading_start):
        """(first, last+1) line indexes of the body of the section whose heading starts with the given text."""
        start = next((i for i, ln in enumerate(self.lines) if ln.startswith(heading_start)), None)
        if start is None:
            return None
        end = next((i for i in range(start + 1, len(self.lines)) if self.lines[i].startswith("## ")), len(self.lines))
        return start + 1, end

    def ensure_gates(self, mode="design"):
        if self.gates():
            return False
        at = next((i for i, ln in enumerate(self.lines) if ln.startswith("## ")), len(self.lines))
        self.lines[at:at] = gates_block(mode) + [""]
        return True

    def set_note(self, text):
        line = f"- {now()}: {text}"
        sec = self.section("## Now")
        if sec is None:
            at = next((i for i, ln in enumerate(self.lines) if ln.startswith("## ")), len(self.lines))
            self.lines[at:at] = ["## Now (one line: what is running or decided, where the results are)", line, ""]
            return
        body = [i for i in range(*sec) if self.lines[i].startswith("- ") and not self.lines[i].startswith("- State created")]
        if body:
            self.lines[body[0]] = line
            for i in reversed(body[1:]):
                del self.lines[i]
        else:
            self.lines.insert(sec[0], line)

    def note(self):
        sec = self.section("## Now")
        if sec is None:
            return ""
        return next((self.lines[i][2:] for i in range(*sec)
                     if self.lines[i].startswith("- ") and not self.lines[i].startswith("- State created")), "")

    def now_text(self):
        sec = self.section("## Now")
        return "" if sec is None else " ".join(self.lines[i] for i in range(*sec))

    def created(self):
        """When this state began: the 'State created' line, else the tool's own record, else the file creation time
        (the line is often lost when the file is edited by hand)."""
        for ln in self.lines:
            m = re.match(r"- State created: (\d{4}-\d{2}-\d{2} \d{2}:\d{2})", ln)
            if m:
                return datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").timestamp()
        side = side_load(self.folder)
        if side.get("created"):
            return float(side["created"])
        try:
            return os.path.getctime(self.path)
        except OSError:
            return None

    def last_gate_time(self):
        """Time stamp of the newest closed gate: since then the first open gate has been the next step."""
        stamps = [m.group(1) for ln in self.lines if GATE_LINE.match(ln)
                  for m in [re.search(r"\((\d{4}-\d{2}-\d{2} \d{2}:\d{2})\)\s*$", ln)] if m]
        return datetime.datetime.strptime(max(stamps), "%Y-%m-%d %H:%M").timestamp() if stamps else None

    def assumptions_filled(self):
        sec = self.section("## 5d.")
        if sec is None:
            return False
        for i in range(*sec):
            cells = [c.strip() for c in self.lines[i].strip().strip("|").split("|")]
            if self.lines[i].startswith("|") and len(cells) >= 2 and cells[1] and not re.match(r"^(-+|value now)$", cells[1]):
                return True
        return False

    def tries(self):
        _, rows = self.log_rows()
        return sum(1 for i in rows if not re.match(r"^\|\s*0\s*\|", self.lines[i]))

    def log_rows(self):
        sec = self.section("## 5. Iteration log")
        if sec is None:
            return None, []
        rows = [i for i in range(*sec) if self.lines[i].startswith("|") and not re.match(r"^\|\s*(#|-)", self.lines[i])]
        return sec, rows

    def failed_streak(self):
        _, rows = self.log_rows()
        streak = 0
        for i in reversed(rows):
            cells = [c.strip().lower() for c in self.lines[i].strip().strip("|").split("|")]
            if len(cells) >= 5 and cells[4] in ("no", "n"):
                streak += 1
            else:
                break
        return streak

    def unfilled_target(self):
        sec = self.section("## 0. Target")
        if sec is None:
            return []
        out = []
        for i in range(*sec):
            ln = self.lines[i].strip()
            if not ln.startswith("- ") or ln.startswith("- (optional)"):
                continue
            value = ln.split("):", 1)[1] if "):" in ln else ln.split(":", 1)[-1]   # the part after the field label
            if re.search(r"`<[^`]*>`", value):                                     # a template placeholder is still there
                out.append(re.sub(r"\s*\(.*", "", ln[2:]).split(":")[0].strip())
        return out

    def assumed(self):
        sec = self.section("## 1. Spec summary")
        return 0 if sec is None else sum(1 for i in range(sec[0], sec[1]) if self.lines[i].startswith("|") and "ASSUMED" in self.lines[i]
                                         and not re.match(r"^\|\s*metric", self.lines[i]))

    def exceptions(self):
        """Rows of '5e. Rule exceptions' as (rule, why, instead)."""
        sec = self.section("## 5e. Rule exceptions")
        out = []
        for i in range(*(sec or (0, 0))):
            cells = [c.strip() for c in self.lines[i].strip().strip("|").split("|")]
            if self.lines[i].startswith("|") and not re.match(r"^\|\s*(rule or gate|-)", self.lines[i]) and len(cells) >= 3 and cells[0]:
                out.append(tuple(cells[:3]))
        return out

    def decisions(self):
        """Rows of '5f. User decisions' as (gate, decision, date)."""
        sec = self.section("## 5f. User decisions")
        out = []
        for i in range(*(sec or (0, 0))):
            cells = [c.strip() for c in self.lines[i].strip().strip("|").split("|")]
            if self.lines[i].startswith("|") and not re.match(r"^\|\s*(gate|-)", self.lines[i]) and len(cells) >= 3 and cells[0]:
                out.append(tuple(cells[:3]))
        return out

    def objectives(self):
        """Metrics of spec.json that are only minimised or maximised: no limit, so no value of them fails a gate."""
        try:
            with open(os.path.join(self.folder, "spec.json"), encoding="utf-8-sig") as fh:
                metrics = json.load(fh).get("metrics") or []
            return [f"{m['name']} ({m['objective']})" for m in metrics if m.get("objective") and "min" not in m and "max" not in m]
        except (OSError, ValueError, AttributeError, TypeError, KeyError):
            return []

    def unsourced(self):
        """(limits in spec.json, rows of section 1 that say where the limit came from) when some limit has no source, else None.
        A limit is the user's decision: one that nobody marked `user` or `ASSUMED` was set silently."""
        try:
            with open(os.path.join(self.folder, "spec.json"), encoding="utf-8-sig") as fh:
                metrics = sum(1 for m in json.load(fh).get("metrics") or [] if "min" in m or "max" in m)
        except (OSError, ValueError, AttributeError, TypeError):
            return None
        sec = self.section("## 1. Spec summary")
        sourced = 0
        for i in range(*(sec or (0, 0))):
            cells = [c.strip() for c in self.lines[i].strip().strip("|").split("|")]
            if self.lines[i].startswith("|") and not re.match(r"^\|\s*(metric|-)", self.lines[i]) \
                    and re.search(r"(?i)\buser\b|ASSUMED", cells[-1]):
                sourced += 1
        return (metrics, sourced) if metrics > sourced else None


def side_load(folder):
    try:
        with open(os.path.join(folder, SIDE), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def side_save(folder, data):
    try:
        with open(os.path.join(folder, SIDE), "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except OSError:
        pass                       # a read-only folder only loses the stall counter


SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "virtuoso-bridge-lite", "__pycache__", ".opencode", "simulation"}


def py_files(folder):
    """Python scripts inside the design folder (including subfolders, excluding tool/sim folders)."""
    out, seen = [], 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            seen += 1
            if f.endswith(".py"):
                out.append(os.path.join(root, f))
            if seen > 5000:
                return out
    return out


def fresh_since(folder):
    """Timestamp at or after every existing script in `folder`, so older scripts do not count against a reset budget."""
    mtimes = [time.time()]
    for p in py_files(folder):
        try:
            mtimes.append(os.path.getmtime(p))
        except OSError:
            pass
    return max(mtimes)


def track(st, gate, count, force=False, prompt=False):
    """Remember since when `gate` has been the next step and how many turns asked for it. Returns the record.
    force: the caller knows that this is a new design turn; prompt: a new user message arrived (even an unrelated or
    tool-free one), advancing `seq` so `decide` can verify a real user reply arrived after STOP."""
    side = side_load(st.folder)
    changed = False
    if not side.get("created"):
        side["created"] = st.created() or time.time()
        changed = True
    if side.get("gate") != gate:
        side.update(gate=gate, since=st.last_gate_time() or time.time(), turns=0, counted=0, credit=0,
                    decided="", decisions=0, stop_seq=None, decide_seq=None)
        changed = True
    counted_turn = False
    if count and (force or time.time() - float(side.get("counted") or 0) >= STALL_GAP):    # calls close together are one turn
        side.update(turns=int(side.get("turns", 0)) + 1, counted=time.time())
        counted_turn = True
        changed = True
    if prompt or counted_turn:
        side["seq"] = int(side.get("seq", 0)) + 1
        changed = True
    if changed:
        side_save(st.folder, side)
    return side


def stall(st, side):
    """(turns, hours, new scripts, level) when the open gate is stalled, else None. Level 1: decide by the list.
    Level 2: stop. A try logged as kept buys two more turns and scripts, at most three times: progress extends the
    budget, it cannot make it endless."""
    since = float(side.get("since") or time.time())
    scripts = 0
    for p in py_files(st.folder):
        try:
            scripts += os.path.getmtime(p) > since
        except OSError:
            pass
    turns = int(side.get("turns", 0))
    extra = 2 * min(3, int(side.get("credit", 0)))
    hours = max(0.0, (time.time() - since) / 3600.0)
    if turns >= 2 * STALL_TURNS + extra or scripts >= 2 * STALL_SCRIPTS + extra:
        return turns, hours, scripts, 2
    if turns >= STALL_TURNS + extra or scripts >= STALL_SCRIPTS + extra:
        return turns, hours, scripts, 1
    return None


def register(st):
    """Write the path of this state file into the 'Design state file(s)' line of the nearest AGENTS.md, in the work
    folder or above it, so that a new chat finds it. Only that one line is touched. Returns the AGENTS.md path when it was changed."""
    folders = [os.path.abspath(st.folder)]
    for _ in range(4):
        folders.append(os.path.dirname(folders[-1]))
    for folder in dict.fromkeys(folders):
        agents = os.path.join(folder, "AGENTS.md")
        if not os.path.isfile(agents):
            continue
        try:
            rel = os.path.relpath(os.path.abspath(st.path), folder).replace("\\", "/")
            with open(agents, encoding="utf-8", newline="") as fh:
                raw = fh.read()
        except (OSError, ValueError):
            return None
        if "/" not in rel:
            rel = "./" + rel               # the bare file name is already in the wording of the line itself
        eol = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.replace("\r\n", "\n").split("\n")
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("- ") and ("Design state file" in ln or "設計進度檔" in ln):
                if re.search(r"(?<![\w./\\-])" + re.escape(rel) + r"(?![\w.-])", ln):
                    return None
                placeholder = "`<written by design_flow.py init>`"
                lines[i] = ln.replace(placeholder, f"`{rel}`") if placeholder in ln else ln.rstrip() + f"; `{rel}`"
                try:
                    with open(agents, "w", encoding="utf-8", newline="") as fh:
                        fh.write(eol.join(lines))
                except OSError:
                    return None
                return agents
        return None
    return None


def find_states(folder):
    found = []
    for name in sorted(os.listdir(folder)):
        sub = os.path.join(folder, name)
        if os.path.isdir(sub) and not name.startswith(".") and os.path.isfile(os.path.join(sub, STATE)):
            found.append(name)
    return found


def load(folder):
    if not os.path.isfile(os.path.join(folder, STATE)):
        print(INTAKE.format(d=folder))
        subs = find_states(folder) if os.path.isdir(folder) else []
        if subs:
            print("  Found a state file in: " + ", ".join(subs) + "  -> pass --dir <that folder>")
        return None
    st = State(folder)
    if not st.gates():
        print(f"{st.path} has no gate list (older template). Run: design_flow.py init --dir {quoted(folder)} --cell <cell>   (adds it, keeps the rest)")
        return None
    return st


def file_exists(folder, token):
    """True when the named file exists: as given, relative to the work folder, or anywhere below the work folder."""
    if any(os.path.exists(os.path.join(base, token)) for base in (folder, os.getcwd(), "")):
        return True
    name = os.path.basename(token.replace("\\", "/"))
    seen = 0
    for _, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        if name in files:
            return True
        seen += len(files)
        if seen > 50000:
            break
    return False


def first_open(gates):
    return next((g for g in ORDER if g in gates and gates[g][1] == " "), None)


def skip_reason(rest):
    """The reason of a NOT RUN gate line, without the time stamp."""
    return re.sub(r" [(][0-9: -]+[)]$", "", rest.split("NOT RUN:")[-1].strip())


def hygiene(st):
    out = []
    try:
        scripts = [f for f in os.listdir(st.folder) if f.endswith(".py")]
    except OSError:
        return out
    if len(scripts) > MAX_SCRIPTS:
        newest = sorted(scripts, key=lambda f: os.path.getmtime(os.path.join(st.folder, f)), reverse=True)[:3]
        out.append(f"{len(scripts)} .py files in the work folder. Do not write another variant: edit one of the newest "
                   f"({', '.join(newest)}) and add a parameter; list the ones in use in '8. Active files'.")
    created = st.created()
    parent = os.path.dirname(os.path.abspath(st.folder))
    if created:
        sec = st.section("## 8. Active files")
        active = " ".join(st.lines[i] for i in range(*sec)) if sec else ""
        old = 0
        for folder in {os.path.abspath(st.folder), parent}:
            try:
                old += sum(1 for f in os.listdir(folder)
                           if f.endswith((".py", ".scs", ".csv")) and f not in active
                           and os.path.getmtime(os.path.join(folder, f)) < created)
            except OSError:
                pass
        if old:
            out.append(f"{old} script/netlist/CSV files here are older than this design state and not listed in '8. Active files': "
                       "legacy. Read them for facts only; do not copy their code or numbers. Do not delete them unless the user asks.")
    return out


def cmd_init(a):
    os.makedirs(a.dir, exist_ok=True)
    path = os.path.join(a.dir, STATE)
    if os.path.isfile(path):
        st = State(a.dir)
        if st.ensure_gates(a.mode):
            st.save()
            print(f"{path} existed: gate list added, nothing else changed. Close the gates that already have evidence, in order.")
        else:
            print(f"{path} already exists: not changed. Run: design_flow.py next --dir {quoted(a.dir)}")
        agents = register(st)
        if agents:
            print(f"Recorded this state file in the Project Context of {agents}.")
        return 0
    with open(template_path(), encoding="utf-8") as fh:
        text = fh.read().replace("\r\n", "\n")
    text = text.replace("<cell name>", a.cell).replace("`<cell>` / `tb_<cell>`", f"`{a.cell}` / `tb_{a.cell}`")
    if a.lib:
        text = text.replace("`<lib>` / ", f"`{a.lib}` / ", 1)
    lines = text.split("\n")
    start = next(i for i, ln in enumerate(lines) if ln.startswith("## Gates"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("## "))
    lines[start:end] = gates_block(a.mode) + [""]
    lines = [ln.replace("- State created:", f"- State created: {now()}") if ln.startswith("- State created:") else ln for ln in lines]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    print(f"Created {path} ({a.mode} mode, {len(GATES)} gates).")
    side_save(a.dir, {"created": time.time()})
    agents = register(State(a.dir))
    print(f"Recorded this state file in the Project Context of {agents}." if agents else
          "No AGENTS.md with a 'Design state file(s)' line in or above this folder: note the path of this file where a new chat will find it.")
    return cmd_next(a)


def cmd_next(a):
    st = load(a.dir)
    if st is None:
        return 0
    gates = st.gates()
    done = sum(1 for g in gates.values() if g[1] != " ")
    nxt = first_open(gates)
    print(f"STATE  {st.path}")
    if st.note():
        print(f"NOW    {st.note()}")
    if nxt is None:
        skipped = [g for g in ORDER if g in gates and gates[g][1] == "~"]
        print(f"STAGE  all {len(gates)} gates closed. Deliver the S9 report (`design_flow.py status`).")
        if skipped:
            print("NOT RUN " + ", ".join(skipped) + "  -> list them in the report; they are not passed.")
        return 0
    cmd = getattr(a, "cmd", "")
    brief = cmd == "brief"
    is_prompt = bool(brief and getattr(a, "prompt", False))
    side = track(st, nxt, count=cmd == "next" or (brief and a.turn), force=brief and a.turn, prompt=is_prompt)
    stalled = stall(st, side)
    if stalled and stalled[3] == 2 and side.get("stop_seq") is None:
        side["stop_seq"] = int(side.get("seq", 0))
        side_save(st.folder, side)
    if stalled:                                                       # first, so that it is read before the routine lines
        age = "" if brief else f" ({stalled[1]:.1f} h)"
        print((STOP if stalled[3] == 2 else STALLED).format(gate=nxt, turns=stalled[0], age=age, scripts=stalled[2]))
    elif st.failed_streak() >= 3:
        print(ESCALATE)
    for_gate = [d for g, d, _ in st.decisions() if g == nxt]
    decided = for_gate[-1] if for_gate else (side.get("decided") if side.get("gate") == nxt else "")
    if decided:
        print(f"USER DECIDED: {decided}  -> carry out this choice on {nxt}, then close {nxt} with evidence.")
    if CLAIM.search(st.now_text()) and not st.assumptions_filled():
        print("CLAIM  'Now' states a limit, but '5d. Fixed assumptions' is empty. A limit found with choices frozen is the limit of "
              "those choices: fill 5d and bound the metric with a calculator before repeating it to the user.")
    stage = nxt[:2]
    print(f"STAGE  {stage} {STAGES[stage]}   ({done}/{len(gates)} gates closed)")
    for g in ORDER:
        if g in gates and g.startswith(stage) and not brief:
            mark = {"x": "done", "~": "NOT RUN", " ": "open"}[gates[g][1]]
            print(f"       {g} [{mark}] {TITLE[g]}")
    print(f"NEXT   {nxt} {TITLE[nxt]}")
    if not (stalled and stalled[3] == 2):                             # at the stop level the how-to would invite more work
        print(f"HOW    {HOW[nxt]}")
    if nxt in TRY_GATES:
        free = st.objectives()
        if nxt == "S8.1":
            print("GOAL   This is the stage for improving: remove every THIN margin first, then trade OVER margins"
                  + (f" and improve {', '.join(free)}" if free else "")
                  + ". It closes when no THIN margin is left and one more change gains less than it costs; say that in the evidence.")
        else:
            print("GOAL   This gate closes when every hard limit is met"
                  + (f". {', '.join(free)}: an objective without a limit, so any value passes here" if free else "")
                  + ". Take the first point that passes; a better one is the work of S8, not a reason to keep this gate open.")
        print(f"TRIES  {st.tries()} in the iteration log, {st.failed_streak()} failed in a row. Every sizing pass or simulation that "
              "tests a change is one line: design_flow.py log --change ... --why ... --result ... --kept yes|no")
    print(f"THEN   design_flow.py gate {nxt} --evidence \"<result file or one line of measured proof>\" --dir {quoted(a.dir)}")
    missing = st.unfilled_target()
    if missing:
        print("FILL   '0. Target' is incomplete: " + "; ".join(missing[:6]) + ". Inspect first; ask the user only what cannot be inspected.")
    confirm = gates.get("S1.4", (0, "x"))[1]          # " " still to ask, "~" the user left it out, "x" answered
    n = st.assumed() if confirm == " " else 0
    if n:
        print(f"ASK    {n} spec row(s) are ASSUMED: get the user's confirmation before S7 (gate S1.4).")
    if confirm == " " and st.unsourced():
        print("ASK    " + UNSOURCED.format(*st.unsourced()))
    if confirm == "~" and (st.assumed() or st.unsourced()):
        print("REPORT S1.4 is NOT RUN: some limits are not confirmed by the user. Do not ask again. Say \"limits not confirmed\" beside "
              "every PASS in a report. When the user confirms them: mark the rows `user`, then design_flow.py gate S1.4.")
    waiting = n or (confirm == " " and st.unsourced()) or missing or (stalled and stalled[3] == 2)
    if not waiting and stage != "S1":
        print("USER   No design choice is waiting for the user: decide sizes, bias and which passing point to take yourself, "
              "and write the reason in design_state.md. Safety questions (existing cell edit mode, which Virtuoso profile) still apply.")
    made = st.exceptions()
    if made:
        print(f"EXCEPT {len(made)} rule exception(s) on record, name them in the report: " + "; ".join(f"{r} -> {i}" for r, _, i in made[:4]))
    for w in hygiene(st):
        print("WARN   " + w)
    agents = register(st) if not brief else None
    if agents:
        print(f"NOTE   recorded this state file in the Project Context of {agents}.")
    return 0


def cmd_brief(a):
    """The same as `next`, shorter. Made for the turn hook, which puts it in front of the model at every user message;
    with --turn the call counts as one user turn. Prints nothing when the folder has no design state."""
    if not os.path.isfile(os.path.join(a.dir, STATE)):
        return 0
    return cmd_next(a)


def verdict(st, evidence):
    """(verdict, label) from spec_check.py when evidence names results CSV(s) and spec.json exists; else None.
    Every named CSV is checked (any FAIL or INVALID rejects), and multiple CSVs are merged before checking completeness."""
    spec_path = os.path.join(st.folder, "spec.json")
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isfile(spec_path) or not os.path.isfile(os.path.join(scripts_dir, "spec_check.py")):
        return None
    found_csvs, seen = [], set()
    for tok in FILE_TOKEN.findall(evidence):
        if not tok.lower().endswith(".csv") or tok.startswith("/") or "://" in tok:
            continue
        csv_path = next((p for p in (os.path.join(st.folder, tok), tok) if os.path.isfile(p)), None)
        if csv_path and os.path.abspath(csv_path) not in seen:
            seen.add(os.path.abspath(csv_path))
            found_csvs.append((tok, csv_path))
    if not found_csvs:
        return None
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import spec_check as sc
        spec = sc.load_spec(spec_path)
    except Exception:
        return None
    merged, checked = {}, []
    for tok, csv_path in found_csvs:
        try:
            with open(csv_path, newline="", encoding="utf-8-sig") as fh:
                hdr = [h.strip().lower() for h in (next(csv.reader(fh), None) or [])]
            if "metric" not in hdr or "value" not in hdr:
                continue
            res = sc.load_results(csv_path)
            rows, _ = sc.evaluate(spec, res)
        except Exception:
            return "INVALID", tok
        for _, _, x in rows:
            if x["status"] == "FAIL":
                return "FAIL", tok
        for _, _, x in rows:
            if x["status"] == "INVALID":
                return "INVALID", tok
        for m_name, conds in res.items():
            for c, val in conds.items():
                if str(val).strip().upper() not in ("", "NOT RUN", "NOTRUN") or c not in merged.get(m_name, {}):
                    merged.setdefault(m_name, {})[c] = val
        checked.append(tok)
    if not checked:
        return None
    _, worst = sc.evaluate(spec, merged)
    return sc.verdict(worst), (" + ".join(checked) if len(checked) > 1 else checked[0])


def cmd_gate(a):
    st = load(a.dir)
    if st is None:
        return 1
    gates = st.gates()
    gid = a.id.upper()
    if gid not in gates:
        print(f"ERROR: unknown gate {a.id}. Gates: {', '.join(ORDER)}")
        return 1
    evidence = " ".join(a.evidence.split())
    if len(evidence) < 6:
        print("ERROR: --evidence needs a result file or one line of measured proof (numbers, history name, check output).")
        return 1
    blocking = [g for g in ORDER[:ORDER.index(gid)] if g in gates and gates[g][1] == " "]
    if blocking:
        print(f"ERROR: {blocking[0]} is still open ({TITLE[blocking[0]]}). Do it first, or: design_flow.py skip {blocking[0]} --reason \"...\"")
        return 1
    if gid == "S1.4" and st.unsourced():
        print("ERROR: " + UNSOURCED.format(*st.unsourced()))
        return 1
    judged = verdict(st, evidence) if gid in ("S5.1", "S6.1", "S6.2", "S7.2", "S8.1") else None
    if judged and gid in ("S7.2", "S8.1") and judged[0].upper() != "PASS":
        print(f"ERROR: spec_check.py says {judged[0]} for {judged[1]}; {gid} needs PASS over every condition of spec.json. "
              + ("Some conditions have no data: run them first (S7.1)." if judged[0].upper().startswith("INCOMPLETE") else
                 "design_flow.py reopen S6.1 --reason \"<the failing metric and corner>\" and tune at that corner."))
        return 1
    for tok in FILE_TOKEN.findall(evidence):
        if tok.startswith("/") or "://" in tok:          # a path on the simulation host cannot be checked from here
            continue
        if not file_exists(st.folder, tok):
            print(f"ERROR: evidence file not found on this machine: {tok}\n"
                  "  Write or copy the result into the work folder first and give its path relative to that folder.\n"
                  "  A file that stays on the simulation host: give its full path there (it starts with /); keep the measured number in the evidence text.")
            return 1
    i = gates[gid][0]
    st.lines[i] = f"- [x] {gid} {TITLE[gid]} | evidence: {evidence} ({now()})"
    st.save()
    print(f"Closed {gid}." + (f" (spec_check.py on {judged[1]}: {judged[0]})" if judged else ""))
    if judged is None and gid in ("S7.2", "S8.1") and os.path.isfile(os.path.join(st.folder, "spec.json")):
        print("NOTE   no local results CSV in --evidence: export with results_to_csv.py and name the .csv here so spec_check.py can verify PASS.")
    return cmd_next(a)


def cmd_skip(a):
    st = load(a.dir)
    if st is None:
        return 1
    gates = st.gates()
    gid = a.id.upper()
    if gid not in gates:
        print(f"ERROR: unknown gate {a.id}. Gates: {', '.join(ORDER)}")
        return 1
    reason = " ".join(a.reason.split())
    if len(reason) < 6:
        print("ERROR: --reason must say why this gate does not apply or who decided to leave it out.")
        return 1
    st.lines[gates[gid][0]] = f"- [~] {gid} {TITLE[gid]} | NOT RUN: {reason} ({now()})"
    st.save()
    print(f"{gid} marked NOT RUN. It stays in the report as not verified.")
    return cmd_next(a)


def cmd_reopen(a):
    st = load(a.dir)
    if st is None:
        return 1
    gates = st.gates()
    gid = a.id.upper()
    if gid not in gates:
        print(f"ERROR: unknown gate {a.id}. Gates: {', '.join(ORDER)}")
        return 1
    reopened, skipped = [], []
    for g in ORDER[ORDER.index(gid):]:
        if g not in gates:
            continue
        # the gate that is named opens again even when it was skipped; a later NOT RUN gate stays NOT RUN and is listed
        if gates[g][1] == "x" or (g == gid and gates[g][1] == "~"):
            st.lines[gates[g][0]] = f"- [ ] {g} {TITLE[g]}"
            reopened.append(g)
        elif gates[g][1] == "~":
            skipped.append(f"{g} ({skip_reason(gates[g][2])})")
    st.set_note(f"reopened from {gid}: {' '.join(a.reason.split())}")
    st.save()
    nxt = first_open(st.gates())
    if nxt:
        side = side_load(st.folder)
        side.update(gate=nxt, since=fresh_since(st.folder), turns=0, counted=0, credit=0,
                    decided="", decisions=0, stop_seq=None, decide_seq=None)
        side_save(st.folder, side)
    print("Reopened: " + (", ".join(reopened) or "nothing (no closed gate from there on)") + ". Their old evidence no longer counts.")
    if skipped:
        print("CHECK  still NOT RUN: " + "; ".join(skipped) + ".\n"
              "       Does each reason still hold after this change? If one does not: design_flow.py reopen <that ID> --reason \"...\"")
    return cmd_next(a)


def cmd_decide(a):
    """Record what the user decided for an open gate and grant one fresh stall budget (requires a new user message after STOP, max 2/gate)."""
    st = load(a.dir)
    if st is None:
        return 1
    gates = st.gates()
    gid = a.gate.upper() if a.gate else first_open(gates)
    if not gid or gid not in gates:
        print(f"ERROR: {'unknown gate ' + str(a.gate) if a.gate else 'all gates are already closed'}.")
        return 1
    if gates[gid][1] != " ":
        print(f"ERROR: {gid} is not open. To work on it again: design_flow.py reopen {gid} --reason \"...\"")
        return 1
    cell = lambda s: " ".join(str(s).split()).replace("|", "/")   # noqa: E731
    text = cell(a.user)
    if len(text) < 4:
        print("ERROR: --user must record what the user chose or instructed.")
        return 1
    side = track(st, gid, count=False)
    cur_seq = int(side.get("seq", 0))
    stalled = stall(st, side)
    if stalled and stalled[3] == 2 and side.get("stop_seq") is None:
        side["stop_seq"] = cur_seq
        side_save(st.folder, side)
    used = int(side.get("decisions", 0))
    if used >= MAX_DECISIONS:
        print(f"ERROR: {MAX_DECISIONS} user decisions were already used on {gid}; close {gid} with evidence, skip it, "
              "or reopen an earlier gate if the spec or topology changed.")
        return 1
    if side.get("stop_seq") is not None and cur_seq <= int(side["stop_seq"]):
        print(f"ERROR: {gid} entered STOP in this turn: ask the user with 2-3 options first, end the turn, and run `decide` "
              "only after the user replies in the next message.")
        return 1
    if side.get("decide_seq") is not None and cur_seq <= int(side["decide_seq"]):
        print("ERROR: a user decision was already recorded in this turn; wait for a new message from the user.")
        return 1
    if (side.get("gate") == gid and side.get("decided") == text) or any(g == gid and d == text for g, d, _ in st.decisions()):
        print("ERROR: that user decision is already recorded for this gate; wait for a new answer from the user.")
        return 1
    sec = st.section("## 5f. User decisions")
    if sec is None:
        at = next((i for i, ln in enumerate(st.lines) if ln.startswith("## 6.")), len(st.lines))
        st.lines[at:at] = ["## 5f. User decisions (choices recorded with `design_flow.py decide`; listed in `status` and every report)",
                           "| gate | user's decision | date |", "|---|---|---|", ""]
        sec = st.section("## 5f. User decisions")
    table = [i for i in range(*sec) if st.lines[i].startswith("|")]
    st.lines.insert((table[-1] + 1) if table else sec[0], f"| {gid} | {text} | {now()} |")
    st.set_note(f"user decided on {gid}: {text}")
    st.save()
    side.update(gate=gid, since=fresh_since(st.folder), turns=0, counted=0, credit=0,
                decided=text, decisions=used + 1, stop_seq=None, decide_seq=cur_seq)
    side_save(st.folder, side)
    print(f"Recorded user decision #{used + 1}/{MAX_DECISIONS} for {gid}. Stall budget reset for this decision.")
    return cmd_next(a)


def cmd_log(a):
    st = load(a.dir)
    if st is None:
        return 1
    kept = "yes" if a.kept.lower() in ("yes", "y") else "no"
    cell = lambda s: " ".join(str(s).split()).replace("|", "/")   # noqa: E731
    sec, rows = st.log_rows()
    if sec is None:
        st.lines += ["", "## 5. Iteration log (one row per simulation)",
                     "| # | change (one knob) | hypothesis -> predicted direction | result | kept? | history |", "|---|---|---|---|---|---|"]
        sec, rows = st.log_rows()
    row = f"| {len(rows)} | {cell(a.change)} | {cell(a.why)} | {cell(a.result)} | {kept} | {cell(a.history or '')} |"
    table = [i for i in range(*sec) if st.lines[i].startswith("|")]
    st.lines.insert((table[-1] + 1) if table else sec[0], row)
    st.save()
    if kept == "yes":                      # recorded progress buys time on the open gate; it does not restart the clock
        side = side_load(st.folder)
        if side:
            side["credit"] = min(3, int(side.get("credit", 0)) + 1)
            side_save(st.folder, side)
    streak = st.failed_streak()
    print(f"Logged try #{len(rows)} (kept: {kept}). Failed tries in a row: {streak}.")
    if streak >= 3:
        print(ESCALATE)
    return 0


def cmd_exception(a):
    """A rule or a gate proof that does not fit this circuit: written down, so that the user and the next chat see it."""
    st = load(a.dir)
    if st is None:
        return 1
    cell = lambda s: " ".join(str(s).split()).replace("|", "/")   # noqa: E731
    rule, why, instead = cell(a.rule), cell(a.why), cell(a.instead)
    if min(len(rule), len(why), len(instead)) < 4:
        print("ERROR: --rule names the rule or gate, --why says why it does not fit THIS circuit, --instead says what was done instead.")
        return 1
    sec = st.section("## 5e. Rule exceptions")
    if sec is None:
        at = next((i for i, ln in enumerate(st.lines) if ln.startswith("## 6.")), len(st.lines))
        st.lines[at:at] = ["## 5e. Rule exceptions (a rule or gate proof that does not fit this circuit; add rows with "
                           "`design_flow.py exception`; listed in every report)",
                           "| rule or gate | why it does not fit this circuit | done instead | date |", "|---|---|---|---|", ""]
        sec = st.section("## 5e. Rule exceptions")
    table = [i for i in range(*sec) if st.lines[i].startswith("|")]
    st.lines.insert((table[-1] + 1) if table else sec[0], f"| {rule} | {why} | {instead} | {now()} |")
    st.save()
    print(f"Recorded rule exception #{len(st.exceptions())}. It is listed by `next` and `status`: put it in every report. "
          "An exception that changes a result needs the user's agreement.")
    return 0


def cmd_note(a):
    st = load(a.dir)
    if st is None:
        return 1
    st.set_note(" ".join(a.text.split()))
    st.save()
    print("Noted. `design_flow.py next` shows it at the start of the next turn.")
    return 0


def cmd_status(a):
    st = load(a.dir)
    if st is None:
        return 0
    gates = st.gates()
    nxt = first_open(gates)
    closed_stages = [s for s in STAGES if all(gates[g][1] != " " for g in ORDER if g in gates and g.startswith(s))]
    print(f"Stage: {(nxt[:2] + ' ' + STAGES[nxt[:2]]) if nxt else 'all gates closed'}"
          f"  ({sum(1 for g in gates.values() if g[1] != ' ')}/{len(gates)} gates)")
    print("Done: " + (", ".join(f"{s} {STAGES[s]}" for s in closed_stages) or "-"))
    if st.note():
        print("Now: " + st.note())
    print("Next: " + (f"{nxt} {TITLE[nxt]}" if nxt else "deliver the report"))
    if st.unfilled_target():
        print("Target fields not filled: " + "; ".join(st.unfilled_target()[:6]))
    if st.assumed():
        print(f"Needs the user's confirmation: {st.assumed()} ASSUMED spec row(s)")
    not_run = [f"{g} ({skip_reason(gates[g][2])})" for g in ORDER if g in gates and gates[g][1] == "~"]
    print("Not run: " + ("; ".join(not_run) or "-"))
    still_open = [g for g in ORDER if g in gates and gates[g][1] == " "]
    if still_open:
        print("Not verified yet: " + ", ".join(still_open))
    if st.exceptions():
        print("Rule exceptions: " + "; ".join(f"{r} ({w}) -> {i}" for r, w, i in st.exceptions()))
    if st.decisions():
        print("User decisions: " + "; ".join(f"{g} -> {d} ({dt})" for g, d, dt in st.decisions()))
    if nxt:
        stalled = stall(st, track(st, nxt, count=False))
        if stalled:
            print(f"Stalled: {nxt} has been the next step for {stalled[0]} turn(s), {stalled[1]:.1f} h, {stalled[2]} new script(s); "
                  f"{st.tries()} tries logged. " + ("Stop level: close it, skip it, or ask the user; nothing else."
                                                    if stalled[3] == 2 else "Decide by the list that `next` prints, not by another sweep."))
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description="Design-flow tracker: stage, next step and gates in design_state.md")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--dir", default=".", help="work folder that holds design_state.md (default: current folder)")
        s.set_defaults(fn=fn)
        return s

    s = add("init", cmd_init, "create design_state.md from the template (never overwrites; adds the gate list to an old file)")
    s.add_argument("--cell", required=True, help="DUT cell name")
    s.add_argument("--lib", default=None, help="writable library, when already known")
    s.add_argument("--mode", choices=("design", "verify"), default="design", help="verify: an existing design is checked, not changed")
    add("next", cmd_next, "print the current stage, the next gate and how to do it")
    s = add("brief", cmd_brief, "the same, shorter: for the turn hook of the harness (silent when there is no design state)")
    s.add_argument("--turn", action="store_true", help="this call is a new user turn (counted for the stall check)")
    s.add_argument("--prompt", action="store_true", help="this call is at a new user message (unlocks decide after STOP)")
    s = add("gate", cmd_gate, "close a gate with evidence")
    s.add_argument("id")
    s.add_argument("--evidence", required=True, help="result file (must exist) or one line of measured proof")
    s = add("skip", cmd_skip, "close a gate as NOT RUN")
    s.add_argument("id")
    s.add_argument("--reason", required=True)
    s = add("reopen", cmd_reopen, "reopen a gate (also one that was skipped) and every later closed one; later NOT RUN gates are listed")
    s.add_argument("id")
    s.add_argument("--reason", required=True)
    s = add("decide", cmd_decide, "record what the user decided on an open gate and reset its stall budget once")
    s.add_argument("--gate", default=None, help="open gate ID (default: the first open gate)")
    s.add_argument("--user", required=True, help="what the user chose or instructed")
    s = add("log", cmd_log, "add one row to the iteration log; three failed tries in a row print the escalation steps")
    s.add_argument("--change", required=True, help="the one knob that changed, old -> new")
    s.add_argument("--why", required=True, help="hypothesis and predicted direction")
    s.add_argument("--result", required=True, help="measured numbers")
    s.add_argument("--kept", required=True, choices=("yes", "no", "y", "n"))
    s.add_argument("--history", default=None, help="Maestro history or raw folder")
    s = add("exception", cmd_exception, "record a rule or gate proof that does not fit this circuit and what was done instead")
    s.add_argument("--rule", required=True, help="the rule or gate, e.g. 'S4.4 DC operating point'")
    s.add_argument("--why", required=True, help="why it does not fit this circuit")
    s.add_argument("--instead", required=True, help="the equivalent proof or action that replaced it")
    s = add("note", cmd_note, "store one line: what is running now and where the results are")
    s.add_argument("text")
    add("status", cmd_status, "short progress block for the user")
    a = ap.parse_args()
    try:
        return a.fn(a)
    except StateError as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
