#!/usr/bin/env python3
"""Turn simulation results into the `metric,condition,value` CSV used by the design flow. Pure Python, no bridge needed.

  scalars  Maestro scalar readback (the SKILL list printed by vb.read_maestro_scalars, e.g.
           (("A0" 32.1) ("GBW" 6.1e+07) ("PM" nil)) ) -> rows for one condition
  detail   Maestro "Detail" CSV export (vb.export_maestro_csv) -> rows; column names are auto-detected,
           or given explicitly with --metric-col / --value-col / --cond-col (use --show-columns first)
  merge    combine several metric,condition,value files into one
  dcmatch  the N-sigma variation printed by a Spectre dcmatch analysis (spectre.out) -> one row, plus the
           per-device contributions on the screen. A variation of exactly 0 is written as INVALID.
  mc       Monte Carlo of a DC quantity: reads every iteration's operating-point file in the raw folder
           (savefamilyplots=yes), evaluates one expression of saved nets, writes <metric>_mean, <metric>_sigma and
           <metric>_3s (= |mean| + 3 sigma). A sigma of exactly 0 is written as INVALID.
  noise    a Spectre noise result file: integrated output and input-referred RMS noise in a band -> rows, plus each
           device's share (thermal / flicker) on the screen = which device to change.
  pnoise   oscillator or clock phase noise from a pss + pnoise run: carrier frequency and amplitude, L(df) in dBc/Hz
           at chosen offsets with the device shares, 1/f^3 corner, RMS jitter in a band, freq,l_dbc CSV.

Values that are missing or not numeric become INVALID (an expression that evaluated to nil / "eval err")
so spec_check.py reports them as a bench problem, not as a design failure.

Examples
  python results_to_csv.py scalars --text '(("A0" 32.1) ("GBW" 6.1e+07))' --condition tt_27 --out results.csv
  python results_to_csv.py scalars --file scalars.txt --condition ss_125 --out results.csv --append
  python results_to_csv.py detail mae.csv --show-columns
  python results_to_csv.py detail mae.csv --out results.csv --condition tt_27
  python results_to_csv.py merge tt.csv ss.csv ff.csv --out results.csv
  python results_to_csv.py dcmatch run/tb_dcmm/spectre.out --metric Vos3s --condition tt_27 --out results.csv --append
  python results_to_csv.py mc run/tb_mc/tb_mc.raw --expr "VOUT-VIN" --metric Vos --unit mV --condition tt_27 --out results.csv --append
  python results_to_csv.py noise run/tb_noise/tb_noise.raw/noiseOut.noise --f1 1k --f2 100M --metric Vn --unit uV --condition tt_27 --out results.csv --append
"""
from __future__ import annotations

import argparse
import ast
import csv
import math
import re
import sys
from pathlib import Path

HEADER = ["metric", "condition", "value"]
SI = {"a": 1e-18, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
_NUM = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([afpnumkKMGT]?)$")


def to_number(tok) -> float | None:
    """Parse '1.2e-6', '900.0m', '12u', 3.3 -> float; anything else -> None."""
    if isinstance(tok, (int, float)):
        return float(tok)
    m = _NUM.match(str(tok).strip())
    if not m:
        return None
    return float(m.group(1)) * (SI[m.group(2)] if m.group(2) else 1.0)


# ---------------------------------------------------------------- SKILL list parser

def parse_skill_list(text: str):
    """Parse a printed SKILL list into nested Python lists. Strings -> str, numbers -> float, nil -> None, t -> True."""
    tokens = re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', text)
    pos = 0

    def atom(tok):
        if tok.startswith('"'):
            return bytes(tok[1:-1], "utf-8").decode("unicode_escape") if "\\" in tok else tok[1:-1]
        if tok == "nil":
            return None
        if tok == "t":
            return True
        num = to_number(tok)
        return num if num is not None else tok

    def parse():
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        if tok == "(":
            out = []
            while pos < len(tokens) and tokens[pos] != ")":
                out.append(parse())
            pos += 1
            return out
        if tok == ")":
            raise ValueError("unbalanced ')'")
        return atom(tok)

    items = []
    while pos < len(tokens):
        items.append(parse())
    return items[0] if len(items) == 1 else items


def scalars_to_rows(text: str, condition: str, rename: dict[str, str] | None = None) -> list[list[str]]:
    data = parse_skill_list(text)
    if data is None:
        return []
    if data and not isinstance(data[0], list):       # a single ("name" value) pair
        data = [data]
    rows = []
    for item in data:
        if not isinstance(item, list) or not item or not isinstance(item[0], str):
            continue
        name = (rename or {}).get(item[0], item[0])
        val = item[1] if len(item) > 1 else None
        if isinstance(val, bool) or val is None or isinstance(val, list):
            rows.append([name, condition, "INVALID"])
        elif isinstance(val, float):
            rows.append([name, condition, repr(val)])
        else:                                          # e.g. a waveform object printed as a symbol
            num = to_number(val)
            rows.append([name, condition, repr(num) if num is not None else "INVALID"])
    return rows


# ---------------------------------------------------------------- Detail CSV

METRIC_NAMES = ("output", "name", "expression", "outputs", "spec name", "measure")
VALUE_NAMES = ("nominal", "value", "result", "results")
COND_NAMES = ("corner", "condition", "point")
TEST_NAMES = ("test", "test name")


def find_header(rows: list[list[str]]) -> int:
    for i, r in enumerate(rows[:30]):
        low = [c.strip().lower() for c in r]
        if any(c in METRIC_NAMES for c in low) and (any(c in VALUE_NAMES for c in low) or len(r) > 2):
            return i
    return 0


def pick(header: list[str], wanted: str | None, candidates) -> int | None:
    low = [h.strip().lower() for h in header]
    if wanted:
        if wanted.strip().lower() not in low:
            sys.exit(f"ERROR: column {wanted!r} not found. Columns are: {header}")
        return low.index(wanted.strip().lower())
    for c in candidates:
        if c in low:
            return low.index(c)
    return None


def detail_to_rows(path: str, a) -> list[list[str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        raw = [r for r in csv.reader(fh) if any(c.strip() for c in r)]
    if not raw:
        sys.exit(f"ERROR: {path} is empty")
    h = find_header(raw)
    header, body = raw[h], raw[h + 1:]
    if a.show_columns:
        print("header row:", h)
        for i, col in enumerate(header):
            sample = next((r[i] for r in body if i < len(r) and r[i].strip()), "")
            print(f"  [{i}] {col!r:<28} e.g. {sample!r}")
        sys.exit(0)
    mi = pick(header, a.metric_col, METRIC_NAMES)
    if mi is None:
        sys.exit(f"ERROR: cannot find the metric column. Run with --show-columns and pass --metric-col. Columns: {header}")
    ti = pick(header, a.test_col, TEST_NAMES)
    rows = []
    if a.cond_cols:                                   # wide format: one column per condition
        wanted = [c.strip() for c in a.cond_cols.split(",")]
        idx = [pick(header, w, ()) for w in wanted]
        for r in body:
            if a.test and ti is not None and r[ti].strip() != a.test:
                continue
            for w, j in zip(wanted, idx):
                rows.append([r[mi].strip(), w, r[j].strip() if j < len(r) else ""])
    else:
        vi = pick(header, a.value_col, VALUE_NAMES)
        if vi is None:
            sys.exit(f"ERROR: cannot find the value column. Run with --show-columns and pass --value-col. Columns: {header}")
        ci = pick(header, a.cond_col, COND_NAMES) if (a.cond_col or not a.condition) else None
        for r in body:
            if len(r) <= max(mi, vi) or not r[mi].strip():
                continue
            if a.test and ti is not None and r[ti].strip() != a.test:
                continue
            cond = a.condition or (r[ci].strip() if ci is not None and ci < len(r) and r[ci].strip() else "nominal")
            rows.append([r[mi].strip(), cond, r[vi].strip()])
    out = []
    for name, cond, val in rows:
        num = to_number(val)
        out.append([name, cond, repr(num) if num is not None else "INVALID"])
    return out


# ---------------------------------------------------------------- dcmatch (spectre.out)

_VOLT = {"V": 1.0, "mV": 1e-3, "uV": 1e-6, "nV": 1e-9, "A": 1.0, "mA": 1e-3, "uA": 1e-6, "nA": 1e-9, "pA": 1e-12}
_DCM_HEAD = re.compile(r"DC Device Matching Analysis `([^']+)' at (\S+)")
_DCM_TOTAL = re.compile(r"=\s*([-+\d.eE]+)\s*(\w+)\s*\+/-\s*([-+\d.eE]+)\s*(\w+)\s*\((\d+)-sigma")
_DCM_DEV = re.compile(r"^\s*([-+\d.eE]+)\s*(nV|uV|mV|V|pA|nA|uA|mA|A)\s+(\S+)\s*$")


def parse_dcmatch(text: str) -> list[dict]:
    """One dict per dcmatch analysis in a spectre.out: name, output, nominal, variation [V or A], n-sigma, devices."""
    blocks, cur = [], None
    for ln in text.splitlines():
        head = _DCM_HEAD.search(ln)
        if head:
            cur = {"name": head.group(1), "output": head.group(2), "nominal": None, "variation": None, "nsigma": None,
                   "devices": []}
            blocks.append(cur)
            continue
        if cur is None:
            continue
        tot = _DCM_TOTAL.search(ln)
        if tot and tot.group(2) in _VOLT and tot.group(4) in _VOLT:
            cur["nominal"] = float(tot.group(1)) * _VOLT[tot.group(2)]
            cur["variation"] = float(tot.group(3)) * _VOLT[tot.group(4)]
            cur["nsigma"] = int(tot.group(5))
            cur = None
            continue
        dev = _DCM_DEV.match(ln)
        if dev:
            cur["devices"].append((dev.group(3), float(dev.group(1)) * _VOLT[dev.group(2)]))
    return blocks


def dcmatch_rows(a) -> tuple[list[list[str]], int]:
    text = Path(a.log).read_text(encoding="utf-8", errors="replace")
    blocks = parse_dcmatch(text)
    if a.analysis:
        blocks = [b for b in blocks if b["name"] == a.analysis]
    if not blocks:
        sys.exit(f"ERROR: no dcmatch result" + (f" named {a.analysis!r}" if a.analysis else "") + f" in {a.log}. "
                 "Run the analysis with where=logfile and give that run's spectre.out.")
    b = blocks[0]
    scale = {"V": 1.0, "mV": 1e3, "uV": 1e6}[a.unit]
    print(f"dcmatch `{b['name']}` at {b['output']}: nominal {b['nominal']:.6g}, "
          f"{b['nsigma']}-sigma variation {b['variation'] * scale:.4g} {a.unit}")
    for dev, sig in sorted(b["devices"], key=lambda d: -abs(d[1])):
        print(f"  {dev:<24} {sig * scale:.4g} {a.unit}")
    if not b["variation"]:
        print("INVALID: the variation is exactly 0. The simulation ran, but this model section has no mismatch\n"
              "statistics (or method=standard was used on models that describe mismatch in statistics blocks).\n"
              "Include the PDK section that carries local mismatch, use method=statistics variations=mismatch, rerun.")
        return [[a.metric, a.condition, "INVALID"]], 1
    return [[a.metric, a.condition, repr(b["variation"] * scale)]], 0


# ---------------------------------------------------------------- PSF ASCII (text) result files

def psf_point_values(path: Path) -> dict[str, float]:
    """Scalar values of a single-point PSF ASCII file (a DC operating point): {"VOUT": 0.59, "V_VDD:p": -9.7e-05}."""
    values, inside = {}, False
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.strip() == "VALUE":
            inside = True
        elif inside:
            m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+"[^"]*"\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)(?:\s+PROP\(.*)?\s*$', ln)
            if m:
                try:
                    values[m.group(1)] = float(m.group(2))
                except ValueError:
                    pass
    return values


def eval_expr(expr: str, values: dict[str, float]) -> float:
    """`VOUT-VIN`, `abs(V_VDD:p)*VDD`: + - * / ** ( ) abs() on saved signal names and numbers."""
    names = {}
    text = expr
    for k, name in enumerate(sorted(values, key=len, reverse=True)):      # longest first: `XDUT.TAIL` before `TAIL`
        if name in text:
            text = re.sub(rf"(?<![\w.:\\]){re.escape(name)}(?![\w.:\\])", f"_s{k}_", text)
            names[f"_s{k}_"] = values[name]

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in names:
                raise KeyError(node.id)
            return names[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return -ev(node.operand) if isinstance(node.op, ast.USub) else ev(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            x, y = ev(node.left), ev(node.right)
            return {ast.Add: x + y, ast.Sub: x - y, ast.Mult: x * y, ast.Div: x / y if y else float("nan"),
                    ast.Pow: x ** y}[type(node.op)]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "abs" and len(node.args) == 1:
            return abs(ev(node.args[0]))
        raise ValueError("only + - * / ** ( ) abs() are allowed")

    try:
        return ev(ast.parse(text, mode="eval"))
    except KeyError as exc:
        sys.exit(f"ERROR: {str(exc)} in --expr is not a saved signal. Saved: {', '.join(sorted(values))}")
    except (SyntaxError, ValueError) as exc:
        sys.exit(f"ERROR: cannot evaluate --expr {expr!r}: {exc}")


def mc_rows(a) -> tuple[list[list[str]], int]:
    raw = Path(a.raw_dir)
    files = sorted(p for p in raw.glob(f"*-[0-9]*_{a.file}") if re.search(rf"-\d+_{re.escape(a.file)}$", p.name))
    if not files:
        sys.exit(f"ERROR: no Monte Carlo iteration files `<name>-<nnn>_{a.file}` in {raw}. Run the montecarlo analysis "
                 f"with savefamilyplots=yes and a child analysis whose result file is {a.file} (see --file).")
    scale = {"V": 1.0, "mV": 1e3, "uV": 1e6, "A": 1.0, "mA": 1e3, "uA": 1e6, "": 1.0}[a.unit]
    samples = [eval_expr(a.expr, psf_point_values(p)) * scale for p in files]
    bad = [p.name for p, v in zip(files, samples) if not math.isfinite(v)]
    named = [(v, p.name) for p, v in zip(files, samples) if math.isfinite(v)]
    samples = [v for v in samples if math.isfinite(v)]
    n = len(samples)
    if n < 2:
        sys.exit(f"ERROR: only {n} usable iteration(s); a sigma needs at least 2")
    mean = sum(samples) / n
    sigma = math.sqrt(sum((v - mean) ** 2 for v in samples) / (n - 1))
    log = raw.parent / "spectre.out"
    seed = runs = None
    if log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"\bseed\s*=\s*(\d+)", text)
        seed = m.group(1) if m else None
        m = re.search(r"iteration\s*=\s*\(\s*\d+\s*->\s*(\d+)\s*\)", text)
        runs = int(m.group(1)) if m else None
    nominal = raw / a.file
    print(f"Monte Carlo of `{a.expr}` [{a.unit or 'as saved'}]: {n} iterations"
          + (f" of {runs} requested" if runs else "") + (f", seed {seed}" if seed else ""))
    if nominal.is_file():
        print(f"  nominal run     {eval_expr(a.expr, psf_point_values(nominal)) * scale:.5g}")
    print(f"  mean            {mean:.5g}   (systematic part)")
    print(f"  sigma           {sigma:.5g}   (random part; known to about +-{100 / math.sqrt(2 * (n - 1)):.0f} % with {n} samples)")
    print(f"  |mean|+3 sigma  {abs(mean) + 3 * sigma:.5g}")
    if mean and abs(mean) > 10 * sigma:                  # a level (reference, bias), not an offset: relative spread
        print(f"  3 sigma / mean  {300 * sigma / abs(mean):.3g} %")
    print(f"  min / max       {min(samples):.5g} / {max(samples):.5g}")
    rc = 0
    # A second operating state (start-up failure, latch) shows as samples far from the main group, not as a wide Gaussian.
    ordered = sorted(samples)
    median = ordered[n // 2]
    mad = sorted(abs(v - median) for v in samples)[n // 2] * 1.4826
    far = sorted((v, name) for v, name in named if mad > 0 and abs(v - median) > 6 * mad)
    if far:
        core = [v for v in samples if abs(v - median) <= 6 * mad]
        c_mean = sum(core) / len(core)
        c_sigma = math.sqrt(sum((v - c_mean) ** 2 for v in core) / max(1, len(core) - 1))
        print(f"WARNING: {len(far)} of {n} samples are more than 6 robust sigma from the median ({median:.5g}): e.g. "
              + ", ".join(f"{v:.4g} ({name})" for v, name in far[:3]) + ".\n"
              "  This is another operating state (start-up failure, a latched node, a device out of saturation), not "
              "mismatch spread:\n  open one of these iterations, find the state, fix it, rerun. "
              f"Main group only: mean {c_mean:.5g}, sigma {c_sigma:.5g} ({len(core)} samples).")
        rc = 1
    if bad or (runs and n < runs):
        print(f"WARNING: {len(bad) + max(0, (runs or n) - n - len(bad))} iteration(s) gave no value"
              + (f" (first: {bad[0]})" if bad else "") + ": read spectre.out; a failed sample is a result, not noise.")
        rc = 1
    if n < 200:
        print(f"NOTE: {n} samples estimate sigma only roughly; use >= 200 for a 3-sigma statement.")
    if sigma == 0:
        print("INVALID: every iteration gave the same value. The model section has no mismatch statistics (or\n"
              "variations= does not select them). Include the PDK section that carries local mismatch and rerun.")
        return [[f"{a.metric}_{s}", a.condition, "INVALID"] for s in ("mean", "sigma", "3s")], 1
    return [[f"{a.metric}_mean", a.condition, repr(mean)], [f"{a.metric}_sigma", a.condition, repr(sigma)],
            [f"{a.metric}_3s", a.condition, repr(abs(mean) + 3 * sigma)]], rc


def parse_psf_noise(text: str) -> tuple[list[float], dict[str, list], dict[str, list[str]]]:
    """A Spectre noise result (PSF ASCII): (freq, {signal: [value or [struct fields] per freq]}, {signal: field names})."""
    lines = text.splitlines()
    structs: dict[str, list[str]] = {}
    traces: dict[str, str] = {}
    section, cur, depth = "", None, 0
    freq: list[float] = []
    data: dict[str, list] = {}
    k = 0
    while k < len(lines):
        ln = lines[k].strip()
        k += 1
        if ln in ("HEADER", "TYPE", "SWEEP", "TRACE", "VALUE", "END"):
            section, cur = ln, None
            continue
        if section == "TYPE":
            m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+STRUCT\(', ln)
            if m and depth == 0:
                cur, depth = m.group(1), 1
                structs[cur] = []
                continue
            if cur is not None:
                f = re.match(r'^"(\w+)"\s+FLOAT', ln)
                if f and depth == 1:
                    structs[cur].append(f.group(1))
                depth += ln.count("(") - ln.count(")")
                if depth <= 0:
                    cur, depth = None, 0
        elif section == "TRACE":
            m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+"((?:[^"\\]|\\.)+)"', ln)
            if m:
                traces[m.group(1)] = m.group(2)
        elif section == "VALUE":
            m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+(.*)$', ln)
            if not m:
                continue
            name, rest = m.group(1), m.group(2).strip()
            if rest == "(":
                vals = []
                while k < len(lines) and lines[k].strip() != ")":
                    vals.append(float(lines[k].strip()))
                    k += 1
                k += 1
                data.setdefault(name, []).append(vals)
            else:
                try:
                    v = float(rest)
                except ValueError:
                    continue
                if name in ("freq", "relative frequency"):
                    freq.append(v)
                else:
                    data.setdefault(name, []).append(v)
    fields = {name: structs.get(traces.get(name, ""), []) for name in data}
    return freq, data, fields


def _integrate(f: list[float], y: list[float], f1: float, f2: float) -> float:
    pts = [(x, v) for x, v in zip(f, y) if f1 <= x <= f2]
    return sum((pts[i + 1][0] - pts[i][0]) * (pts[i][1] + pts[i + 1][1]) / 2 for i in range(len(pts) - 1))


def noise_rows(a) -> tuple[list[list[str]], int]:
    freq, data, fields = parse_psf_noise(Path(a.file).read_text(encoding="utf-8", errors="replace"))
    if len(freq) < 2 or "out" not in data:
        sys.exit(f"ERROR: {a.file} is not a Spectre noise result with an `out` signal (give <raw>/<noise name>.noise)")
    f1 = to_number(a.f1) if a.f1 else freq[0]
    f2 = to_number(a.f2) if a.f2 else freq[-1]
    if f1 is None or f2 is None or f1 >= f2 or f1 < freq[0] * 0.999 or f2 > freq[-1] * 1.001:
        sys.exit(f"ERROR: band {a.f1}..{a.f2} is not inside the simulated sweep {freq[0]:g}..{freq[-1]:g} Hz")
    scale = {"V": 1.0, "mV": 1e3, "uV": 1e6, "nV": 1e9}[a.unit]
    out2 = _integrate(freq, [v * v for v in data["out"]], f1, f2)
    out_rms = math.sqrt(out2)
    print(f"Noise in {f1:g} .. {f2:g} Hz  (integral of the density squared)")
    print(f"  output RMS            {out_rms * scale:.4g} {a.unit}")
    rows = [[f"{a.metric}_out", a.condition, repr(out_rms * scale)]] if a.metric else []
    if "gain" in data:
        i1 = min(range(len(freq)), key=lambda j: abs(freq[j] - f1))
        gain = abs(data["gain"][i1])
        if gain > 0:
            print(f"  input-referred RMS    {out_rms / gain * scale:.4g} {a.unit}   (= output RMS / gain at {freq[i1]:g} Hz, {gain:.4g} V/V)")
            if a.metric:
                rows.append([f"{a.metric}_in", a.condition, repr(out_rms / gain * scale)])
    for spot in a.spot or []:
        fs = to_number(spot)
        if fs is None:
            sys.exit(f"ERROR: --spot {spot!r} is not a frequency")
        i = min(range(len(freq)), key=lambda j: abs(math.log(freq[j] / fs)))
        txt = f"  density at {freq[i]:.4g} Hz   out {data['out'][i] * 1e9:.4g} nV/sqrt(Hz)"
        if "in" in data:
            txt += f", input-referred {data['in'][i] * 1e9:.4g} nV/sqrt(Hz)"
        print(txt)
    shares = []
    for name, series in data.items():
        if not series or not isinstance(series[0], list) or "total" not in fields.get(name, []):
            continue
        names = fields[name]
        part = {fld: _integrate(freq, [s[names.index(fld)] for s in series], f1, f2) for fld in names}
        thermal = sum(v for fld, v in part.items() if fld not in ("total", "fn"))
        shares.append((part["total"], name, thermal, part.get("fn", 0.0)))
    if shares and out2 > 0:
        print("  share of the output noise power, largest first (thermal / flicker part of that device):")
        for total, name, thermal, flicker in sorted(shares, reverse=True)[:a.top]:
            print(f"    {name:<24} {100 * total / out2:5.1f} %   ({100 * thermal / out2:.1f} / {100 * flicker / out2:.1f})")
        rest = out2 - sum(s[0] for s in shares)
        if abs(rest) > 0.005 * out2:
            print(f"    {'(sources and resistors)':<24} {100 * rest / out2:5.1f} %")
    if out_rms == 0:
        print("INVALID: the output noise is exactly 0: wrong output nodes or every device is noiseless.")
        return [[r[0], r[1], "INVALID"] for r in rows], 1
    return rows, 0


def pss_harmonics(path: Path, node: str) -> tuple[list[float], list[float]]:
    """(frequencies, peak amplitudes) of one node in a `<pss>.fd.pss` file (PSF ASCII, complex values)."""
    freqs, amps = [], []
    inside = False
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = ln.strip()
        if s == "VALUE":
            inside = True
        elif inside:
            m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+(.*)$', s)
            if not m:
                continue
            if m.group(1) == "freq":
                freqs.append(float(m.group(2)))
            elif m.group(1) == node:
                c = re.match(r"^\(\s*(\S+)\s+(\S+)\s*\)$", m.group(2))
                amps.append(math.hypot(float(c.group(1)), float(c.group(2))) if c else abs(float(m.group(2).split()[0])))
    return freqs, amps


def pnoise_rows(a) -> tuple[list[list[str]], int]:
    raw = Path(a.raw_dir)
    fd, pn = raw / f"{a.pss}.fd.pss", raw / f"{a.pnoise}.pnoise"
    for f in (fd, pn):
        if not f.is_file():
            sys.exit(f"ERROR: {f} not found. Give the statement names with --pss / --pnoise (files <name>.fd.pss, <name>.pnoise).")
    freqs, amps = pss_harmonics(fd, a.node)
    if len(amps) < 2 or amps[a.harmonic] <= 0:
        sys.exit(f"ERROR: node {a.node!r} has no harmonic {a.harmonic} in {fd.name}: save the node and check the name.")
    f0, a1 = freqs[a.harmonic], amps[a.harmonic]
    offs, data, fields = parse_psf_noise(pn.read_text(encoding="utf-8", errors="replace"))
    if len(offs) < 2 or "out" not in data:
        sys.exit(f"ERROR: {pn.name} has no `out` sweep")
    # single-sideband noise density (rms V/sqrt(Hz)) relative to the carrier (peak amplitude a1 -> power a1^2/2)
    l_dbc = [20 * math.log10(v * math.sqrt(2) / a1) if v > 0 else -400.0 for v in data["out"]]
    print(f"Phase noise of {a.node} from {a.pss} + {a.pnoise}: L(df) = 20*log10(out*sqrt(2)/A1), single sideband")
    print(f"  carrier         {f0:.6g} Hz, amplitude {a1:.4g} V peak (harmonic {a.harmonic}); DC level {amps[0]:.4g} V")
    for spot in a.spot or ["1M"]:
        fs = to_number(spot)
        i = min(range(len(offs)), key=lambda j: abs(math.log(offs[j] / fs)))
        txt = f"  L({offs[i]:.4g} Hz)   {l_dbc[i]:.1f} dBc/Hz"
        parts = []
        for name, series in data.items():
            if series and isinstance(series[0], list) and "total" in fields.get(name, []):
                names = fields[name]
                tot = series[i][names.index("total")]
                fl = series[i][names.index("fn")] if "fn" in names else 0.0
                parts.append((tot, name, fl))
        if parts and data["out"][i] > 0:
            o2 = data["out"][i] ** 2
            txt += "   shares: " + ", ".join(f"{n} {100 * t_ / o2:.0f} % ({100 * f_ / o2:.0f} % flicker)"
                                             for t_, n, f_ in sorted(parts, reverse=True)[:a.top])
        print(txt)
    slopes = [(l_dbc[i + 1] - l_dbc[i]) / math.log10(offs[i + 1] / offs[i]) for i in range(len(offs) - 1)]
    corner = next((offs[i] for i in range(len(slopes)) if slopes[i] > -25), None)
    if corner and slopes[0] < -27:
        print(f"  1/f^3 corner    about {corner:.3g} Hz (slope changes from -30 to -20 dB/decade)")
    f1 = to_number(a.f1) if a.f1 else offs[0]
    f2 = to_number(a.f2) if a.f2 else offs[-1]
    lin = [10 ** (v / 10) for v in l_dbc]
    jit = math.sqrt(2 * _integrate(offs, lin, f1, f2)) / (2 * math.pi * f0)
    print(f"  RMS jitter      {jit * 1e15:.4g} fs, free-running, integrated {f1:g} .. {f2:g} Hz "
          "(a PLL removes the part inside its bandwidth)")
    if a.csv_out:
        dest = Path(a.csv_out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["freq", "l_dbc"])
            w.writerows([[repr(x), repr(y)] for x, y in zip(offs, l_dbc)])
        print(f"  CSV_SAVED: {dest}  (freq,l_dbc for `analog_calc.py jitter` / the PLL noise budget)")
    rows = []
    if a.metric:
        i = min(range(len(offs)), key=lambda j: abs(math.log(offs[j] / to_number((a.spot or ['1M'])[0]))))
        rows = [[f"{a.metric}_f0", a.condition, repr(f0)], [f"{a.metric}_pn", a.condition, repr(l_dbc[i])],
                [f"{a.metric}_jit_fs", a.condition, repr(jit * 1e15)]]
    return rows, 0


# ---------------------------------------------------------------- output

def read_results(path: Path) -> dict[tuple[str, str], str]:
    table: dict[tuple[str, str], str] = {}
    if not path.exists():
        return table
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            table[(r["metric"], r.get("condition") or "nominal")] = r.get("value", "")
    return table


def write_results(path: Path, rows: list[list[str]], append: bool) -> None:
    table = read_results(path) if append else {}
    for name, cond, val in rows:
        table[(name, cond)] = val                     # a newer value replaces the same metric+condition
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(HEADER)
        for (name, cond), val in table.items():
            w.writerow([name, cond, val])
    bad = [f"{n}@{c}" for (n, c), v in table.items() if v in ("INVALID", "NOT RUN", "")]
    print(f"WROTE {path}: {len(table)} rows ({len(rows)} new/updated)")
    if bad:
        print("INVALID / NOT RUN:", ", ".join(bad), "-> fix the bench or the expression before judging the design")


def parse_rename(items) -> dict[str, str]:
    out = {}
    for it in items or []:
        if "=" not in it:
            sys.exit(f"--rename needs OLD=NEW, got {it!r}")
        old, new = it.split("=", 1)
        out[old] = new
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scalars")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--text", help="the SKILL list string")
    g.add_argument("--file", help="file containing the SKILL list string")
    s.add_argument("--condition", required=True, help="condition name, e.g. tt_27 (must match spec.json)")
    s.add_argument("--rename", action="append", help="OLD=NEW metric rename (repeatable)")
    s.add_argument("--out", required=True)
    s.add_argument("--append", action="store_true", help="keep rows already in --out (same metric+condition is replaced)")

    s = sub.add_parser("detail")
    s.add_argument("csv")
    s.add_argument("--show-columns", action="store_true")
    s.add_argument("--metric-col")
    s.add_argument("--value-col")
    s.add_argument("--cond-col", help="column holding the corner/condition name (long format)")
    s.add_argument("--cond-cols", help="comma list of columns, one per condition (wide format)")
    s.add_argument("--test-col")
    s.add_argument("--test", help="keep only rows of this test")
    s.add_argument("--condition", help="force one condition name for all rows")
    s.add_argument("--rename", action="append")
    s.add_argument("--out")
    s.add_argument("--append", action="store_true")

    s = sub.add_parser("merge")
    s.add_argument("files", nargs="+")
    s.add_argument("--out", required=True)

    s = sub.add_parser("dcmatch")
    s.add_argument("log", help="spectre.out of a run whose dcmatch analysis used where=logfile")
    s.add_argument("--metric", required=True, help="metric name in spec.json, e.g. Vos3s")
    s.add_argument("--unit", choices=["V", "mV", "uV"], default="mV", help="unit of the value written (default mV)")
    s.add_argument("--analysis", help="dcmatch statement name when the log has several")
    s.add_argument("--condition", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--append", action="store_true")

    s = sub.add_parser("mc")
    s.add_argument("raw_dir", help="the .raw folder of a run with `montecarlo ... savefamilyplots=yes { dcOp dc }`")
    s.add_argument("--expr", required=True, help='expression of saved nets / currents, e.g. "VOUT-VIN"')
    s.add_argument("--file", default="dcOp.dc", help="result file of the child analysis (default dcOp.dc)")
    s.add_argument("--metric", required=True, help="base name; rows <metric>_mean, <metric>_sigma, <metric>_3s are written")
    s.add_argument("--unit", choices=["V", "mV", "uV", "A", "mA", "uA", ""], default="mV",
                   help='unit of the values written (default mV; "" = as saved)')
    s.add_argument("--condition", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--append", action="store_true")

    s = sub.add_parser("noise")
    s.add_argument("file", help="<raw folder>/<noise statement name>.noise")
    s.add_argument("--f1", help="lower band edge, e.g. 1k (default: start of the sweep)")
    s.add_argument("--f2", help="upper band edge, e.g. 100M (default: end of the sweep)")
    s.add_argument("--spot", action="append", help="also print the density at this frequency (repeatable)")
    s.add_argument("--top", type=int, default=8, help="number of contributors to list (default 8)")
    s.add_argument("--metric", help="base name; rows <metric>_out and <metric>_in are written")
    s.add_argument("--unit", choices=["V", "mV", "uV", "nV"], default="uV", help="unit of the RMS values (default uV)")
    s.add_argument("--condition")
    s.add_argument("--out")
    s.add_argument("--append", action="store_true")

    s = sub.add_parser("pnoise")
    s.add_argument("raw_dir", help="the .raw folder of a run with a pss and a pnoise analysis")
    s.add_argument("--pss", required=True, help="name of the pss statement (file <name>.fd.pss)")
    s.add_argument("--pnoise", required=True, help="name of the pnoise statement (file <name>.pnoise, noiseout usb)")
    s.add_argument("--node", required=True, help="output node whose carrier is the reference (must be saved)")
    s.add_argument("--harmonic", type=int, default=1, help="carrier harmonic (default 1 = fundamental)")
    s.add_argument("--spot", action="append", help="offset frequency to report, e.g. 1M (repeatable; default 1M)")
    s.add_argument("--f1", help="jitter integration start (default: start of the sweep)")
    s.add_argument("--f2", help="jitter integration stop (default: end of the sweep)")
    s.add_argument("--top", type=int, default=3, help="contributors per spot (default 3)")
    s.add_argument("--csv-out", help="write freq,l_dbc")
    s.add_argument("--metric", help="base name; rows <metric>_f0, <metric>_pn, <metric>_jit_fs are written")
    s.add_argument("--condition")
    s.add_argument("--out")
    s.add_argument("--append", action="store_true")

    a = p.parse_args(argv)
    if a.cmd == "pnoise":
        rows, rc = pnoise_rows(a)
        if a.metric:
            if not (a.out and a.condition):
                sys.exit("--metric needs --condition and --out")
            write_results(Path(a.out), rows, a.append)
        return rc
    if a.cmd == "dcmatch":
        rows, rc = dcmatch_rows(a)
        write_results(Path(a.out), rows, a.append)
        return rc
    if a.cmd == "mc":
        rows, rc = mc_rows(a)
        write_results(Path(a.out), rows, a.append)
        return rc
    if a.cmd == "noise":
        rows, rc = noise_rows(a)
        if a.metric:
            if not (a.out and a.condition):
                sys.exit("--metric needs --condition and --out")
            write_results(Path(a.out), rows, a.append)
        return rc
    if a.cmd == "scalars":
        text = a.text if a.text is not None else Path(a.file).read_text(encoding="utf-8", errors="replace")
        rows = scalars_to_rows(text, a.condition, parse_rename(a.rename))
        if not rows:
            print("ERROR: no (name value) pairs found in the input", file=sys.stderr)
            return 1
        write_results(Path(a.out), rows, a.append)
    elif a.cmd == "detail":
        rows = detail_to_rows(a.csv, a)
        ren = parse_rename(a.rename)
        rows = [[ren.get(n, n), c, v] for n, c, v in rows]
        if not a.out:
            sys.exit("--out is required (or use --show-columns)")
        if not rows:
            print("ERROR: no rows extracted; run with --show-columns", file=sys.stderr)
            return 1
        write_results(Path(a.out), rows, a.append)
    else:
        rows = []
        for f in a.files:
            rows += [[n, c, v] for (n, c), v in read_results(Path(f)).items()]
        write_results(Path(a.out), rows, False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
