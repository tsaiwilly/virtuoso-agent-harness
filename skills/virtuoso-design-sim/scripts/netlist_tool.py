#!/usr/bin/env python3
"""Inspect and edit a Spectre netlist (input.scs) for standalone runs. Pure text processing, no bridge needed.

  info     list parameters, model includes/sections, options (temp), save statements, analyses
  edit     write a modified copy: model section (corner), temperature, parameters, saved signals, add/remove analyses
  corners  write one netlist per condition from a JSON matrix (section, temp, parameters)
  pvt17    generate the mandatory >=17-corner PVT matrix JSON across every named testbench voltage source
  snippet  print a ready-to-adapt analysis statement (tran, ac, dcsweep, stb, noise, sp, pss, pnoise, dcmatch,
           montecarlo, dcop, tempsweep)

The original file is never modified. Always run `info` on the result before simulating.

  python netlist_tool.py info netlist_out/input.scs
  python netlist_tool.py edit netlist_out/input.scs --out run/tb_ss125.scs --set-section ss --temp 125 --param vdd=0.9
  python netlist_tool.py edit input.scs --out run/tb_stb.scs --save "out inp M1:gm" --add-analysis "stb stb start=1 stop=10G dec=20 probe=IPRB0"
  python netlist_tool.py pvt17 --rail VDD=1.00,0.90,1.10 --rail VDDA=2.50,2.25,2.75 --out corners_17.json
  python netlist_tool.py corners input.scs --matrix corners_17.json --out-dir run
  python netlist_tool.py snippet stb
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ANALYSES = ("tran", "ac", "dc", "noise", "stb", "sp", "xf", "pss", "pnoise", "pac", "pxf", "pstb", "hb", "hbnoise",
            "dcmatch", "montecarlo", "sweep", "info", "pz", "acmatch")
SNIPPETS = {
    "dcop": 'dcOp dc\ndcOpInfo info what=oppoint where=rawfile\n'
            '// then: save M1:oppoint   (per device)  to get id, gm, gds, vdsat, region',
    "tempsweep": "dcTemp dc param=temp start=-40 stop=125 step=5",
    "stb": "stbLoop stb start=1 stop=10G dec=20 probe=IPRB0\n"
           "// IPRB0 = an iprobe (analogLib) inserted in the feedback wire; differential loops: diffstbprobe",
    "noise": "noiseOut (out 0) noise start=1 stop=10G dec=20 iprobe=V_IN\n"
             "// (out 0) = output nodes (differential: (outp outn)); iprobe = input source for input-referred noise",
    "sp": "spAna sp ports=[PORT0 PORT1] start=10M stop=40G dec=50\n"
          "// PORT0/PORT1 = analogLib `port` instances (set their resistance to the reference impedance)",
    "pss": "pssAna pss fund=1G harms=10 errpreset=conservative tstab=5n\n"
           "// fund = clock/LO frequency; raise tstab until the circuit has settled",
    "pnoise": "pnoiseAna (out 0) pnoise start=1k stop=500M dec=20 maxsideband=10\n"
              "// must follow a pss statement; for sampled (clocked) noise or jitter use the options shown by `spectre -h pnoise`",
    "dcmatch": "dcmm (out 0) dcmatch mth=0.9 method=statistics variations=mismatch where=logfile\n"
               "// lists each device's contribution to the output variation; classic spectre only (never Spectre X).\n"
               "// Needs the model section with mismatch statistics: a variation of exactly 0 means it is missing.\n"
               "// method=standard only for models that carry dcmatch parameters in the model cards.",
    "tran": "tran tran stop=3u errpreset=moderate\n"
            "// stop >= 10 x the expected settling time. Fast edges or sampled circuits: errpreset=conservative or maxstep=<edge/20>.\n"
            "// Long runs: save only the needed nets; strobeperiod=<T> strobeoutput=strobeonly for uniformly sampled output.",
    "ac": "ac ac start=10k stop=100G dec=20\n"
          "// needs one source with an AC magnitude; every other source must have none",
    "dcsweep": "dcSweep dc param=VDIFF start=-0.3 stop=0.3 step=5m\n"
               "// param = a name in the `parameters` line; temperature sweep: see `snippet tempsweep`",
    "montecarlo": "mc1 montecarlo numruns=200 seed=12345 variations=mismatch donominal=yes savefamilyplots=yes {\n"
                  "    dcOp dc\n"
                  "}\n"
                  "// variations=mismatch | process | all ; put the analyses to repeat inside the braces; classic spectre for DC mismatch\n"
                  "// With --add-analysis write it on one line, child analyses separated by `;`:\n"
                  "//   --add-analysis \"mc1 montecarlo numruns=200 seed=12345 variations=mismatch donominal=yes savefamilyplots=yes { dcOp dc }\"",
}


def logical_lines(text: str) -> list[tuple[int, int, str]]:
    """Join `\\` continuations. Returns (first physical line index, last index, joined text)."""
    phys = text.splitlines()
    out, i = [], 0
    while i < len(phys):
        start, buf = i, phys[i]
        while buf.rstrip().endswith("\\") and i + 1 < len(phys):
            i += 1
            buf = buf.rstrip()[:-1] + " " + phys[i].lstrip()
        out.append((start, i, buf))
        i += 1
    return out


def is_comment(s: str) -> bool:
    t = s.strip()
    return not t or t.startswith(("//", "*"))


def analysis_name(s: str) -> tuple[str, str] | None:
    """Return (statement name, analysis type) if the logical line is an analysis statement."""
    if is_comment(s):
        return None
    m = re.match(r"^\s*(\w+)\s*(\([^)]*\))?\s+(\w+)\b", s)
    if m and m.group(3) in ANALYSES:
        return m.group(1), m.group(3)
    return None


_ASSIGN = r"(\w+)\s*=\s*(\"[^\"]*\"|\S+)"


def unset_names(param_line: str) -> list[str]:
    """Design variables that a schematic export declares without a value: `parameters VDD CL W1`."""
    body = re.sub(_ASSIGN, " ", param_line.strip()[len("parameters"):])
    return re.findall(r"[A-Za-z_]\w*", body)


def describe(text: str) -> dict:
    info = {"parameters": {}, "unset": [], "includes": [], "options": [], "temp": None, "saves": [], "analyses": []}
    depth = 0
    for _, _, s in logical_lines(text):
        if is_comment(s):
            continue
        t = s.strip()
        if re.match(r"(inline\s+)?subckt\b", t):
            depth += 1
        elif t.startswith("ends"):
            depth = max(0, depth - 1)
        if t.startswith("parameters") and depth == 0:
            for name, val in re.findall(_ASSIGN, t[len("parameters"):]):
                info["parameters"][name] = val
            info["unset"] += unset_names(t)
        elif t.startswith("include"):
            m = re.match(r'include\s+"([^"]+)"(?:\s+section\s*=\s*(\S+))?', t)
            if m:
                info["includes"].append({"file": m.group(1), "section": m.group(2)})
        elif re.match(r"^\w+\s+options\b", t):
            info["options"].append(t.split()[0])
            m = re.search(r"\btemp\s*=\s*(\S+)", t)
            if m:
                info["temp"] = m.group(1)
        elif t.startswith("save "):
            info["saves"].append(t[5:].strip())
        else:
            a = analysis_name(s)
            if a:
                info["analyses"].append({"name": a[0], "type": a[1], "text": t})
    return info


def expand_block(stmt: str) -> str:
    """`name montecarlo ... { a1 dc ; a2 ac ... }` typed on one line -> the multi-line block Spectre needs
    (the child analyses must start on their own lines). Other statements are returned unchanged."""
    m = re.match(r"^(?P<head>[^{}]*)\{(?P<body>[^{}]*)\}\s*$", stmt.strip(), re.DOTALL)
    if not m:
        return stmt
    children = [c.strip() for c in re.split(r"[;\n]", m.group("body")) if c.strip()]
    return "\n".join([m.group("head").rstrip() + " {"] + ["    " + c for c in children] + ["}"])


def normalize_include(text: str) -> str:
    """'include "f.scs" section=tt', 'f.scs section=tt' or a statement whose quotes the shell removed
    (PowerShell does that) -> a valid `include "f.scs" section=tt`."""
    m = re.match(r'^\s*(?:include\s+)?"?([^"\s]+)"?(?:\s+section\s*=\s*(\S+))?\s*$', text)
    if not m:
        sys.exit(f'ERROR: cannot read the include {text!r}; write: <model file> section=<name>')
    return f'include "{m.group(1)}"' + (f" section={m.group(2)}" if m.group(2) else "")


def apply_edits(text: str, *, section=None, only_file=None, temp=None, params=None, save=None,
                add=None, remove=None, drop_include=None, add_include=None) -> tuple[str, list[str]]:
    notes: list[str] = []
    phys = text.splitlines()
    params = dict(params or {})
    remove = set(remove or [])
    drop_include = list(drop_include or [])
    add_include = [normalize_include(ln) for ln in (add_include or [])]
    out: list[str] = []
    temp_done = False
    last_param_idx = None
    sections_changed = 0
    dropped = 0
    for start, end, s in logical_lines(text):
        t = s.strip()
        chunk = phys[start:end + 1]
        if is_comment(s):
            out.extend(chunk)
            continue
        if t.startswith("include") and any(key in t for key in drop_include):
            notes.append(f"removed include: {t}")
            dropped += 1
            if add_include:                                  # the new model includes take the place of the first one
                out.extend(add_include)
                notes.extend(f"added include: {ln}" for ln in add_include)
                add_include = []
            continue
        if t.startswith("include") and section:
            m = re.match(r'(\s*include\s+"([^"]+)"\s+section\s*=\s*)(\S+)(.*)', s)
            if m and (only_file is None or only_file in m.group(2)):
                out.append(f"{m.group(1)}{section}{m.group(4)}")
                notes.append(f"section {m.group(3)} -> {section} in {m.group(2)}")
                sections_changed += 1
                continue
        if t.startswith("parameters"):
            new = s
            for name in list(params):
                pat = re.compile(rf"(\b{re.escape(name)}\s*=\s*)(\"[^\"]*\"|\S+)")
                if pat.search(new):
                    old = pat.search(new).group(2)
                    new = pat.sub(lambda mm, v=params[name]: mm.group(1) + v, new, count=1)
                    notes.append(f"parameter {name}: {old} -> {params.pop(name)}")
                elif name in unset_names(new):
                    # exported design variable without a value: `parameters VDD CL` -> `parameters VDD=1.0 CL`
                    new = re.sub(rf"(?<![\w=.])\b{re.escape(name)}\b(?!\s*=)", f"{name}={params[name]}", new, count=1)
                    notes.append(f"parameter {name}: (no value) -> {params.pop(name)}")
            out.append(new)
            last_param_idx = len(out) - 1
            continue
        if temp is not None and re.match(r"^\s*\w+\s+options\b", s) and re.search(r"\btemp\s*=", s):
            old = re.search(r"\btemp\s*=\s*(\S+)", s).group(1)
            out.append(re.sub(r"(\btemp\s*=\s*)\S+", lambda mm: mm.group(1) + str(temp), s, count=1))
            notes.append(f"temp {old} -> {temp}")
            temp_done = True
            continue
        if save is not None and re.match(r"^\s*\w+\s+options\b", s) and re.search(r"\bsave\s*=", s):
            out.append(re.sub(r"(\bsave\s*=\s*)\S+", r"\1selected", s, count=1))
            notes.append("save option -> selected")
            continue
        if save is not None and t.startswith("save "):
            notes.append(f"removed old save statement: {t}")
            continue
        a = analysis_name(s)
        if a and (a[0] in remove or a[1] in remove):
            notes.append(f"removed analysis {a[0]} ({a[1]})")
            continue
        out.extend(chunk)                                   # untouched: keep the original physical lines
    if section and not sections_changed:
        notes.append("WARNING: no `include ... section=` line matched; the corner was NOT changed")
    if drop_include and not dropped:
        notes.append(f"WARNING: no include line contains {drop_include}; the model includes were NOT changed")
    if add_include:                                          # nothing was dropped: put them before the first include
        first = next((k for k, ln in enumerate(out) if ln.strip().startswith("include")), 0)
        out[first:first] = add_include
        notes.extend(f"added include: {ln}" for ln in add_include)
    if params:
        line = "parameters " + " ".join(f"{k}={v}" for k, v in params.items())
        if last_param_idx is None:
            out.insert(0, line)
        else:
            out.insert(last_param_idx + 1, line)
        notes.append("added new " + line + "  (check that the netlist uses these names)")
    if temp is not None and not temp_done:
        out.append(f"cornerTemp options temp={temp}")
        notes.append(f"added options temp={temp}")
    if save is not None:
        out.append("save " + save)
        if not any("save option" in n for n in notes):
            out.append("saveSel options save=selected")
        notes.append(f"save {save}")
    for stmt in add or []:
        stmt = expand_block(stmt)
        out.append(stmt)
        notes.append("added: " + stmt.splitlines()[0])
    return "\n".join(out) + "\n", notes


def print_info(path: str) -> None:
    d = describe(Path(path).read_text(encoding="utf-8", errors="replace"))
    print(f"NETLIST {path}")
    print("parameters:", ", ".join(f"{k}={v}" for k, v in d["parameters"].items()) or "(none)")
    if d["unset"]:
        print("parameters WITHOUT a value:", ", ".join(d["unset"]),
              " -> Spectre cannot run this file: give every one with --param NAME=VALUE or --params-file base_vars.json")
    for inc in d["includes"]:
        print(f"include: {inc['file']}  section={inc['section']}")
    print("temp:", d["temp"] or "(not set in options)")
    print("save:", "; ".join(d["saves"]) or "(no save statement)")
    for an in d["analyses"]:
        print(f"analysis: {an['text']}")
    if not d["analyses"]:
        print("analysis: (none) -> add at least one before running")


def parse_params(items, params_file=None) -> dict[str, str]:
    out = {}
    if params_file:
        with open(params_file, encoding="utf-8-sig") as fh:
            out.update({str(k): str(v) for k, v in json.load(fh).items()})
    for it in items or []:
        if "=" not in it:
            sys.exit(f"--param needs NAME=VALUE, got {it!r}")
        k, v = it.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def build_pvt17_matrix(
    rails: list[str],
    *,
    fixed: list[str] | None = None,
    sections: str = "tt=tt,ss=ss,ff=ff,sf=sf,fs=fs",
    drop_include: list[str] | None = None,
    include_tpl: list[str] | None = None,
    include_tt27: bool = False,
) -> dict[str, dict]:
    """Build the standard >=17-corner PVT matrix across all named testbench voltage sources.

    Minimum 17 corners:
      - TT at normal_V, 85 C  (plus optional tt_vnom_27 when include_tt27=True -> 18 corners)
      - {SS, FF, SF, FS} x {low_V, high_V} x {-40 C, 125 C}  (4 x 2 x 2 = 16 corners)
    Each --rail item has the form 'VAR=NOM,LOW,HIGH' (e.g. 'VDD=1.00,0.90,1.10').
    """
    if not rails:
        sys.exit("ERROR: pvt17 requires at least one --rail VAR=NOM,LOW,HIGH (ask user or read Maestro for every voltage source)")
    rail_map: dict[str, tuple[str, str, str]] = {}
    for item in rails:
        if "=" not in item:
            sys.exit(f"ERROR: --rail needs VAR=NOM,LOW,HIGH, got {item!r}")
        var, rhs = item.split("=", 1)
        parts = [x.strip() for x in rhs.split(",") if x.strip()]
        if len(parts) != 3:
            sys.exit(f"ERROR: --rail {var.strip()} needs exactly 3 comma-separated values NOM,LOW,HIGH, got {rhs!r}")
        rail_map[var.strip()] = (parts[0], parts[1], parts[2])

    fixed_params = parse_params(fixed)
    sec_map = {"tt": "tt", "ss": "ss", "ff": "ff", "sf": "sf", "fs": "fs"}
    for kv in (sections or "").split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            sec_map[k.strip().lower()] = v.strip()

    def make_entry(proc: str, v_idx: int, temp_c: int) -> dict:
        p = dict(fixed_params)
        for var, vals in rail_map.items():
            p[var] = vals[v_idx]
        entry: dict = {"temp": temp_c, "params": p}
        sec_val = sec_map.get(proc, proc)
        proc_pas = {"tt": "tt", "ss": "ss", "ff": "ff", "sf": "tt", "fs": "tt"}.get(proc, proc)
        if include_tpl:
            if drop_include:
                entry["drop_include"] = list(drop_include)
            entry["add_include"] = [
                tpl.format(proc=proc, proc_mos=proc, proc_pas=proc_pas, section=sec_val)
                for tpl in include_tpl
            ]
        else:
            entry["section"] = sec_val
        return entry

    matrix: dict[str, dict] = {}
    if include_tt27:
        matrix["tt_vnom_27"] = make_entry("tt", 0, 27)
    matrix["tt_vnom_85"] = make_entry("tt", 0, 85)
    for proc in ("ss", "ff", "sf", "fs"):
        for v_tag, v_idx in (("vlow", 1), ("vhigh", 2)):
            for t_tag, t_val in (("m40", -40), ("125", 125)):
                matrix[f"{proc}_{v_tag}_{t_tag}"] = make_entry(proc, v_idx, t_val)
    return matrix


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("info")
    s.add_argument("file")

    s = sub.add_parser("edit")
    s.add_argument("file")
    s.add_argument("--out", required=True)
    s.add_argument("--set-section", help="model corner section, e.g. tt / ss / ff")
    s.add_argument("--only-file", help="change the section only in include lines whose path contains this text")
    s.add_argument("--drop-include", action="append",
                   help="remove include lines that contain this text (repeatable), e.g. the wrapper file that has "
                        "only the typical section")
    s.add_argument("--add-include", action="append",
                   help='full include statement to put in their place (repeatable), e.g. '
                        '\'include "<model file>" section=<mismatch section>\'')
    s.add_argument("--temp")
    s.add_argument("--param", action="append", help="NAME=VALUE (repeatable); wins over --params-file")
    s.add_argument("--params-file", help='JSON {"NAME": "VALUE", ...}, e.g. the base_vars.json of the design')
    s.add_argument("--save", help='signals to save, e.g. "out inp M1:gm"; switches saving to selected')
    s.add_argument("--add-analysis", action="append", help="full analysis statement (repeatable)")
    s.add_argument("--remove-analysis", action="append", help="statement name or analysis type to remove (repeatable)")

    s = sub.add_parser("corners")
    s.add_argument("file")
    s.add_argument("--matrix", required=True, help='JSON: {"tt_vnom_85": {"section": "tt", "temp": 85, "params": {"vdd": "1.0"}}, ...}')
    s.add_argument("--out-dir", required=True)
    s.add_argument("--only-file")

    s = sub.add_parser("pvt17")
    s.add_argument("--rail", action="append", required=True,
                   help="Supply variable + 3 user/Maestro-confirmed voltages: VAR=NOM,LOW,HIGH (repeatable for every distinct voltage source)")
    s.add_argument("--fixed", action="append", help="Fixed non-swept parameter NAME=VALUE (repeatable)")
    s.add_argument("--sections", default="tt=tt,ss=ss,ff=ff,sf=sf,fs=fs",
                   help="PDK section map: tt=...,ss=...,ff=...,sf=...,fs=...")
    s.add_argument("--drop-include", action="append", help="Wrapper include substring to drop when using --include-tpl")
    s.add_argument("--include-tpl", action="append",
                   help='Replacement include template using {proc}/{proc_mos}, {proc_pas} (tt for sf/fs passives) or {section}')
    s.add_argument("--include-tt27", action="store_true", help="Also include tt_vnom_27 (18 corners total)")
    s.add_argument("--out", required=True, help="Output JSON matrix path for `netlist_tool.py corners`")

    s = sub.add_parser("snippet")
    s.add_argument("analysis", choices=sorted(SNIPPETS))

    a = p.parse_args(argv)
    if a.cmd == "info":
        print_info(a.file)
        return 0
    if a.cmd == "snippet":
        print(SNIPPETS[a.analysis])
        print(f"// Confirm option names on the installed version:  spectre -h {a.analysis if a.analysis in ANALYSES else 'dc'}")
        return 0
    if a.cmd == "pvt17":
        mat = build_pvt17_matrix(
            a.rail, fixed=a.fixed, sections=a.sections,
            drop_include=a.drop_include, include_tpl=a.include_tpl, include_tt27=a.include_tt27,
        )
        out_p = Path(a.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(mat, indent=2), encoding="utf-8")
        print(f"WROTE {out_p} ({len(mat)} corners)")
        print("conditions for spec.json:", json.dumps(list(mat.keys())))
        return 0
    text = Path(a.file).read_text(encoding="utf-8", errors="replace")
    if Path(a.file).resolve() == Path(getattr(a, "out", "") or "x").resolve():
        sys.exit("ERROR: --out must differ from the input file (the original netlist is kept untouched)")
    if a.cmd == "edit":
        new, notes = apply_edits(text, section=a.set_section, only_file=a.only_file, temp=a.temp,
                                 params=parse_params(a.param, a.params_file), save=a.save, add=a.add_analysis,
                                 remove=a.remove_analysis, drop_include=a.drop_include, add_include=a.add_include)
        left = describe(new)["unset"]
        if left:
            notes.append(f"WARNING: still without a value: {', '.join(left)}; the file will not run")
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(new, encoding="utf-8")
        print(f"WROTE {out}")
        for n in notes:
            print("  " + n)
        print_info(str(out))
        return 1 if any(n.startswith("WARNING") for n in notes) else 0
    with open(a.matrix, encoding="utf-8-sig") as fh:
        matrix = json.load(fh)
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rc = 0
    for cond, cfg in matrix.items():
        as_list = lambda v: [v] if isinstance(v, str) else list(v or [])  # noqa: E731
        new, notes = apply_edits(text, section=cfg.get("section"), only_file=a.only_file, temp=cfg.get("temp"),
                                 params={k: str(v) for k, v in (cfg.get("params") or {}).items()},
                                 drop_include=as_list(cfg.get("drop_include")), add_include=as_list(cfg.get("add_include")))
        path = out_dir / f"{Path(a.file).stem}_{re.sub(r'[^A-Za-z0-9_.-]', '_', cond)}.scs"
        path.write_text(new, encoding="utf-8")
        print(f"{cond}: {path}  [" + "; ".join(notes) + "]")
        if any(n.startswith("WARNING") for n in notes):
            rc = 1
    print("Run each file with classic spectre, then record results with the condition name shown on the left.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
