#!/usr/bin/env python3
"""Audit a JSON schematic export (a top-level `documents` list, or a wrapper that holds the project as a JSON
string) before importing it for electrical bugs, unsized defaults, ideal-element contamination, bulk traps and
drafting geometry, and convert clean schematics into Virtuoso-Bridge exact manifest skeletons.

Standard library only (offline, deterministic).

Subcommands:
  critique  run the 8-point electrical & physical-DUT audit on a JSON schematic export
  manifest  convert a JSON schematic export into a virtuoso-bridge-exact-schematic-v1 manifest skeleton
            (converting internal ground/vdd markers to explicit VSS/VDD ports if --promote-rails is set)

Usage:
  python canvas_import_audit.py critique circuit.json
  python canvas_import_audit.py manifest circuit.json --out source_manifest.json --promote-rails
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

IDEAL_TYPES = {
    "current-source", "voltage-source", "ideal-switch", "closed-switch", "open-switch",
    "externally-controlled-switch", "voltage-controlled-switch", "vcvs", "vccs", "cccs", "ccvs",
    "comparator", "opamp-ideal", "variable-capacitor", "variable-resistor",
}
DIGITAL_BEHAVIORAL = {"inverter", "nand-gate", "nor-gate", "and-gate", "or-gate", "xor-gate", "buffer"}
MOS_TYPES = {"nmos", "pmos", "ndmos", "pdmos", "depletion-nmos", "depletion-pmos"}
# Size the importer assumes for a MOS drawn without W/L/nf/m: a placeholder, never a design value.
ASSUMED_DEFAULT_SIZE = "W=1u, L=Lmin, m=1"


def _find_project(raw: dict) -> dict:
    """The object that holds `documents`: the file itself, or one top-level value (an object, or a JSON string)."""
    if raw.get("documents"):
        return raw
    for val in raw.values():
        if isinstance(val, str) and val.lstrip().startswith("{"):
            try:
                val = json.loads(val)
            except ValueError:
                continue
        if isinstance(val, dict) and val.get("documents"):
            return val
    return raw


def load_canvas_doc(path: str | Path) -> tuple[dict, dict, dict]:
    """(metadata, project, top document). Metadata: a top-level object with a name or a description, if any."""
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    proj = _find_project(raw)
    meta = next((v for v in raw.values() if isinstance(v, dict) and v is not proj and not v.get("documents")
                 and ("name" in v or "description" in v)), {}) if proj is not raw else {}
    docs = proj.get("documents") or []
    if not docs:
        raise ValueError("No documents found in the JSON schematic export")
    top_id = proj.get("topDocumentId")
    doc = next((d for d in docs if d.get("id") == top_id), docs[0])
    return meta, proj, doc


class _UnionFind:
    def __init__(self):
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Prefer human-named or rail net keys as canonical root
            if rb.startswith(("RAIL:", "NAME:")) and not ra.startswith(("RAIL:", "NAME:")):
                ra, rb = rb, ra
            self.parent[rb] = ra


def _ep_key(ep: dict | None) -> str | None:
    if not isinstance(ep, dict):
        return None
    if "terminal" in ep and isinstance(ep["terminal"], list) and len(ep["terminal"]) == 2:
        return f"T:{ep['terminal'][0]}.{ep['terminal'][1]}"
    if "junction" in ep:
        return f"J:{ep['junction']}"
    return None


def extract_connectivity(doc: dict):
    uf = _UnionFind()
    insts = {i["id"]: i for i in (doc.get("instances") or [])}

    # Routes connect start -> legs -> end
    for r in doc.get("routes") or []:
        keys = []
        sk = _ep_key(r.get("start"))
        if sk:
            keys.append(sk)
        for leg in r.get("legs") or []:
            lk = _ep_key(leg)
            if lk:
                keys.append(lk)
        ek = _ep_key(r.get("end"))
        if ek:
            keys.append(ek)
        if r.get("presentation") == "power-rail" and "vdd" in str(r.get("id", "")).lower():
            keys.append("RAIL:VDD")
        for a, b in zip(keys, keys[1:]):
            uf.union(a, b)

    # Explicit contacts & unrouted electrical bindings (e.g. hidden 3-terminal bulk nets)
    conns = doc.get("connections") or {}
    for group in (conns.get("contacts") or []) + (conns.get("unrouted") or []):
        keys = [k for item in group for k in [_ep_key(item)] if k]
        for a, b in zip(keys, keys[1:]):
            uf.union(a, b)

    # Power/ground markers and cell terminals
    for iid, ins in insts.items():
        tp = ins.get("type", "")
        if tp == "ground":
            uf.union(f"T:{iid}.0", "RAIL:GND")
        elif tp == "vdd-port":
            uf.union(f"T:{iid}.P", "RAIL:VDD")
        mb = ins.get("mosBulkBinding")
        if isinstance(mb, dict) and mb.get("netId"):
            uf.union(f"T:{iid}.B", f"NETID:{mb['netId']}")

    for n in doc.get("nets") or []:
        if isinstance(n, dict) and n.get("id") and n.get("at"):
            ak = _ep_key(n["at"])
            if ak:
                uf.union(f"NETID:{n['id']}", ak)

    for ev in doc.get("connectivityEvidence") or []:
        if isinstance(ev, dict) and ev.get("netId") and ev.get("name"):
            nm = str(ev["name"])
            tag = "RAIL:GND" if nm == "0" or ev.get("powerDomain") == "ground" else (
                "RAIL:VDD" if ev.get("powerDomain") == "vdd" else f"NAME:{nm}"
            )
            uf.union(f"NETID:{ev['netId']}", tag)

    for term in (doc.get("netlist") or {}).get("terminals") or []:
        nm = term.get("name")
        for pid in term.get("interfaceInstanceIds") or []:
            if nm:
                uf.union(f"T:{pid}.P", f"NAME:{nm}")

    # Collect per-instance terminal nets
    term_nets: dict[str, dict[str, str]] = collections.defaultdict(dict)
    net_members: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for k in list(uf.parent):
        if k.startswith("T:"):
            _, rest = k.split(":", 1)
            iid, pin = rest.rsplit(".", 1)
            root = uf.find(k)
            term_nets[iid][pin] = root
            net_members[root].append((iid, pin))
    return insts, term_nets, net_members


def critique_canvas(entry: dict, proj: dict, doc: dict) -> dict:
    insts, term_nets, net_members = extract_connectivity(doc)
    findings: list[tuple[str, str, str]] = []  # (severity, category, message)

    mos_list = [i for i in insts.values() if i.get("type") in MOS_TYPES]
    explicit_sized = [
        i for i in mos_list
        if i.get("parameters") and any(k in i["parameters"] for k in ("w", "l", "nf", "m", "W", "L"))
    ]
    # Check 1: Unsized drawing
    if mos_list and len(explicit_sized) < len(mos_list):
        findings.append((
            "WARN",
            "UNSIZED_BLUEPRINT",
            f"{len(mos_list) - len(explicit_sized)}/{len(mos_list)} MOSFETs have NO explicit W/L/nf/m sizes "
            f"(the importer's assumed default {ASSUMED_DEFAULT_SIZE} is a placeholder). Ratio-critical topologies (RFC K:1, PTAT dVGS, Monticelli Class-AB, "
            "subthreshold reference) WILL NOT WORK without gm/ID sizing!"
        ))

    # Check 2: Ideal / behavioral / internal-ground contamination inside DUT
    gnds = [i["id"] for i in insts.values() if i.get("type") == "ground"]
    if gnds:
        findings.append((
            "WARN",
            "INTERNAL_GND_SYMBOL",
            f"{len(gnds)} global ground symbol(s) ({', '.join(gnds[:5])}) inside cell -> convert to explicit VSS pin for a physical Virtuoso DUT."
        ))
    ideals = [f"{i.get('name') or i['id']}({i.get('type')})" for i in insts.values() if i.get("type") in IDEAL_TYPES]
    if ideals:
        findings.append((
            "ERROR",
            "IDEAL_ELEMENT_IN_DUT",
            f"{len(ideals)} ideal/behavioral element(s) inside schematic ({', '.join(ideals[:6])}) -> move sources/switches to tb_<dut> or replace with real PDK MOS/mirrors!"
        ))
    beh_dig = [f"{i.get('name') or i['id']}({i.get('type')})" for i in insts.values() if i.get("type") in DIGITAL_BEHAVIORAL]
    if beh_dig:
        findings.append((
            "WARN",
            "BEHAVIORAL_GATE",
            f"{len(beh_dig)} behavioral logic symbol(s) ({', '.join(beh_dig[:5])}) -> replace with transistor-level CMOS or approved stdcells in physical DUT."
        ))
    for i in insts.values():
        if i.get("type") == "xfmr":
            kval = float((i.get("parameters") or {}).get("k", 0) or 0)
            if kval >= 0.98:
                findings.append((
                    "WARN",
                    "IDEAL_TRANSFORMER_K1",
                    f"Transformer {i.get('name') or i['id']} uses k={kval:g} (lossless ideal coupling); real planar CMOS transformers have k=0.55..0.82 and finite Q!"
                ))

    # Check 3: Digitization MOS polarity / tail-to-drain bug detector!
    # Example: PMOS tail current source (S on VDD, G on bias) pushing current into DRAINS of NMOS input pair!
    for iid, ins in insts.items():
        tp = ins.get("type")
        tn = term_nets.get(iid, {})
        if tp == "pmos" and "VDD" in tn.get("S", "") and tn.get("D") and tn.get("D") != tn.get("G"):
            dnet = tn["D"]
            peers = [(pid, pin) for pid, pin in net_members.get(dnet, []) if pid != iid and pid in insts]
            nmos_drains = [insts[pid].get("name") or pid for pid, pin in peers if insts[pid].get("type") == "nmos" and pin == "D"]
            pmos_sources = [pid for pid, pin in peers if insts[pid].get("type") == "pmos" and pin == "S"]
            nmos_gates = [pid for pid, pin in peers if pin == "G"]
            # If a PMOS from VDD drives >=2 NMOS drains whose gates are separate inputs (and zero PMOS sources/output pins),
            # those NMOS devices were almost certainly meant to be a PMOS differential/recycling input pair!
            if len(nmos_drains) >= 2 and not pmos_sources and not nmos_gates and not dnet.startswith("NAME:"):
                findings.append((
                    "ERROR",
                    "DIGITIZATION_POLARITY_BUG",
                    f"PMOS tail/source {ins.get('name') or iid} (S on VDD) feeds DRAINS of >=2 NMOS devices ({', '.join(nmos_drains[:4])}) "
                    "with no PMOS sources or output port on that node -> likely a digitization typo (NMOS symbols placed where PMOS input pair belongs)!"
                ))
        if tp == "nmos" and "GND" in tn.get("S", "") and tn.get("D") and tn.get("D") != tn.get("G"):
            dnet = tn["D"]
            peers = [(pid, pin) for pid, pin in net_members.get(dnet, []) if pid != iid and pid in insts]
            pmos_drains = [insts[pid].get("name") or pid for pid, pin in peers if insts[pid].get("type") == "pmos" and pin == "D"]
            nmos_sources = [pid for pid, pin in peers if insts[pid].get("type") == "nmos" and pin == "S"]
            any_gates = [pid for pid, pin in peers if pin == "G"]
            if len(pmos_drains) >= 2 and not nmos_sources and not any_gates and not dnet.startswith("NAME:"):
                findings.append((
                    "ERROR",
                    "DIGITIZATION_POLARITY_BUG",
                    f"NMOS tail {ins.get('name') or iid} (S on GND) feeds DRAINS of >=2 PMOS devices ({', '.join(pmos_drains[:4])}) "
                    "with no NMOS sources or output port -> likely PMOS symbols placed where NMOS input pair belongs!"
                ))

    # Check 4: Unconnected / dangling terminals on MOS and passives
    for iid, ins in insts.items():
        tp = ins.get("type", "")
        tn = term_nets.get(iid, {})
        req_pins = ("D", "G", "S") if tp in MOS_TYPES else (("1", "2") if tp in {"resistor", "capacitor", "inductor"} else ())
        missing = [p for p in req_pins if p not in tn or len(net_members.get(tn[p], [])) < 2]
        if missing:
            findings.append((
                "ERROR",
                "FLOATING_TERMINAL",
                f"{ins.get('name') or iid} ({tp}) has unconnected/single-pin terminal(s): {', '.join(missing)}"
            ))

    # Check 5: Hidden 3-terminal cell-default bulk check
    cell_def_bulks = [
        ins.get("name") or ins["id"]
        for ins in mos_list
        if (ins.get("mosBulkBinding") or {}).get("origin") == "cell-default"
    ]
    if cell_def_bulks:
        findings.append((
            "INFO",
            "HIDDEN_3TERM_BULK",
            f"{len(cell_def_bulks)} MOSFETs use hidden 3-terminal cell-default bulk binding -> verify isolated well vs substrate rail (especially for followers, bootstrap switches and stacked references)."
        ))

    # Check 6: Drafting geometry extraction
    xs = [i["coordinate"][0] for i in insts.values() if isinstance(i.get("coordinate"), list)]
    ys = [i["coordinate"][1] for i in insts.values() if isinstance(i.get("coordinate"), list)]
    grid10 = all(v % 10 == 0 for v in xs + ys) if xs else True
    cols = sorted(set(xs))
    col_pitches = [b - a for a, b in zip(cols, cols[1:]) if b - a >= 40]
    med_pitch = col_pitches[len(col_pitches) // 2] if col_pitches else 0

    return {
        "name": entry.get("name") or proj.get("name") or doc.get("name", "unnamed"),
        "author": str(entry.get("author") or "").strip(),
        "description": str(entry.get("description") or "").strip(),
        "instance_count": len(insts),
        "mos_count": len(mos_list),
        "explicit_sized_mos": len(explicit_sized),
        "grid_10px_clean": grid10,
        "column_count": len(cols),
        "median_col_pitch_px": med_pitch,
        "findings": findings,
    }


def convert_to_manifest(entry: dict, proj: dict, doc: dict, *, promote_rails: bool = True) -> dict:
    """Build a virtuoso-bridge-exact-schematic-v1 skeleton from a schematic export document."""
    insts, term_nets, _ = extract_connectivity(doc)

    def clean_net(raw_net: str) -> str:
        if raw_net == "RAIL:GND":
            return "VSS" if promote_rails else "0"
        if raw_net == "RAIL:VDD":
            return "VDD"
        if raw_net.startswith("NAME:"):
            return raw_net.split(":", 1)[1]
        return "net_" + raw_net.replace(":", "_").replace("-", "_")[-10:]

    out_insts = []
    ports_seen: dict[str, str] = {}
    nets_set: set[str] = set()
    xs = [float(i["coordinate"][0]) for i in insts.values() if i.get("coordinate")] or [0.0]
    ys = [float(i["coordinate"][1]) for i in insts.values() if i.get("coordinate")] or [0.0]

    for iid, ins in insts.items():
        tp = ins.get("type", "")
        if tp in ("ground", "vdd-port", "port", "port-filled"):
            tmap = term_nets.get(iid, {})
            if tmap:
                nname = clean_net(next(iter(tmap.values())))
                ports_seen[nname] = "inout"
                nets_set.add(nname)
            continue
        if tp in MOS_TYPES:
            dclass = "mos"
            kind = "pmos" if "p" in tp else "nmos"
            pins = ("D", "G", "S", "B")
        elif tp in ("resistor", "capacitor", "inductor"):
            dclass, kind, pins = tp, tp, ("1", "2")
        else:
            continue
        tmap = term_nets.get(iid, {})
        nodes = []
        for p in pins:
            nname = clean_net(tmap.get(p, f"UNCONN_{iid}_{p}"))
            nets_set.add(nname)
            nodes.append({"sourcePinName": p, "pinName": p, "netName": nname})
        coord = ins.get("coordinate") or [0, 0]
        out_insts.append({
            "id": f"source-{iid}",
            "reference": ins.get("name") or iid,
            "deviceClass": dclass,
            "kind": kind,
            "sourceTarget": f"generic_{kind}",
            "sourcePosition": {"x": round(coord[0] / 10.0, 4), "y": round(coord[1] / 10.0, 4)},
            "sourceTransform": {
                "rotation": int(ins.get("rotation") or 0),
                "mirror": ins.get("mirror") or "none",
            },
            "nodes": nodes,
            "sourceParameters": dict(ins.get("parameters") or {}),
        })

    cell_raw = entry.get("name") or proj.get("name") or doc.get("name") or "imported_cell"
    cell_slug = "".join(ch if ch.isalnum() else "_" for ch in cell_raw).strip("_").lower()[:40] or "imported_cell"
    return {
        "schema": "virtuoso-bridge-exact-schematic-v1",
        "circuits": [{
            "cellName": cell_slug,
            "instances": out_insts,
            "ports": [{"name": k, "netName": k, "direction": v} for k, v in sorted(ports_seen.items())],
            "nets": sorted(nets_set),
            "sourceGeometry": {
                "coordinateSystem": "source coordinates: x right, y down (scaled by 1/10 from the 10px source grid)",
                "bounds": {
                    "minX": round(min(xs) / 10.0, 4),
                    "minY": round(min(ys) / 10.0, 4),
                    "maxX": round(max(xs) / 10.0, 4),
                    "maxY": round(max(ys) / 10.0, 4),
                },
                "portOccurrences": [],
                "junctions": [],
                "contacts": [],
                "routes": [],
                "localBulkLabels": [],
                "localBulkShorts": [],
                "annotationStubs": [],
            },
        }],
    }


def cmd_critique(a) -> int:
    entry, proj, doc = load_canvas_doc(a.file)
    rep = critique_canvas(entry, proj, doc)
    print(f"=== Schematic export critique: {rep['name']}" + (f" (author: {rep['author']})" if rep["author"] else ""))
    if rep["description"]:
        print(f"  description: {rep['description'][:160]}")
    print(f"  inventory: {rep['instance_count']} instances ({rep['mos_count']} MOS, {rep['explicit_sized_mos']} explicitly sized)")
    print(f"  drafting: 10px-grid={'YES' if rep['grid_10px_clean'] else 'NO'}, columns={rep['column_count']}, median_col_pitch={rep['median_col_pitch_px']}px")
    errs = sum(1 for s, _, _ in rep["findings"] if s == "ERROR")
    warns = sum(1 for s, _, _ in rep["findings"] if s == "WARN")
    for sev, cat, msg in rep["findings"]:
        print(f"  [{sev}] {cat}: {msg}")
    if not rep["findings"]:
        print("  [CLEAN] Ready for PDK process mapping and simulation verification.")
    return 1 if (errs > 0 and a.strict) else 0


def cmd_to_manifest(a) -> int:
    entry, proj, doc = load_canvas_doc(a.file)
    rep = critique_canvas(entry, proj, doc)
    errs = [f for f in rep["findings"] if f[0] == "ERROR"]
    if errs and not a.allow_errors:
        for sev, cat, msg in errs:
            print(f"ERROR [{cat}]: {msg}", file=sys.stderr)
        print("Refusing conversion until electrical/ideal-element errors are resolved (or pass --allow-errors for draft inspection).", file=sys.stderr)
        return 1
    manifest = convert_to_manifest(entry, proj, doc, promote_rails=a.promote_rails)
    if a.out:
        Path(a.out).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ckt = manifest["circuits"][0]
    print(f"Converted {rep['name']!r} -> cell {ckt['cellName']}: {len(ckt['instances'])} physical instances, {len(ckt['ports'])} ports ({', '.join(p['name'] for p in ckt['ports'])})")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("critique", help="audit a JSON schematic export for electrical bugs, unsized defaults & ideal elements")
    s.add_argument("file")
    s.add_argument("--strict", action="store_true", help="exit 1 if any ERROR finding is present")
    s.set_defaults(fn=cmd_critique)

    s = sub.add_parser("manifest", help="convert a JSON schematic export to a virtuoso-bridge-exact-schematic-v1 skeleton")
    s.add_argument("file")
    s.add_argument("--out", help="output manifest JSON path")
    s.add_argument("--promote-rails", action="store_true", default=True, help="convert internal ground/vdd markers to VSS/VDD ports")
    s.add_argument("--allow-errors", action="store_true", help="write skeleton even if critique found ERRORs")
    s.set_defaults(fn=cmd_to_manifest)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
