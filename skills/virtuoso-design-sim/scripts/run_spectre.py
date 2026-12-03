"""Run Spectre netlists through the bridge (standalone path) and print one verdict per netlist.

Each netlist gets its own folder <work-dir>/<netlist name>/ with <name>.raw (PSF ASCII) and spectre.out,
so runs never overwrite each other. Classic Spectre is the default; a netlist that contains dcmatch or
montecarlo is refused in any other mode (DC mismatch rule).

  python run_spectre.py --netlist run/tb_ac.scs --work-dir run
  python run_spectre.py --netlist "lut/nmos/*.scs" --work-dir lut/nmos --timeout 900
  python run_spectre.py --netlist run/tb_tran.scs --work-dir run --mode aps --profile <name>

After each run the parameter values the simulator really used (designParamVals.info) are compared with the
`parameters` lines of the netlist. A model file can define a parameter with the same name as a design variable
(names may be case-insensitive: R1 = r1) and silently replace its value: such a run is reported as INVALID.

Exit code: 0 every run OK, 1 some run failed or is INVALID, 2 bad arguments or a refused mode.
"""

from __future__ import annotations

import argparse
import glob
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vb_helpers as vb  # noqa: E402

_MISMATCH = re.compile(r"^\s*\S+(\s*\([^)]*\))?\s+(dcmatch|montecarlo)\b", re.MULTILINE)
_SUMMARY = re.compile(r"spectre completes with (\d+) errors?, (\d+) warnings?")


def expand(patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for pat in patterns:
        hits = sorted(glob.glob(pat)) or [pat]
        found += [Path(h) for h in hits]
    return found


def log_summary(folder: Path) -> tuple[str, list[str]]:
    """Last 'spectre completes' line and the distinct warning headers of spectre.out."""
    log = folder / "spectre.out"
    if not log.is_file():
        return "spectre.out not found", []
    text = log.read_text(encoding="utf-8", errors="replace")
    last = _SUMMARY.findall(text)
    summary = f"{last[-1][0]} errors, {last[-1][1]} warnings" if last else "no 'spectre completes' line"
    seen: list[str] = []
    for m in re.finditer(r"^\s*(?:WARNING|Warning from spectre)[^\n]*\n?([^\n]*)", text, re.MULTILINE):
        key = (m.group(0).strip().splitlines() + [""])[0][:110]
        if key not in seen:
            seen.append(key)
    return summary, seen


_SI = {"a": 1e-18, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


def plain_number(text: str) -> float | None:
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([afpnumkKMGT]?)$", text.strip())
    return float(m.group(1)) * _SI.get(m.group(2), 1.0) if m else None


def requested_parameters(netlist_text: str) -> dict[str, float]:
    """Top-level `parameters NAME=VALUE ...` with plain numeric values (expressions are skipped)."""
    out: dict[str, float] = {}
    depth = 0
    joined = re.sub(r"\\\s*\n", " ", netlist_text)
    for ln in joined.splitlines():
        t = ln.strip()
        if re.match(r"(inline\s+)?subckt\b", t):
            depth += 1
        elif t.startswith("ends"):
            depth = max(0, depth - 1)
        elif depth == 0 and t.startswith("parameters"):
            for name, val in re.findall(r"(\w+)\s*=\s*(\"[^\"]*\"|\S+)", t[len("parameters"):]):
                num = plain_number(val)
                if num is not None:
                    out[name] = num
    return out


def used_parameters(raw: Path) -> dict[str, float]:
    """Top-level parameter values of the run, from <raw>/designParamVals.info (PSF ASCII). Empty if not written."""
    info = raw / "designParamVals.info"
    if not info.is_file():
        return {}
    text = info.read_text(encoding="utf-8", errors="replace")
    cut = text.find("\nVALUE")
    if cut < 0:
        return {}
    names = re.findall(r'(?m)^"([^"]+)"\s+FLOAT\b', text[:cut])
    vals = re.findall(r"(?m)^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$", text[cut:])
    return {n: float(v) for n, v in zip(names, vals)} if len(names) == len(vals) else {}


def overridden_parameters(netlist: Path, raw: Path) -> list[str]:
    want = requested_parameters(netlist.read_text(encoding="utf-8", errors="replace"))
    used = used_parameters(raw)
    bad = []
    for name, value in want.items():
        got = used.get(name)
        if got is not None and abs(got - value) > 1e-6 * max(abs(value), abs(got), 1e-30):
            bad.append(f"{name}: netlist {value:g}, simulator used {got:g}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--netlist", action="extend", nargs="+", required=True,
                    help="one or more netlist files or quoted wildcards (the option may also be repeated)")
    ap.add_argument("--work-dir", required=True, help="results go to <work-dir>/<netlist name>/")
    ap.add_argument("--mode", default="spectre", help="spectre (classic, default), aps, x, cx, ax, mx, lx, vx")
    ap.add_argument("--timeout", type=int, default=600, help="seconds per run; raise it for long transients")
    ap.add_argument("--include-file", action="append", default=[], help="extra file to upload with the netlist (Verilog-A, data)")
    ap.add_argument("--profile", "-p", default=None, help="bridge connection name")
    ap.add_argument("--show-warnings", action="store_true", help="list the distinct warning lines of each run")
    args = ap.parse_args()

    netlists = expand(args.netlist)
    missing = [str(n) for n in netlists if not n.is_file()]
    if missing:
        print(f"ERROR: netlist not found: {missing}", file=sys.stderr)
        return 2

    vb.ensure_bridge_importable()
    from virtuoso_bridge.spectre.runner import SPECTRE_MODE_ARGS, SpectreSimulator, spectre_mode_args

    if args.mode not in SPECTRE_MODE_ARGS:
        print(f"ERROR: unknown --mode {args.mode!r}; choose one of {sorted(SPECTRE_MODE_ARGS)}", file=sys.stderr)
        return 2
    if args.mode != "spectre":
        for n in netlists:
            if _MISMATCH.search(n.read_text(encoding="utf-8", errors="replace")):
                print(f"ERROR: {n.name} contains dcmatch or montecarlo: run it with --mode spectre (classic) only.",
                      file=sys.stderr)
                return 2

    print(f"Spectre mode: {args.mode}   Bridge profile: {args.profile or '(default connection)'}")
    failed = 0
    for n in netlists:
        folder = Path(args.work_dir) / n.stem
        kwargs = dict(spectre_args=spectre_mode_args(args.mode), work_dir=str(folder), timeout=args.timeout)
        if args.profile:
            kwargs["profile"] = args.profile
        try:
            sim = SpectreSimulator.from_env(**kwargs)
            params = {"include_files": args.include_file} if args.include_file else {}
            res = sim.run_simulation(str(n), params)
        except Exception as exc:  # noqa: BLE001 - one line per netlist, keep going
            failed += 1
            print(f"FAIL  {n.name}: {type(exc).__name__}: {exc}")
            continue
        summary, warnings = log_summary(folder)
        raw = folder / f"{n.stem}.raw"
        clash = overridden_parameters(n, raw) if res.ok else []
        if clash:
            failed += 1
            print(f"INVALID {n.name}: {summary}, but the simulator did not use these parameter values -> {'; '.join(clash)}.\n"
                  "        A model file defines a parameter with the same name (names can be case-insensitive). Rename the "
                  "design variable in the schematic and in base_vars.json, export again, rerun.")
        elif res.ok:
            print(f"OK    {n.name}: {summary}; raw={raw}")
        else:
            failed += 1
            print(f"FAIL  {n.name}: {summary}; errors={list(res.errors)[:5]}; log={folder / 'spectre.out'}")
        if args.show_warnings:
            for w in warnings[:12]:
                print(f"        {w}")
    print(f"SUMMARY: {len(netlists) - failed} OK, {failed} failed of {len(netlists)}")
    if failed:
        print("A failed run has no usable numbers: read its spectre.out, fix the netlist, run again.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
