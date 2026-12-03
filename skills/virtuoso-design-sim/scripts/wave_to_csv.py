#!/usr/bin/env python3
"""Convert an exported waveform text file into a clean CSV with a header. Pure Python, no bridge needed.

Works on the text written by c.maestro.export_waveform(...) / ocnPrint-style tables and on any
whitespace- or comma-separated numeric table: lines that do not start with a number are skipped,
engineering suffixes (1.5n, 900.0m, 2.4G) are understood.

  python wave_to_csv.py vout.txt --header time,v --out vout.csv
  python wave_to_csv.py gain_db.txt --merge phase.txt --header freq,mag_db,phase_deg --out loop.csv
  python wave_to_csv.py table.txt --columns 0,2 --header vin,vout --out sweep.csv

Headers expected by the analysis tools:
  time,v                    analog_calc.py step
  freq,mag_db,phase_deg     analog_calc.py pm
  freq,vn                   analog_calc.py noise          (V/sqrt(Hz))
  freq,l_dbc                analog_calc.py jitter
  code,value                analog_calc.py dnl
  vin,vout                  serdes_calc.py lin
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

SI = {"a": 1e-18, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
_NUM = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([afpnumkKMGT]?)$")


def num(tok: str) -> float | None:
    m = _NUM.match(tok.strip())
    if not m:
        return None
    return float(m.group(1)) * (SI[m.group(2)] if m.group(2) else 1.0)


def read_table(path: str) -> list[list[float]]:
    rows = []
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        toks = [t for t in re.split(r"[\s,;()]+", raw.strip()) if t]
        if len(toks) < 2:
            continue
        vals = [num(t) for t in toks]
        if vals[0] is None or vals[1] is None:
            continue                                   # header or comment line
        rows.append([v for v in vals if v is not None])
    return rows


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file")
    p.add_argument("--merge", action="append", default=[], help="another file with the same x axis; its y column is appended (repeatable)")
    p.add_argument("--columns", help="comma list of 0-based columns to keep from FILE (default: all)")
    p.add_argument("--header", required=True, help="comma list of column names for the output")
    p.add_argument("--out", required=True)
    p.add_argument("--xtol", type=float, default=1e-6, help="relative tolerance when matching x of merged files")
    a = p.parse_args(argv)

    rows = read_table(a.file)
    if not rows:
        print(f"ERROR: no numeric rows found in {a.file}. The export may have failed or the expression returned no waveform.", file=sys.stderr)
        return 1
    if a.columns:
        keep = [int(c) for c in a.columns.split(",")]
        rows = [[r[k] for k in keep] for r in rows if len(r) > max(keep)]
    for extra in a.merge:
        other = read_table(extra)
        if len(other) != len(rows):
            print(f"ERROR: {extra} has {len(other)} rows but {a.file} has {len(rows)}; export both with the same sweep.", file=sys.stderr)
            return 1
        for r, o in zip(rows, other):
            if abs(r[0] - o[0]) > a.xtol * max(abs(r[0]), abs(o[0]), 1e-300):
                print(f"ERROR: x values differ between files ({r[0]} vs {o[0]}).", file=sys.stderr)
                return 1
            r.append(o[1])
    header = [h.strip() for h in a.header.split(",")]
    width = min(len(r) for r in rows)
    if len(header) != width:
        print(f"ERROR: --header has {len(header)} names but the data has {width} columns.", file=sys.stderr)
        return 1
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([repr(v) for v in r[:width]])
    xs = [r[0] for r in rows]
    print(f"WROTE {out}: {len(rows)} rows, {header[0]} from {min(xs):.6g} to {max(xs):.6g}")
    for j in range(1, width):
        col = [r[j] for r in rows]
        print(f"  {header[j]}: min {min(col):.6g}, max {max(col):.6g}")
        if max(col) == min(col):
            print(f"  WARNING: {header[j]} is constant -> check that the stimulus reached this node (bench INVALID?)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
