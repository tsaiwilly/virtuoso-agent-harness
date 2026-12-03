#!/usr/bin/env python3
"""Operating-point table and bench gate: compare simulated device currents and regions with the hand design.

Input 1 (--op): JSON with operating-point values. Any nesting is accepted, for example the output of
    python psf_inspect.py --raw-dir <raw> --file <dc operating point file> > op.json
  or a hand-made {"M1": {"id": 2.5e-05, "gm": 3.7e-04, "vds": 0.4, "vdsat": 0.12, "region": 2}, ...}.
  Flat keys such as "I0.M1:id" or "M1.gm" are understood too.
Input 2 (--expect, optional): CSV with columns device,id[,region]   (hand values from design_state.md)

Checks (the S4 gate of the design flow):
  * |ID| within --tol (default 30 %) of the hand value
  * |VDS| - |VDSAT| >= --headroom (default 50 mV) for every device that has both values
  * region, when the model reports it (BSIM convention: 0 off, 1 triode, 2 saturation, 3 subthreshold; confirm for your PDK).
    In --expect write the region as a code (exact match) or a word: sat, triode, sub, off. The word `sat` also accepts
    code 3 when |VDS| - |VDSAT| passes and |VDS| >= 100 mV: a high-gm/ID device is in weak inversion on purpose.

  python op_table.py --op op.json --expect expected_id.csv
  python op_table.py --scalars-file scalars.txt --expect expected_id.csv     # Maestro path: outputs named M1.id, M1.vds ...
  python op_table.py --op op.json --devices M1,M2,M5          # table only
Exit code 1 if any device is flagged.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PARAMS = {"id": "id", "ids": "id", "i": "id", "gm": "gm", "gds": "gds", "vds": "vds", "vgs": "vgs", "vth": "vth",
          "vdsat": "vdsat", "vdss": "vdsat", "region": "region", "cgg": "cgg", "cgs": "cgs", "cdd": "cdd", "gmbs": "gmbs",
          "gmoverid": "gmoverid", "vbs": "vbs", "pwr": "pwr"}
REGION = {0: "off", 1: "triode", 2: "saturation", 3: "subthreshold", 4: "breakdown"}
REGION_ALIAS = {"sat": "saturation", "saturated": "saturation", "lin": "triode", "linear": "triode",
                "sub": "subthreshold", "weak": "subthreshold", "cutoff": "off"}
_SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6}


def hand_value(text: str) -> float:
    """Hand current as written in a design table: 2.5e-05, 25u, 25uA, 0.1m."""
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]*)\s*$", text)
    if not m or (m.group(2) and m.group(2)[0] not in _SI and m.group(2) not in ("A",)):
        raise SystemExit(f"ERROR: cannot read the hand current {text!r} in the --expect file; write 2.5e-05 or 25u")
    suffix = m.group(2)
    return float(m.group(1)) * (_SI[suffix[0]] if suffix and suffix[0] in _SI else 1.0)


def as_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict) and "real" in v:
        return as_number(v["real"])
    if isinstance(v, list) and len(v) == 1:
        return as_number(v[0])
    if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return float(v[0])                                   # [real, imag]
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def walk(obj, path, out):
    num = as_number(obj)
    if num is not None and path:
        out.append((path, num))
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            walk(v, path + [str(k)], out)


def split_leaf(path: list[str]) -> tuple[str, str] | None:
    """Return (instance, parameter) for a leaf path, or None if the last element is not a known OP parameter."""
    last = path[-1]
    for sep in (":", "."):
        if sep in last:
            inst, par = last.rsplit(sep, 1)
            if par.lower() in PARAMS:
                return inst, PARAMS[par.lower()]
    if last.lower() in PARAMS and len(path) >= 2:
        return path[-2], PARAMS[last.lower()]
    return None


def collect(data) -> dict[str, dict[str, float]]:
    leaves: list[tuple[list[str], float]] = []
    walk(data, [], leaves)
    devices: dict[str, dict[str, float]] = {}
    for path, val in leaves:
        hit = split_leaf(path)
        if hit:
            inst, par = hit
            devices.setdefault(inst, {})[par] = val
    return devices


def norm(name: str) -> str:
    return re.sub(r"[/\\]", ".", name).strip(".").lower()


def match(expected: str, devices: dict[str, dict[str, float]]) -> str | None:
    e = norm(expected)
    exact = [d for d in devices if norm(d) == e]
    if exact:
        return exact[0]
    tail = [d for d in devices if norm(d).endswith("." + e) or norm(d).split(".")[-1] == e
            or e in norm(d).split(".")]
    return tail[0] if len(tail) == 1 else (min(tail, key=len) if tail else None)


def eng(x: float | None, unit: str = "") -> str:
    if x is None:
        return "-"
    if x == 0:
        return "0"
    for scale, pre in ((1e-15, "f"), (1e-12, "p"), (1e-9, "n"), (1e-6, "u"), (1e-3, "m"), (1.0, ""), (1e3, "k"), (1e6, "M")):
        if abs(x) < scale * 1000:
            return f"{x / scale:.4g}{pre}{unit}"
    return f"{x:.4g}{unit}"


def _read_text_any_bom(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="replace").lstrip("\ufeff")
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace").lstrip("\ufeff")
    return raw.decode("utf-8-sig", errors="replace").lstrip("\ufeff")


def _matching_paren(text: str, open_idx: int) -> int:
    depth, in_str, i, n = 0, False, open_idx, len(text)
    while i < n:
        ch = text[i]
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


def parse_psf_opinfo(text: str) -> dict[str, float]:
    """Pure-stdlib balanced-paren parser for Spectre PSF ASCII dcOpInfo.info (STRUCT + VALUE)."""
    text = text.replace("\r\n", "\n")
    pos_type = text.find("\nTYPE\n")
    pos_val = text.find("\nVALUE\n")
    if pos_type < 0 or pos_val < 0:
        return {}
    type_sec = text[pos_type + 6:pos_val]
    val_sec = text[pos_val + 7:]
    structs: dict[str, list[str]] = {}
    idx = 0
    while True:
        m = re.search(r'"([^"]+)"\s+STRUCT\s*\(', type_sec[idx:])
        if not m:
            break
        sname = m.group(1)
        p_open = idx + m.end() - 1
        p_close = _matching_paren(type_sec, p_open)
        if p_close < 0:
            break
        body = type_sec[p_open + 1:p_close]
        clean_chars, d, in_s = [], 0, False
        for k, ch in enumerate(body):
            if ch == '"' and (k == 0 or body[k - 1] != "\\"):
                in_s = not in_s
            if not in_s and ch == "(":
                d += 1
            elif not in_s and ch == ")":
                d -= 1
            elif d == 0:
                clean_chars.append(ch)
        clean_body = "".join(clean_chars)
        structs[sname] = re.findall(r'"([^"]+)"\s+(?:FLOAT|INT|BYTE|LONG|STRING|COMPLEX|ARRAY)', clean_body)
        idx = p_close + 1

    flat: dict[str, float] = {}
    idx = 0
    while True:
        m = re.search(r'"([^"]+)"\s+"([^"]+)"\s*\(', val_sec[idx:])
        if not m:
            break
        inst, sname = m.group(1), m.group(2)
        p_open = idx + m.end() - 1
        p_close = _matching_paren(val_sec, p_open)
        if p_close < 0:
            break
        fields = structs.get(sname)
        if fields:
            vbody = val_sec[p_open + 1:p_close]
            toks = re.findall(r'"(?:\\.|[^"])*"|[^\s()]+', vbody)
            for fname, tok in zip(fields, toks):
                if tok.startswith('"') or tok.lower() in ("nan", "inf", "-inf"):
                    continue
                try:
                    flat[f"{inst}:{fname}"] = float(tok)
                except ValueError:
                    pass
        idx = p_close + 1
        mp = re.match(r'\s*PROP\s*\(', val_sec[idx:])
        if mp:
            pc = _matching_paren(val_sec, idx + mp.end() - 1)
            if pc > 0:
                idx = pc + 1
    return flat


def load_op_data(op_arg: str):
    p = Path(op_arg)
    if p.is_dir():
        cand = p / "dcOpInfo.info"
        if not cand.is_file():
            matches = sorted(p.glob("*OpInfo*.info")) + sorted(p.glob("*.dc"))
            if not matches:
                raise SystemExit(f"ERROR: no dcOpInfo.info found inside directory {p}")
            cand = matches[0]
        p = cand
    text = _read_text_any_bom(p)
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return json.loads(stripped)
    if stripped.startswith("HEADER"):
        return parse_psf_opinfo(text)
    return json.loads(stripped)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--op", help="JSON file (UTF-8 or UTF-16 BOM), raw Spectre dcOpInfo.info, or .raw directory")
    p.add_argument("--scalars-file", help='file with the Maestro scalar readback, e.g. (("M1.id" 2.5e-05) ("M1.vds" 0.4) ...)')
    p.add_argument("--scalars-text", help="the same readback given directly as text")
    p.add_argument("--expect", help="CSV: device,id[,region]")
    p.add_argument("--devices", help="comma list of devices to print (default: expected ones, else all)")
    p.add_argument("--tol", type=float, default=0.30)
    p.add_argument("--headroom", type=float, default=0.05)
    a = p.parse_args(argv)

    if a.op:
        devices = collect(load_op_data(a.op))
    elif a.scalars_file or a.scalars_text:
        from results_to_csv import parse_skill_list

        text = a.scalars_text
        if text is None:
            with open(a.scalars_file, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        pairs = parse_skill_list(text) or []
        if pairs and not isinstance(pairs[0], list):
            pairs = [pairs]
        devices = collect({str(it[0]): it[1] for it in pairs
                           if isinstance(it, list) and len(it) > 1 and isinstance(it[1], float)})
    else:
        p.error("give --op, --scalars-file or --scalars-text")
    if not devices:
        print("ERROR: no operating-point values (id, gm, vds, vdsat, region ...) found in the JSON.\n"
              "Save the operating point (saveOppoint / `save M1:oppoint`) and export the file that lists them.", file=sys.stderr)
        return 2

    expect: dict[str, dict[str, str]] = {}
    if a.expect:
        with open(a.expect, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
                expect[r["device"]] = r
    wanted = [d.strip() for d in a.devices.split(",")] if a.devices else (list(expect) or sorted(devices))

    print("| device | ID sim | ID hand | ratio | gm | gm/ID | gds | VGS | VDS | VDSAT | VDS-VDSAT | region | flag |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    flagged = 0
    for name in wanted:
        key = match(name, devices)
        if key is None:
            print(f"| {name} | - | - | - | - | - | - | - | - | - | - | - | NOT FOUND in OP data |")
            flagged += 1
            continue
        d = devices[key]
        i_sim = abs(d["id"]) if "id" in d else None
        flags = []
        ratio = None
        hand = None
        if name in expect and expect[name].get("id"):
            hand = abs(hand_value(expect[name]["id"]))
            if i_sim is None:
                flags.append("no ID in OP data")
            elif hand > 0:
                ratio = i_sim / hand
                if abs(ratio - 1) > a.tol:
                    flags.append(f"ID off by {100 * (ratio - 1):+.0f}%")
        margin = None
        if "vds" in d and "vdsat" in d:
            margin = abs(d["vds"]) - abs(d["vdsat"])
            if margin < a.headroom:
                flags.append("LOW HEADROOM")
        region = "-"
        if "region" in d:
            code = int(round(d["region"]))
            region = f"{code} ({REGION.get(code, '?')})"
            want = expect.get(name, {}).get("region")
            want_word = REGION_ALIAS.get((want or "").lower(), (want or "").lower())
            # BSIM reports 3 (subthreshold) for VGS < VTH. A device sized at high gm/ID (input pair, cascode) is
            # there on purpose and is still saturated when VDS is large enough: accept it for the word "sat".
            weak_but_saturated = (want_word == "saturation" and code == 3 and margin is not None
                                  and margin >= a.headroom and abs(d["vds"]) >= 0.1)
            if weak_but_saturated:
                region += ", saturated by VDS"
            elif want and str(code) != want and REGION.get(code) != want_word:
                flags.append(f"region is not {want}")
        gm_id = d["gm"] / i_sim if "gm" in d and i_sim else d.get("gmoverid")
        if flags:
            flagged += 1
        print(f"| {name} | {eng(i_sim, 'A')} | {eng(hand, 'A')} | {f'{ratio:.2f}' if ratio else '-'} | {eng(d.get('gm'), 'S')} | "
              f"{f'{gm_id:.1f}' if gm_id else '-'} | {eng(d.get('gds'), 'S')} | {eng(d.get('vgs'), 'V')} | "
              f"{eng(d.get('vds'), 'V')} | {eng(d.get('vdsat'), 'V')} | {eng(margin, 'V')} | "
              f"{region} | {'; '.join(flags) or 'ok'} |")
    print()
    if flagged:
        print(f"GATE: {flagged} device(s) flagged -> the bench or the bias is not as designed. Fix this before measuring or tuning anything.")
        return 1
    print("GATE: operating point matches the hand design (currents, headroom, regions).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
