#!/usr/bin/env python3
"""Build the gm/ID lookup table (LUT) of one transistor type from Spectre runs.

Standard library only; runs with any Python 3.8+. It never starts a simulator: it writes the
netlists, you run them with classic Spectre (`virtuoso-design-sim`, standalone path), and it
turns the PSF-ASCII results into the CSV that `analog_calc.py lut` reads.

  netlist  one characterisation netlist per channel length, plus plan.json
  build    results of those runs -> LUT CSV (L, gm_id, id_w, gm_gds, ft, vgs, vdsat, cgg_w, vds, gm_gds@<|VDS|> ...)
  show     summary of an existing LUT: lengths, gm/ID range and the row nearest to a gm/ID

Only terminal currents are used, so no model-specific operating-point name is needed:
  id  = DC drain current                         gm  = Re(drain current) for 1 V AC on the gate
  cgg = Im(gate current) / (2*pi*f)              gds = Re(drain current) for 1 V AC on the drain
`vdsat` is filled only if the device publishes `M0:vdsat`; the other columns never depend on it.
`gm_gds@0.2` is the intrinsic gain at the same VGS with |VDS| = 0.2 V (one column per value of `--vds-extra`):
a device that sits near its saturation voltage has several times more gds than at |VDS| = VDD/2.

  python gmid_lut.py netlist --from-netlist netlist_out/input.scs --model <nmos model> --type n \
      --vdd 1.0 --wref 2u --inst-params "nf=4" --lengths 0.18u,0.36u,0.72u --out-dir lut/nmos
  python gmid_lut.py build --plan lut/nmos/plan.json --raw-root lut/nmos --out nmos_lut.csv
  python gmid_lut.py show nmos_lut.csv --gm-id 15
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
_NUM = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]*)\s*$")
COLUMNS = ["L", "gm_id", "id_w", "gm_gds", "ft", "vgs", "vdsat", "cgg_w", "vds"]


def num(text: str) -> float:
    m = _NUM.match(str(text))
    if not m:
        raise argparse.ArgumentTypeError(f"cannot parse number: {text!r}")
    base, suffix = float(m.group(1)), m.group(2)
    if suffix.lower().startswith("meg"):
        return base * 1e6
    return base * SI[suffix[0]] if suffix and suffix[0] in SI else base


def spice(x: float) -> str:
    """Number as Spectre text without rounding surprises (180n, 2u, 0.45)."""
    for scale, suffix in ((1e-9, "n"), (1e-6, "u"), (1e-3, "m")):
        if 0 < abs(x) < scale * 1000 and abs(x) >= scale:
            return f"{x / scale:.6g}{suffix}"
    return f"{x:.6g}"


# ---------------------------------------------------------------- netlist

def include_lines(a) -> list[str]:
    lines: list[str] = []
    if a.from_netlist:
        text = Path(a.from_netlist).read_text(encoding="utf-8", errors="replace")
        lines += [ln.strip() for ln in text.splitlines() if re.match(r"\s*(ahdl_)?include\s", ln)]
        if not lines:
            sys.exit(f"ERROR: no include line found in {a.from_netlist}. Give --include and --section instead.")
    for path in a.include or []:
        lines.append(f'include "{path}"' + (f" section={a.section}" if a.section else ""))
    if not lines:
        sys.exit("ERROR: give --from-netlist <exported input.scs> or --include <model file> [--section <name>].")
    return lines


def cmd_netlist(a):
    lengths = [num(x) for x in a.lengths.split(",") if x.strip()]
    if not lengths:
        sys.exit("ERROR: --lengths is empty")
    vds = a.vds if a.vds is not None else a.vdd / 2
    extra = sorted({num(x) for x in a.vds_extra.split(",") if x.strip()})
    extra = [v for v in extra if 0 < v < vds - 1e-9]
    sign = "-" if a.type == "p" else ""
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    inc = include_lines(a)
    files = []
    for l in lengths:
        stem = f"{a.type}mos_L{spice(l).replace('.', 'p')}"
        sweep = f"param=vgs start=0 stop={spice(a.vdd)} step={spice(a.step)}"
        text = "\n".join([
            f"// gm/ID characterisation, {a.type}-type, model {a.model}, L={spice(l)}, W={spice(a.wref)}",
            "simulator lang=spectre",
            "global 0",
            *inc,
            f"parameters vgs=0 vds={spice(vds)} acg=1 acd=0",
            f"M0 (d g 0 0) {a.model} {a.l_param}={spice(l)} {a.w_param}={spice(a.wref)} {a.inst_params}".rstrip(),
            f"VG (g 0) vsource dc={sign}vgs mag=acg",
            f"VD (d 0) vsource dc={sign}vds mag=acd",
            f"charOpts options temp={a.temp:g} save=selected",
            "save VD:p VG:p M0:vdsat",
            f"dcVgs dc {sweep}",
            f"acG ac freq={spice(a.freq)} {sweep}",
            "altG alter param=acg value=0",
            "altD alter param=acd value=1",
            f"acD ac freq={spice(a.freq)} {sweep}",
            *[ln for k, v in enumerate(extra) for ln in (             # the same two sweeps at each lower |VDS|
                f"altV{k} alter param=vds value={spice(v)}",
                f"altGa{k} alter param=acg value=1",
                f"altDa{k} alter param=acd value=0",
                f"acG{k} ac freq={spice(a.freq)} {sweep}",
                f"altGb{k} alter param=acg value=0",
                f"altDb{k} alter param=acd value=1",
                f"acD{k} ac freq={spice(a.freq)} {sweep}")],
            "",
        ])
        with open(out / f"{stem}.scs", "w", encoding="utf-8", newline="\n") as fh:   # Path.write_text has no newline= before 3.10
            fh.write(text)
        files.append({"l": l, "netlist": f"{stem}.scs", "raw": f"{stem}.raw"})
    plan = {"type": a.type, "model": a.model, "wref": a.wref, "inst_params": a.inst_params, "vdd": a.vdd,
            "vds": vds, "vds_extra": extra, "temp": a.temp, "freq": a.freq, "step": a.step, "includes": inc, "files": files}
    (out / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"Wrote {len(files)} netlists and plan.json to {out}")
    print(f"  device: {a.model}, {a.type}-type, W={spice(a.wref)} {a.inst_params}, |VDS|={spice(vds)}"
          + (f"; gain also at {', '.join(spice(v) for v in extra)}" if extra else "") + f", T={a.temp:g} C")
    for f in files:
        print(f"  L={spice(f['l']):>6}  {f['netlist']}")
    print("Next: run every netlist with classic Spectre (PSF ASCII output), keep each <name>.raw folder,")
    print(f"then: python gmid_lut.py build --plan {out / 'plan.json'} --raw-root <folder that contains the .raw folders> --out <lut.csv>")
    print("Record in design_state.md: model file and section, W, |VDS|, temperature (they are in plan.json).")


# ---------------------------------------------------------------- PSF ASCII (swept scalar traces)

_VAL = re.compile(r'^"([^"]+)"\s+(.+?)\s*$')
_CPX = re.compile(r"^\(\s*(\S+)\s+(\S+)\s*\)$")


def read_sweep(path: Path) -> dict[str, list[complex]]:
    """{trace name: values}; the swept variable is the first key. Real values have imag = 0."""
    data: dict[str, list[complex]] = {}
    in_value = False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            ln = raw.strip()
            if ln == "VALUE":
                in_value = True
                continue
            if not in_value:
                continue
            if ln == "END":
                break
            m = _VAL.match(ln)
            if not m:
                continue
            name, val = m.group(1), m.group(2)
            c = _CPX.match(val)
            try:
                v = complex(float(c.group(1)), float(c.group(2))) if c else complex(float(val.split()[0]), 0.0)
            except ValueError:
                continue
            data.setdefault(name, []).append(v)
    if not data:
        sys.exit(f"ERROR: no swept values in {path}. The run must write PSF ASCII (not binary PSF).")
    return data


def find_raw(root: Path, name: str) -> Path:
    hits = [p for p in ([root / name] + sorted(root.rglob(name))) if p.is_dir()]
    if not hits:
        sys.exit(f"ERROR: result folder {name} not found under {root}. Run that netlist first; nothing is extrapolated.")
    return hits[0]


def trace(data: dict[str, list[complex]], name: str, path: Path) -> list[complex]:
    if name not in data:
        sys.exit(f"ERROR: {path} has no trace {name}; found {list(data)[:8]}. Was the netlist edited after `netlist`?")
    return data[name]


def rows_for_length(plan: dict, entry: dict, raw: Path) -> tuple[list[dict], dict]:
    dc, ag, ad = (read_sweep(raw / f) for f in ("dcVgs.dc", "acG.ac", "acD.ac"))
    vgs = [v.real for v in next(iter(dc.values()))]
    i_d = [abs(v.real) for v in trace(dc, "VD:p", raw / "dcVgs.dc")]
    gm = [abs(v.real) for v in trace(ag, "VD:p", raw / "acG.ac")]
    cgg = [abs(v.imag) / (2 * math.pi * plan["freq"]) for v in trace(ag, "VG:p", raw / "acG.ac")]
    gds = [abs(v.real) for v in trace(ad, "VD:p", raw / "acD.ac")]
    vdsat = [abs(v.real) for v in dc.get("M0:vdsat", [])]
    gains: dict[str, list[float | None]] = {}                   # column name -> gm/gds at that |VDS|, per VGS point
    for k, v in enumerate(plan.get("vds_extra") or []):
        fg, fd = raw / f"acG{k}.ac", raw / f"acD{k}.ac"
        if not (fg.is_file() and fd.is_file()):
            sys.exit(f"ERROR: {raw} has no {fg.name} / {fd.name}: the run does not match plan.json. Run the netlist again.")
        gm_k = [abs(x.real) for x in trace(read_sweep(fg), "VD:p", fg)]
        gds_k = [abs(x.real) for x in trace(read_sweep(fd), "VD:p", fd)]
        gains[f"gm_gds@{v:g}"] = [g / d if d > 0 else None for g, d in zip(gm_k, gds_k)]
    n = min(len(vgs), len(i_d), len(gm), len(cgg), len(gds))
    if n < 10:
        sys.exit(f"ERROR: only {n} sweep points in {raw}; expected the full VGS sweep.")
    w_um = plan["wref"] * 1e6
    pts = []
    for k in range(n):
        if i_d[k] <= 0 or gm[k] <= 0 or gds[k] <= 0 or cgg[k] <= 0:
            continue
        pts.append({"L": entry["l"] * 1e6, "gm_id": gm[k] / i_d[k], "id_w": i_d[k] / w_um, "gm_gds": gm[k] / gds[k],
                    "ft": gm[k] / (2 * math.pi * cgg[k]), "vgs": abs(vgs[k]),
                    "vdsat": vdsat[k] if len(vdsat) > k else None, "cgg_w": cgg[k] / w_um, "vds": plan["vds"],
                    **{name: (col[k] if len(col) > k else None) for name, col in gains.items()}})
    # Keep the branch where gm/ID falls as VGS rises: below it the current is leakage and the lookup is not unique.
    peak = max(range(len(pts)), key=lambda k: pts[k]["gm_id"])
    kept = [pts[peak]]
    for p in pts[peak + 1:]:
        if p["gm_id"] < kept[-1]["gm_id"]:
            kept.append(p)
    kept = [p for p in kept if p["id_w"] >= plan.get("min_id_w", 1e-9)]
    info = {"points": len(kept), "gm_id_max": kept[0]["gm_id"], "gm_id_min": kept[-1]["gm_id"],
            "id_w_max": kept[-1]["id_w"], "vdsat": bool(vdsat), "gains": list(gains)}
    return kept, info


def cmd_build(a):
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    plan["min_id_w"] = a.min_id_w
    root = Path(a.raw_root)
    rows, report, skipped = [], [], []
    for entry in plan["files"]:
        try:
            raw = find_raw(root, entry["raw"])
            kept, info = rows_for_length(plan, entry, raw)
        except (SystemExit, FileNotFoundError) as exc:
            if getattr(a, "allow_partial", False):
                skipped.append(f"L={entry['l']*1e6:.4g} um ({entry['raw']}): {exc}")
                continue
            sys.exit(
                f"ERROR: sweep result not found or incomplete for L={entry['l']*1e6:.4g} um ({entry['raw']}). "
                "Check spectre.out (some PDKs restrict channel length to a discrete set and stop on an off-grid L; "
                "pass --allow-partial to build from valid L runs only)."
            )
        rows += kept
        report.append((entry["l"], info))
    if not report:
        sys.exit("ERROR: no valid L runs found to build LUT")
    if skipped:
        for sk in skipped:
            print("SKIPPED:", sk)
    dest = Path(a.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# model={plan['model']} type={plan['type']} W={spice(plan['wref'])} {plan['inst_params']} "
                 f"|VDS|={spice(plan['vds'])} T={plan['temp']:g}C ; L in um, id_w in A/um, cgg_w in F/um\n")
        columns = COLUMNS + report[0][1]["gains"]
        w = csv.writer(fh)
        w.writerow(columns)
        for r in rows:
            w.writerow(["" if r.get(c) is None else f"{r[c]:.6g}" for c in columns])
    print(f"LUT written: {dest}  ({len(rows)} rows, {len(report)} lengths)")
    print(f"  device: {plan['model']} ({plan['type']}), W={spice(plan['wref'])} {plan['inst_params']}, |VDS|={spice(plan['vds'])}, T={plan['temp']:g} C")
    print("  L [um]   points   gm/ID range [1/V]   max ID/W [A/um]")
    warn = []
    for l, info in report:
        print(f"  {l * 1e6:<8.4g} {info['points']:<8} {info['gm_id_min']:.2f} .. {info['gm_id_max']:.2f}       {info['id_w_max']:.3g}")
        if not 20 <= info["gm_id_max"] <= 45:
            warn.append(f"L={l * 1e6:.4g} um: maximum gm/ID {info['gm_id_max']:.1f} is outside 20..45 1/V "
                        "(weak-inversion limit is 1/(n*UT)): wrong device terminals, wrong temperature or a leaky device")
        if info["gm_id_min"] > 8:
            warn.append(f"L={l * 1e6:.4g} um: the sweep stops at gm/ID {info['gm_id_min']:.1f}; strong inversion "
                        "below that is not in the table (the supply limits VGS)")
    if report[0][1]["gains"]:
        print(f"  gm_gds = intrinsic gain at |VDS| = {spice(plan['vds'])}; columns {', '.join(report[0][1]['gains'])} = the "
              "same at lower |VDS|. The sizing tools interpolate at each device's own |VDS|.")
    else:
        print("  no gm_gds@<|VDS|> columns (--vds-extra was empty): gain predictions hold only near "
              f"|VDS| = {spice(plan['vds'])}.")
    if not report[0][1]["vdsat"]:
        print("  vdsat column is empty: the device does not publish M0:vdsat. Use 2/(gm/ID) as the headroom estimate.")
    for msg in warn:
        print("WARNING:", msg)
    print("Use: python analog_calc.py lut --table <this file> --l <L in um> --gm-id <g> --gm <gm>")


# ---------------------------------------------------------------- show

def cmd_show(a):
    with open(a.table, newline="", encoding="utf-8-sig") as fh:
        recs = list(csv.DictReader(ln for ln in fh if not ln.lstrip().startswith("#")))
    if not recs or not {"L", "gm_id", "id_w"} <= set(recs[0]):
        sys.exit(f"ERROR: {a.table} is not a LUT (needs columns L, gm_id, id_w)")
    by_l: dict[float, list[dict]] = {}
    for r in recs:
        by_l.setdefault(float(r["L"]), []).append(r)
    cols = [c for c in list(recs[0])[1:] if recs[0].get(c, "") != ""]
    print(f"LUT {a.table}: {len(recs)} rows")
    if a.gm_id is None:
        print("  L [um]   rows   gm/ID range [1/V]")
        for l in sorted(by_l):
            g = [float(r["gm_id"]) for r in by_l[l]]
            print(f"  {l:<8.4g} {len(g):<6} {min(g):.2f} .. {max(g):.2f}")
        return
    print(f"  row nearest to gm/ID = {a.gm_id:g} for each L:")
    print("  " + "  ".join(f"{c:>9}" for c in ["L"] + cols))
    for l in sorted(by_l):
        g = [float(r["gm_id"]) for r in by_l[l]]
        if not min(g) <= a.gm_id <= max(g):
            print(f"  {l:>9.4g}  gm/ID {a.gm_id:g} is outside {min(g):.2f} .. {max(g):.2f}")
            continue
        r = min(by_l[l], key=lambda rec: abs(float(rec["gm_id"]) - a.gm_id))
        print("  " + "  ".join(f"{float(r[c]):>9.4g}" for c in ["L"] + cols))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("netlist", help="write the characterisation netlists and plan.json")
    s.add_argument("--from-netlist", help="exported testbench netlist: its include lines (models, section) are copied")
    s.add_argument("--include", action="append", help="model file path (repeatable); use with --section")
    s.add_argument("--section", help="model section for --include (e.g. the typical corner)")
    s.add_argument("--model", required=True, help="device model or subcircuit name as it appears in a netlist")
    s.add_argument("--type", required=True, choices=["n", "p"])
    s.add_argument("--vdd", required=True, type=num, help="supply of this device type; VGS is swept 0..VDD")
    s.add_argument("--wref", required=True, type=num, help="total width of the reference device (e.g. 2u)")
    s.add_argument("--inst-params", default="", help='other instance parameters, copied as text (e.g. "nf=4")')
    s.add_argument("--lengths", required=True, help="comma-separated legal lengths (e.g. 0.18u,0.36u,0.72u)")
    s.add_argument("--vds", type=num, help="|VDS| of the sweep; default VDD/2")
    s.add_argument("--vds-extra", default="0.1,0.15,0.2,0.3",
                   help="lower |VDS| values at which the gain is measured again (columns gm_gds@<value>); "
                        'default 0.1,0.15,0.2,0.3; "" = none')
    s.add_argument("--step", type=num, default=0.01, help="VGS step, default 10m")
    s.add_argument("--temp", type=float, default=27.0)
    s.add_argument("--freq", type=num, default=1e6, help="AC frequency for gm, gds, cgg; default 1M")
    s.add_argument("--l-param", default="l", help="instance parameter name of the length, default l")
    s.add_argument("--w-param", default="w", help="instance parameter name of the total width, default w")
    s.add_argument("--out-dir", required=True)
    s.set_defaults(fn=cmd_netlist)

    s = sub.add_parser("build", help="PSF ASCII results -> LUT CSV")
    s.add_argument("--plan", required=True, help="plan.json written by `netlist`")
    s.add_argument("--raw-root", required=True, help="folder that contains the <name>.raw result folders")
    s.add_argument("--out", required=True, help="LUT CSV to write")
    s.add_argument("--min-id-w", type=num, default=1e-9, help="drop rows below this ID/W [A/um], default 1n")
    s.add_argument("--allow-partial", action="store_true", help="skip lengths that failed PDK discrete-L binning instead of aborting")
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("show", help="summary of a LUT, or the row nearest to one gm/ID")
    s.add_argument("table")
    s.add_argument("--gm-id", type=float)
    s.set_defaults(fn=cmd_show)

    a = p.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
