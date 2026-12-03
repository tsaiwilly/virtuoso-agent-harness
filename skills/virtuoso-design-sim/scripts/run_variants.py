#!/usr/bin/env python3
"""Run the same Maestro test several times with different design-variable values and save one
`metric,condition,value` CSV per run. Use it for the sensitivity matrix (baseline + each knob +20 %),
for code sweeps, and for comparing revisions that differ only in variables.

Virtuoso calls: the ones create_and_run_maestro.py / vb_helpers.py already use (setup_maestro with
variables -> open_gui_session -> save_setup -> run_and_wait -> read_maestro_scalars -> close_gui_session),
plus the bridge's read-only check_points (each point's spectre.out) when the installed bridge has it.
Check the plan first with --dry-run (needs no Virtuoso connection).

Variants come from --variants JSON, or are generated from the base variables with --knobs and --pert:
  base.json      {"W1": "10u", "L1": "0.36u", "ITAIL": "50u", "CC": "1.1p"}
  variants.json  {"base": {}, "W1+20%": {"W1": "12u"}, "ITAIL+20%": {"ITAIL": "60u"}}

  python run_variants.py --lib L --tb-cell tb_ota --test MAIN --base-vars base.json --knobs W1,ITAIL,CC --pert 20 --dry-run
  python run_variants.py --lib L --tb-cell tb_ota --test MAIN --base-vars base.json --knobs W1,ITAIL,CC --pert 20 --out-dir sens --condition tt_27
  python run_variants.py --lib L --tb-cell tb_ota --test MAIN --base-vars base.json --variants variants.json --out-dir sens

The design variables must already exist in the schematic (instance parameters set to the variable names)
and the Maestro test must already have its analyses and outputs (create_and_run_maestro.py or vb.setup_maestro).

Each run gets one status, printed and saved in <out-dir>/run_status.json:
  VALID    Maestro finished, every point's spectre.out was read and none failed, every output has a number
           -> CSV written
  UNCHECKED  as VALID, but the point logs were NOT read (old bridge, log not readable, --no-point-check)
           -> CSV written; use it to compare trends only. Read each point's spectre.out before any PASS/FAIL.
  PARTIAL  as VALID or UNCHECKED, but some outputs are INVALID (nil) -> CSV written, those rows say INVALID
  INVALID  Maestro finished but a point failed or nothing was read back -> no CSV, do not use
  ERROR    the run was not started (setup failed) -> nothing is running
  UNKNOWN  the run was started but its end was not confirmed (timeout, lost connection, Ctrl+C)
  NOT_RUN  skipped because an earlier run stopped the sequence
Maestro "done" only means the run ended; it does not mean every point succeeded.

End of the sequence:
  - known state (all runs ended, or the failed run never started): the session is closed and the base
    values are written back to the Maestro setup.
  - UNKNOWN: the Maestro session and history are LEFT OPEN, the base values are NOT restored and no
    further run is started. Find out whether that run is still going, then clean up with
      python run_variants.py <same --lib --tb-cell --test --base-vars> --restore-only --close-session <session>
Exit codes: 0 all VALID/UNCHECKED/PARTIAL, 1 some INVALID/ERROR/NOT_RUN or restore failed, 2 bad arguments/abort,
3 UNKNOWN.

Which Virtuoso: pass --profile <name> when more than one Virtuoso is connected. Without it the bridge uses the
current default connection, which the user can change at any time. The profile and the Virtuoso working directory
are printed before the first run and saved in run_status.json.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import results_to_csv as rtc  # noqa: E402

EXIT_OK, EXIT_INVALID, EXIT_USAGE, EXIT_UNKNOWN = 0, 1, 2, 3


def scale_value(text: str, factor: float) -> str:
    """'10u' * 1.2 -> '1.2e-05'. Raises ValueError for a non-numeric value (e.g. an expression)."""
    num = rtc.to_number(text)
    if num is None:
        raise ValueError(f"cannot scale non-numeric value {text!r}; list this variant explicitly in --variants")
    return f"{num * factor:.6g}"


def safe_name(label: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.+-]", "_", label.replace("%", "pct"))


def build_plan(base: dict[str, str], variants: dict[str, dict[str, str]] | None, knobs: list[str], pert: float):
    plan: list[tuple[str, dict[str, str]]] = []
    if variants:
        for label, override in variants.items():
            unknown = [k for k in override if k not in base]
            if unknown:
                raise ValueError(f"variant {label!r} changes variables not in the base set: {unknown}")
            plan.append((label, dict(override)))
        if not any(not ov for _, ov in plan):
            plan.insert(0, ("base", {}))
    else:
        plan.append(("base", {}))
        for k in knobs:
            if k not in base:
                raise ValueError(f"knob {k!r} is not in the base variables {sorted(base)}")
            plan.append((f"{k}{pert:+g}%", {k: scale_value(base[k], 1 + pert / 100)}))
    return plan


def start_state(exc: BaseException) -> tuple[str, dict]:
    """Read the bridge's own record of a failed run_and_wait.

    'not_started' only when the bridge says the simulation request was not sent. Everything else
    (no record, older bridge, Ctrl+C, lost connection, completion timeout) is 'unknown'.
    """
    meta = getattr(getattr(exc, "result", None), "metadata", None)
    meta = meta if isinstance(meta, dict) else {}
    if not isinstance(exc, KeyboardInterrupt) and (
            meta.get("outcome") == "not_started" or meta.get("simulation_start_sent") is False):
        return "not_started", meta
    return "unknown", meta


def check_points(client, lib: str, cell: str, history: str, *, vb=None, session: str = "", test: str = "") -> tuple[str, str]:
    """('ok' | 'failed' | 'unchecked', note) from each point's spectre.out. Read-only.

    Uses virtuoso_bridge's check_points when this bridge version has it; otherwise vb.maestro_point_logs,
    which finds the run directory through the open Maestro session. 'unchecked' only when both fail.
    """
    try:
        from virtuoso_bridge.virtuoso.maestro.reader.runs import check_points as bridge_check
    except ImportError:
        bridge_check = None
    try:
        if bridge_check is not None:
            points = bridge_check(client, history, lib=lib, cell=cell)
        elif vb is not None and session and test and hasattr(vb, "maestro_point_logs"):
            points = vb.maestro_point_logs(client, session, history, test)
        else:
            return "unchecked", "this virtuoso-bridge version cannot read point logs"
    except Exception as exc:  # no log found, path not readable, ...: the run itself is not judged by this
        return "unchecked", first_line(exc)
    bad = [pt for pt in points if pt.get("status") != "ok"]
    if not bad:
        return "ok", f"{len(points)} point(s) ok"
    detail = "; ".join(f'{pt.get("log")}: {pt.get("status")}' + (f' ({pt["errors"][0]})' if pt.get("errors") else "")
                       for pt in bad[:3])
    return "failed", f"{len(bad)} of {len(points)} point(s) failed: {detail}"


def first_line(exc: BaseException) -> str:
    lines = str(exc).strip().splitlines()
    return lines[0] if lines else type(exc).__name__


def judge(maestro: str, points: str, point_note: str, rows: list, readback_error: str) -> tuple[str, str]:
    """Status of one finished run: VALID, UNCHECKED, PARTIAL or INVALID, with the reason."""
    if maestro.strip('"') != "done":
        return "INVALID", f"Maestro reported {maestro!r}, expected 'done'"
    if points == "failed":
        return "INVALID", point_note
    if readback_error:
        return "INVALID", f"readback failed: {readback_error}"
    if not rows:
        return "INVALID", "no outputs read back"
    unchecked = f"point logs not read ({point_note})" if points != "ok" else ""
    bad = [r[0] for r in rows if r[2] == "INVALID"]
    if bad:
        return "PARTIAL", "outputs without a number: " + ", ".join(bad) + (f"; {unchecked}" if unchecked else "")
    if unchecked:
        return "UNCHECKED", unchecked + ": trends only, read spectre.out before PASS/FAIL"
    return "VALID", ""


def target_info(vb, client) -> str:
    """Working directory of the Virtuoso this client talks to ('' when it cannot be read). Read-only."""
    try:
        res = vb.run_skill_safe(client, "getWorkingDir()")
        return "" if getattr(res, "errors", None) else str(getattr(res, "output", "") or "").strip().strip('"')
    except Exception:
        return ""


def close_session(client, session: str | None) -> str:
    """Close the GUI session; return '' or a note saying why it could not be closed."""
    if not session:
        return ""
    try:
        client.maestro.close_gui_session(session, save=True)
        return ""
    except Exception as exc:
        return f"could not close Maestro session {session}: {first_line(exc)}"


def restore_base(vb, client, a, base: dict[str, str]) -> bool:
    try:
        vb.setup_maestro(client, a.lib, a.tb_cell, a.test, variables=base)
    except Exception as exc:
        print(f"RESTORE FAILED: base values not written back ({first_line(exc)}). Values are in {a.base_vars}.",
              file=sys.stderr)
        return False
    print("Base variable values restored in the Maestro setup.")
    return True


def unknown_message(a, info: dict) -> str:
    s = info.get("session") or "<session>"
    h = info.get("history") or "<history name shown in the Maestro window>"
    marker = f", completion marker {info['marker']}" if info.get("marker") else ""
    return "\n".join([
        f"STATE UNKNOWN at run {info['label']}: {info['error']}",
        f"  Left open on purpose: Maestro session {s}, history {h}{marker}.",
        "  Base values were NOT restored and no further run was started.",
        "  Do not start another run on this testbench until you know what happened to that run:",
        "  1. Ask the user to look at the Maestro window (VNC): is the run still running, finished, or stopped?",
        f'  2. Still running: wait. Finished: read it with vb.read_maestro_scalars(c, "{s}", "{a.test}", "{h}").',
        "  3. Then clean up (closes the session, writes the base values back):",
        f"     python run_variants.py --lib {a.lib} --tb-cell {a.tb_cell} --test {a.test} --base-vars {a.base_vars}"
        f" --restore-only --close-session {s}",
    ])


def run_plan(vb, client, a, base, plan, files):
    """Run every variant; return (records, unknown). Stops at the first run that did not end normally."""
    records = {label: {"status": "NOT_RUN", "reason": "", "changes": override} for label, override in plan}
    for label, override in plan:
        rec = records[label]
        session = None
        try:
            vb.setup_maestro(client, a.lib, a.tb_cell, a.test, variables={**base, **override})
            session = client.maestro.open_gui_session(a.lib, a.tb_cell, timeout=60)
            client.maestro.save_setup(a.lib, a.tb_cell, session=session)
        except Exception as exc:
            note = close_session(client, session)
            rec.update(status="ERROR", reason=f"setup before the run failed: {first_line(exc)}" + (f"; {note}" if note else ""))
            print(f"RUN {label}: ERROR {rec['reason']}", file=sys.stderr)
            return records, None
        try:
            history, maestro = client.maestro.run_and_wait(session=session, timeout=a.timeout)
        except BaseException as exc:  # Ctrl+C during a run must also leave that run alone
            state, meta = start_state(exc)
            if state == "not_started":
                note = close_session(client, session)
                rec.update(status="ERROR", reason=f"simulation was not started: {first_line(exc)}" + (f"; {note}" if note else ""))
                print(f"RUN {label}: ERROR {rec['reason']}", file=sys.stderr)
                return records, None
            unknown = {"label": label, "session": session, "history": str(meta.get("history") or "").strip('"'),
                       "marker": str(meta.get("completion_marker") or ""),
                       "error": f"{type(exc).__name__}: {first_line(exc)}"}
            rec.update(status="UNKNOWN", reason=unknown["error"], session=session, history=unknown["history"])
            return records, unknown

        history, maestro = str(history).strip('"'), str(maestro).strip('"')
        if a.no_point_check:
            points, point_note = "unchecked", "--no-point-check"
        else:
            points, point_note = check_points(client, a.lib, a.tb_cell, history, vb=vb, session=session, test=a.test)
        text, readback_error = "", ""
        try:
            text = vb.read_maestro_scalars(client, session, a.test, history)
        except Exception as exc:
            readback_error = first_line(exc)
        note = close_session(client, session)
        rows = rtc.scalars_to_rows(text or "", a.condition)
        status, reason = judge(maestro, points, point_note, rows, readback_error)
        rec.update(status=status, reason=reason, history=history, maestro=maestro,
                   points=points, point_note=point_note, outputs=len(rows))
        print(f"RUN {label}: {status} maestro={maestro} points={points} history={history} outputs={len(rows)}"
              + (f" ({reason})" if reason else ""))
        if status in ("VALID", "UNCHECKED", "PARTIAL"):
            rtc.write_results(files[label], rows, append=False)
            rec["csv"] = files[label].as_posix()
        if note:
            rec["close_note"] = note
            print(f"WARNING: {note}", file=sys.stderr)
    return records, None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lib", required=True)
    p.add_argument("--tb-cell", required=True)
    p.add_argument("--test", default="MAIN_TEST")
    p.add_argument("--base-vars", required=True, help="JSON: all design variables with their baseline values")
    p.add_argument("--variants", help="JSON: label -> {variable: value}")
    p.add_argument("--knobs", help="comma list of variables to perturb one at a time")
    p.add_argument("--pert", type=float, default=20.0, help="perturbation in percent (default +20)")
    p.add_argument("--condition", default="nominal", help="condition name written into the CSVs (e.g. tt_27)")
    p.add_argument("--out-dir", default="variants")
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--dry-run", action="store_true", help="print the plan and the follow-up command; do not touch Virtuoso")
    p.add_argument("--force-shared-gui", action="store_true", help="run even if another Maestro session is open")
    p.add_argument("--no-point-check", action="store_true", help="do not read each point's spectre.out after a run")
    p.add_argument("--restore-only", action="store_true",
                   help="run nothing: close --close-session (if given), then write the base values back")
    p.add_argument("--close-session", help="with --restore-only: the Maestro session printed by STATE UNKNOWN")
    p.add_argument("--profile", "-p", default=None)
    a = p.parse_args(argv)

    with open(a.base_vars, encoding="utf-8-sig") as fh:
        base = {k: str(v) for k, v in json.load(fh).items()}

    if a.restore_only:
        print(f"RESTORE ONLY: {a.lib}/{a.tb_cell} test {a.test}"
              + (f", closing session {a.close_session} first" if a.close_session else ""))
        if a.dry_run:
            return EXIT_OK
        import vb_helpers as vb
        client = vb.get_client(a.profile)
        note = close_session(client, a.close_session)
        if note:
            print(f"ERROR: {note}. Base values not restored (that session may still hold the setup).", file=sys.stderr)
            return EXIT_INVALID
        return EXIT_OK if restore_base(vb, client, a, base) else EXIT_INVALID

    variants = None
    if a.variants:
        with open(a.variants, encoding="utf-8-sig") as fh:
            variants = {k: {kk: str(vv) for kk, vv in v.items()} for k, v in json.load(fh).items()}
    knobs = [k.strip() for k in (a.knobs or "").split(",") if k.strip()]
    if not variants and not knobs:
        p.error("give --variants or --knobs")
    try:
        plan = build_plan(base, variants, knobs, a.pert)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE

    out_dir = Path(a.out_dir)
    files = {label: out_dir / f"{safe_name(label)}.csv" for label, _ in plan}
    print(f"PLAN: {len(plan)} runs of {a.lib}/{a.tb_cell} test {a.test}, condition {a.condition}")
    for label, override in plan:
        changes = ", ".join(f"{k}: {base[k]} -> {v}" for k, v in override.items()) or "(baseline)"
        print(f"  {label:<16} {changes:<40} -> {files[label].as_posix()}")
    base_label = next(label for label, ov in plan if not ov)
    perts = " ".join(f'--pert "{label}={files[label].as_posix()}"' for label, ov in plan if ov)
    print("\nAfter the runs, rank the knobs with (analog-design-methodology skill):")
    print(f"  python <analog-skill>/scripts/spec_check.py sens --spec spec.json --base {files[base_label].as_posix()} {perts}")
    print(f"Run statuses are saved in {(out_dir / 'run_status.json').as_posix()}")
    profile = a.profile or ""
    print("Bridge profile: " + (profile if profile else
                                "not pinned (current default connection; pass --profile if several Virtuoso are connected)"))
    if a.dry_run:
        return EXIT_OK

    import vb_helpers as vb

    client = vb.get_client(a.profile)
    workdir = target_info(vb, client)
    print(f"Virtuoso working directory: {workdir or 'not read'}")
    states = client.maestro.list_session_states()
    other = [s for s in states if (s.lib, s.cell) != (a.lib, a.tb_cell)]
    if other and not a.force_shared_gui:
        print(f"ABORT: other Maestro session(s) are open: {other}. Pass --force-shared-gui only if that is safe.", file=sys.stderr)
        return EXIT_USAGE

    records, unknown, restored = {}, None, False
    try:
        records, unknown = run_plan(vb, client, a, base, plan, files)
    finally:
        if unknown is None:  # every run ended or never started: safe to write the base values back
            restored = restore_base(vb, client, a, base)
        else:
            print(unknown_message(a, unknown), file=sys.stderr)
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "run_status.json", "w", encoding="utf-8") as fh:
            json.dump({"lib": a.lib, "tb_cell": a.tb_cell, "test": a.test, "condition": a.condition,
                       "profile": profile, "virtuoso_workdir": workdir,
                       "base_restored": restored, "state_unknown": unknown, "runs": records}, fh, indent=2)

    print("\nSUMMARY")
    for label, _ in plan:
        rec = records.get(label, {"status": "NOT_RUN", "reason": ""})
        print(f"  {label:<16} {rec['status']:<9} {rec['reason']}")
    if unknown is not None:
        return EXIT_UNKNOWN
    loose = [label for label, _ in plan if "point logs not read" in records.get(label, {}).get("reason", "")]
    if loose:
        print(f"UNCHECKED: {loose} -> point logs were not read. Compare trends only; "
              "read each point's spectre.out before any PASS/FAIL.", file=sys.stderr)
    bad = [label for label, _ in plan if records.get(label, {}).get("status") in ("INVALID", "ERROR", "NOT_RUN")]
    if bad:
        print(f"NOT USABLE: {bad} -> do not use these runs; fix the cause shown in SUMMARY first.", file=sys.stderr)
    return EXIT_INVALID if bad or not restored else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
