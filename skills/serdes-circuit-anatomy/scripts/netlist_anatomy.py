#!/usr/bin/env python3
"""Read a hierarchical Spectre netlist the way a designer reads a schematic. Pure text processing, read-only.

  list   every subcircuit: ports, instance count, which masters it uses
  tree   hierarchy below one subcircuit, with instance counts
  show   compact device list of a subcircuit: W/L/fingers kept, layout-stress parameters dropped,
         arrays and series resistor chains collapsed, dummies hidden
  nets   net -> every terminal on it (M1.D, M2.G ...), most-connected first: finds bias nets and critical nodes
  find        recognised structures: differential pair, current mirror, diode, cross-coupled pair, cascode,
              inverter, pass switch, dummy
  count       unit cells of one master, grouped by how they are connected (current-source units per branch)
  roles       functional blocks: input pairs, cross-coupled pairs, mirrors, cascodes, bridge switches, off devices,
              latches, inverters, t-gates, series RC; audit of high-Z nodes and bulk ties; transistors without a label
  constraints matched pairs: the ones the wiring proves, then every equal device that sits mirror-image on the nets
              found so far (loads, cascodes, passives); mirror groups, axis devices, mirror-image nets, unequal
              devices in a pair position, and the devices it could not pair or decide
  equiv       hierarchical-to-flat LVS equivalence check between two subcircuits (proves refactoring preserved circuit)

The top level of the file (instances outside any subckt) is the subcircuit named TOP.
Transistor masters are told apart by name. The defaults accept the common styles side by side (nmos* / pmos*,
nch* / pch*, nfet* / pfet*, and names that contain nmos or pmos, e.g. nmos_core, pmos_io); give --nmos / --pmos
for any other style.

  python netlist_anatomy.py list input.scs
  python netlist_anatomy.py tree input.scs rx_top --depth 3
  python netlist_anatomy.py show input.scs ctle
  python netlist_anatomy.py nets input.scs ctle --min 3
  python netlist_anatomy.py find input.scs ctle
  python netlist_anatomy.py count input.scs ctle_bias --master pmos_unit

`find`, `roles` and `constraints` report connectivity only. A name or a recognised shape does not prove function,
sign or gain: confirm with a simulation before relying on it.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import re
import sys

TOP = "TOP"
KEEP = ("l", "w", "nf", "multi", "m", "r", "c", "nr", "lr", "wr", "nfin", "area")
SUPPLY = r"(?i)^(0|gnd!?|a?vss\w*|a?gnd\w*|\w*vdd\w*|vcc\w*)$"
NMOS = r"(?i)^n(ch|mos|fet)|nmos|nch"
PMOS = r"(?i)^p(ch|mos|fet)|pmos|pch"


def logical_lines(text):
    buf = ""
    for raw in text.splitlines():
        s = raw.rstrip()
        if s.endswith("\\"):
            buf += s[:-1] + " "
            continue
        buf += s
        if buf.strip():
            yield buf.strip()
        buf = ""
    if buf.strip():
        yield buf.strip()


def parse(path):
    """Return {subckt name: {"ports": [...], "inst": [{"n", "nodes", "m", "p"}]}}; file top level is TOP."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    subs = collections.OrderedDict()
    top = {"ports": [], "inst": []}
    cur = None
    for ln in logical_lines(text):
        if ln.startswith(("//", "*")):
            continue
        m = re.match(r"(?:inline\s+)?subckt\s+(\S+)\s*(.*)", ln)
        if m:
            cur = {"ports": [p.replace("\\", "") for p in re.sub(r"[()]", " ", m.group(2)).split()], "inst": []}
            subs[m.group(1)] = cur
            continue
        if ln.startswith("ends"):
            cur = None
            continue
        m = re.match(r"(\S+)\s*\((.*?)\)\s*(\S+)\s*(.*)", ln)
        if not m or m.group(1) in ("parameters", "include", "simulator", "global"):
            continue
        params = collections.OrderedDict((k, v) for k, v in re.findall(r"(\w+)=(\S+)", m.group(4)) if k in KEEP)
        inst = {"n": m.group(1).replace("\\", ""), "nodes": [x.replace("\\", "") for x in m.group(2).split()],
                "m": m.group(3), "p": params}
        (cur if cur is not None else top)["inst"].append(inst)
    if top["inst"]:
        subs[TOP] = top
    return subs


class Kinds:
    def __init__(self, a, subs=()):
        self.n, self.p, self.sup = re.compile(a.nmos), re.compile(a.pmos), re.compile(a.supply)
        self.subs = subs

    def mos(self, inst):
        """'N' or 'P' for a 4-terminal primitive transistor; a subcircuit instance is never a transistor."""
        if len(inst["nodes"]) != 4 or inst["m"] in self.subs:
            return ""
        return "N" if self.n.search(inst["m"]) else "P" if self.p.search(inst["m"]) else ""

    def supply(self, net):
        return bool(self.sup.match(net))


def is_dummy(inst, kinds):
    """Device that cannot conduct signal: all terminals on one net, or a MOS with drain = source."""
    nodes = inst["nodes"]
    if len(set(nodes)) == 1:
        return True
    return bool(kinds.mos(inst)) and nodes[0] == nodes[2]


def size(inst):
    return " ".join(f"{k}={v}" for k, v in inst["p"].items())


def get(subs, name):
    if name not in subs:
        close = [k for k in subs if name.lower() in k.lower()][:8]
        sys.exit(f"ERROR: no subcircuit '{name}'." + (f" Similar: {', '.join(close)}" if close else " Run `list`."))
    return subs[name]


def cmd_list(subs, a, kinds):
    for name, v in subs.items():
        if a.grep and not re.search(a.grep, name, re.I):
            continue
        c = collections.Counter(i["m"] for i in v["inst"])
        print(f"{name}  ports={len(v['ports'])} inst={len(v['inst'])}  " +
              ", ".join(f"{m}x{k}" for m, k in c.most_common(6)))


def cmd_tree(subs, a, kinds):
    get(subs, a.subckt)

    def walk(name, depth):
        c = collections.Counter(i["m"] for i in subs[name]["inst"] if i["m"] in subs)
        for m, k in c.items():
            print("  " * depth + f"{m} x{k}")
            if depth < a.depth:
                walk(m, depth + 1)
    print(a.subckt)
    walk(a.subckt, 1)


def collapse(insts):
    """Group array instances that differ only by index, and series resistor chains split by the netlister."""
    chains, groups = collections.OrderedDict(), collections.OrderedDict()
    for i in insts:
        m = re.match(r"(.+?)_\d+__\w+$", i["n"])
        if m and len(i["nodes"]) >= 2 and "r" in "".join(i["p"]) + i["m"].lower():
            chains.setdefault((m.group(1), i["m"], tuple(i["p"].items())), []).append(i)
            continue
        key = (re.sub(r"\d+", "#", i["n"]), i["m"], tuple(i["p"].items()),
               tuple(re.sub(r"<\d+>", "<*>", x) for x in i["nodes"]))
        groups.setdefault(key, []).append(i)
    return chains, groups


def cmd_show(subs, a, kinds):
    for name in a.subckt:
        v = get(subs, name)
        print(f"=== {name}  ports: {' '.join(v['ports'])}")
        insts = [i for i in v["inst"] if a.dummies or not is_dummy(i, kinds)]
        hidden = len(v["inst"]) - len(insts)
        chains, groups = collapse(insts)
        for (base, master, par), lst in chains.items():
            inner = {x["n"] for x in lst}
            ends = [n for x in lst for n in x["nodes"][:2] if n not in inner]
            print(f"  {base}  series chain x{len(lst)}  ({' .. '.join(ends)})  {master} " +
                  " ".join(f"{k}={val}" for k, val in par))
        for lst in groups.values():
            i = lst[0]
            tag = f"   [x{len(lst)}]" if len(lst) > 1 else ""
            print((f"  {i['n']} ({' '.join(i['nodes'])}) {i['m']} {size(i)}")[:a.width] + tag)
        if hidden:
            print(f"  ({hidden} dummy devices hidden; --dummies shows them)")


def terminals(v, kinds, subs):
    """net -> [(instance, terminal role)]"""
    nets = collections.OrderedDict()
    for i in v["inst"]:
        if kinds.mos(i):
            roles = "DGSB"
        elif i["m"] in subs and len(subs[i["m"]]["ports"]) == len(i["nodes"]):
            roles = subs[i["m"]]["ports"]
        else:
            roles = ["pas"] * len(i["nodes"])
        for node, role in zip(i["nodes"], roles):
            nets.setdefault(node, []).append((i, role))
    return nets


def cmd_nets(subs, a, kinds):
    v = get(subs, a.subckt)
    nets = terminals(v, kinds, subs)
    rows = []
    for net, terms in nets.items():
        if a.net and net != a.net:
            continue
        if not a.net and (kinds.supply(net) or len(terms) < a.min):
            continue
        c = collections.Counter(role for _, role in terms)
        rows.append((len(terms), net, c, terms))
    for n, net, c, terms in sorted(rows, key=lambda r: -r[0]):
        kind = "port" if net in v["ports"] else "internal"
        mix = " ".join(f"{role}:{k}" for role, k in sorted(c.items()))
        hint = ""
        if c.get("G", 0) >= 3 and c.get("D", 0) <= 2:
            hint = "  <- bias or control net (many gates)"
        elif c.get("D", 0) >= 3:
            hint = "  <- summing / output node (many drains)"
        print(f"{net}  [{kind}]  {n} terminals  {mix}{hint}")
        if a.net:
            for i, role in terms:
                print(f"    {i['n']}.{role}  {i['m']} {size(i)}")


def cmd_find(subs, a, kinds):
    v = get(subs, a.subckt)
    mos = [i for i in v["inst"] if kinds.mos(i)]
    live = [i for i in mos if not is_dummy(i, kinds)]
    out = collections.OrderedDict()

    def add(kind, text):
        out.setdefault(kind, []).append(text)

    def tag(i):
        return f"{i['n']}({kinds.mos(i)} {size(i)})"

    for i in mos:
        if is_dummy(i, kinds):
            add("dummy (cannot carry signal)", f"{i['n']} on {' '.join(dict.fromkeys(i['nodes']))}")
    for i in live:
        d, g, s, _ = i["nodes"]
        if d == g:
            add("diode-connected", f"{tag(i)} at net {d}")
    by_gate = collections.defaultdict(list)
    for i in live:
        by_gate[(i["nodes"][1], kinds.mos(i))].append(i)
    for (gate, typ), lst in by_gate.items():
        diodes = [i for i in lst if i["nodes"][0] == gate]
        outs = [i for i in lst if i["nodes"][0] != gate]
        if diodes and outs and not kinds.supply(gate):
            add("current mirror", f"gate net {gate}: reference {', '.join(tag(i) for i in diodes[:3])} -> " +
                f"{len(outs)} output device(s) to nets {', '.join(sorted({i['nodes'][0] for i in outs})[:8])}")
    on_net = collections.defaultdict(list)          # net -> terminal roles of the live transistors on it
    for i in live:
        for node, role in zip(i["nodes"][:3], "DGS"):
            on_net[node].append(role)
    seen, used = set(), set()
    for x in live:
        for y in live:
            if x is y or (y["n"], x["n"]) in seen or kinds.mos(x) != kinds.mos(y):
                continue
            xd, xg, xs, _ = x["nodes"]
            yd, yg, ys, _ = y["nodes"]
            if xg == yd and yg == xd and xd != yd:
                seen.add((x["n"], y["n"]))
                used.update((x["n"], y["n"]))
                add("cross-coupled pair (positive feedback)", f"{tag(x)} + {tag(y)} on nets {xd} / {yd}")
            elif xs == ys and xg != yg and xd != yd and x["p"] == y["p"] and not kinds.supply(xs) \
                    and xd != xg and yd != yg:
                seen.add((x["n"], y["n"]))
                used.update((x["n"], y["n"]))
                add("differential pair (common source)", f"{tag(x)} + {tag(y)}: source {xs}, gates {xg} / {yg}, "
                    f"drains {xd} / {yd}")
            elif x["p"] == y["p"] and xg != yg and xd != yd and xs != ys and not kinds.supply(xs) \
                    and not kinds.supply(ys) and xd != xg and yd != yg and a.degenerated \
                    and not kinds.supply(xg) and not kinds.supply(yg) and shares_passive(v, xs, ys, kinds):
                seen.add((x["n"], y["n"]))
                used.update((x["n"], y["n"]))
                add("differential pair (degenerated, sources joined by R or C)",
                    f"{tag(x)} + {tag(y)}: sources {xs} / {ys}, gates {xg} / {yg}, drains {xd} / {yd}")
    for x in live:
        for y in live:
            if x is y:
                continue
            mid = x["nodes"][2]
            # a stack node holds the upper source and the lower drain (plus at most one helper) and no gate
            if mid == y["nodes"][0] and kinds.mos(x) == kinds.mos(y) and not kinds.supply(mid) \
                    and x["nodes"][1] != y["nodes"][1] and "G" not in on_net[mid] and len(on_net[mid]) <= 3:
                used.update((x["n"], y["n"]))
                add("stack (cascode on top of another device)", f"{tag(x)} on top of {tag(y)} at net {x['nodes'][2]}")
            if kinds.mos(x) == "P" and kinds.mos(y) == "N" and x["nodes"][0] == y["nodes"][0] \
                    and x["nodes"][1] == y["nodes"][1]:
                fb = " (input = output: self-biased)" if x["nodes"][0] == x["nodes"][1] else ""
                add("inverter (shared gate and drain)", f"{x['n']} + {y['n']}: in {x['nodes'][1]} -> out {x['nodes'][0]}{fb}")
    for i in live:
        d, g, s, _ = i["nodes"]
        if i["n"] in used:
            continue
        if not kinds.supply(d) and not kinds.supply(s) and d != g and s != g and (kinds.supply(g) or g in v["ports"]):
            add("pass switch (neither side on a supply)", f"{tag(i)} between {d} and {s}, gate {g}")
    if not out:
        print("No MOS structure recognised. Check --nmos / --pmos patterns against the master names in `show`.")
    for kind, lines in out.items():
        print(f"## {kind}: {len(lines)}")
        for ln in lines[:a.limit]:
            print("  " + ln[:a.width])
        if len(lines) > a.limit:
            print(f"  ... {len(lines) - a.limit} more (--limit)")
    print("Connectivity only: confirm sign, gain and bias by simulation.")


def shares_passive(v, n1, n2, kinds):
    """True if a 2-terminal device joins n1 and n2 directly, or both reach one common non-supply net through one."""
    reach = collections.defaultdict(set)
    for i in v["inst"]:
        if len(i["nodes"]) in (2, 3) and not kinds.mos(i):
            a, b = i["nodes"][:2]
            reach[a].add(b)
            reach[b].add(a)
    common = {n for n in reach[n1] & reach[n2] if not kinds.supply(n)}
    return n2 in reach[n1] or bool(common)


def cmd_count(subs, a, kinds):
    v = get(subs, a.subckt)
    c = collections.Counter()
    for i in v["inst"]:
        if i["m"] == a.master:
            c[tuple(i["nodes"])] += 1
    if not c:
        sys.exit(f"ERROR: no instance of '{a.master}' in {a.subckt}. Masters used: " +
                 ", ".join(sorted({i['m'] for i in v['inst']})[:20]))
    ports = subs[a.master]["ports"] if a.master in subs else []
    if ports:
        print("ports: " + " ".join(ports))
    for nodes, k in sorted(c.items(), key=lambda r: -r[1]):
        print(f"{k:>5} x ({' '.join(nodes)})")
    print(f"{sum(c.values())} units in {len(c)} groups")


_SI_MAP = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


def _val_num(text: str | None) -> float | None:
    if not text:
        return None
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]*)\s*$", str(text))
    if not m:
        return None
    v, s = float(m.group(1)), m.group(2)
    if s.lower().startswith("meg"):
        return v * 1e6
    return v * _SI_MAP[s[0]] if s and s[0] in _SI_MAP else v


def _mult_of(params: dict) -> float:
    m = _val_num(params.get("m")) or _val_num(params.get("multi")) or 1.0
    return m


def _eff_width(params: dict) -> str:
    w = _val_num(params.get("w"))
    m = _mult_of(params)
    if w is not None:
        return f"{w * m:.4g}"
    nf = _val_num(params.get("nf")) or 1.0
    return f"units={nf * m:g}"


def _flatten_subckt(subs: dict, root: str, kinds: Kinds):
    """Flatten hierarchical subcircuit instances down to primitive leaves."""
    top = get(subs, root)
    leaves = []

    def expand(sub_name: str, prefix: str, net_map: dict[str, str], stack: set[str]):
        if sub_name in stack:
            sys.exit(f"ERROR: recursive subcircuit instantiation involving {sub_name}")
        cur = subs[sub_name]
        for inst in cur["inst"]:
            mapped = [net_map.get(n, f"{prefix}{n}" if prefix and not kinds.supply(n) else n) for n in inst["nodes"]]
            child = inst["m"]
            iname = f"{prefix}{inst['n']}"
            if child in subs and len(subs[child]["ports"]) == len(mapped):
                cmap = dict(zip(subs[child]["ports"], mapped))
                expand(child, iname + ".", cmap, stack | {sub_name})
            else:
                leaves.append({"n": iname, "nodes": mapped, "m": child, "p": collections.OrderedDict(inst["p"])})

    expand(root, "", {p: p for p in top["ports"]}, set())
    return list(top["ports"]), leaves


def _merge_parallel(leaves: list[dict], kinds: Kinds):
    """Filter dummies and merge parallel identical MOS devices (same D,G,S,B,master,L)."""
    dummies = []
    live_raw = []
    for i in leaves:
        if is_dummy(i, kinds):
            dummies.append(i)
        else:
            live_raw.append(i)
    grouped = collections.OrderedDict()
    passives = []
    for i in live_raw:
        typ = kinds.mos(i)
        if typ:
            lval = i["p"].get("l", "")
            key = (tuple(i["nodes"]), i["m"], lval)
            grouped.setdefault(key, []).append(i)
        else:
            passives.append(i)
    mos = []
    for (nodes, master, lval), lst in grouped.items():
        w_sum = 0.0
        has_w = False
        units = 0.0
        for x in lst:
            m = _mult_of(x["p"])
            wv = _val_num(x["p"].get("w"))
            if wv is not None:
                w_sum += wv * m
                has_w = True
            nf = _val_num(x["p"].get("nf")) or 1.0
            units += nf * m
        p = collections.OrderedDict()
        if lval:
            p["l"] = lval
        if has_w:
            p["w_tot"] = f"{w_sum * 1e6:.4g}u"
        p["units"] = f"{units:g}"
        names = lst[0]["n"] if len(lst) == 1 else f"{lst[0]['n']}[+{len(lst)-1}]"
        mos.append({"n": names, "members": [x["n"] for x in lst], "nodes": list(nodes), "m": master, "p": p, "units": units, "w_sum": w_sum})
    return mos, passives, dummies


def _is_ground(net: str) -> bool:
    return bool(re.match(r"(?i)^(0|gnd!?|a?vss\w*|a?gnd\w*)$", net))


def _passive_kind(inst, kinds) -> str:
    """'R' or 'C' for a 2- or 3-terminal passive, from its master name and parameter names; '' when unknown."""
    if len(inst["nodes"]) not in (2, 3) or inst["m"] in kinds.subs:
        return ""
    master, keys = inst["m"].lower(), {k.lower() for k in inst["p"]}
    if master.startswith("c") or "c" in keys:
        return "C"
    if master.startswith("r") or "r" in keys:
        return "R"
    if any(t in master for t in ("cap", "mom", "mim")):
        return "C"
    return "R" if "res" in master else ""


def _is_off(m, kinds) -> bool:
    """Gate on the rail that switches this device off: a dummy, a leaker or a protection device, never a cascode."""
    gate = m["nodes"][1]
    return _is_ground(gate) if kinds.mos(m) == "N" else kinds.supply(gate) and not _is_ground(gate)


def _pair_scan(mos, passives, kinds):
    """Device pairs found from the connections alone. Every search goes through a net index, so a flattened top
    level with thousands of devices stays fast.

    Returns (cross, common, degenerated, by_drain, by_gate); each pair is (x, y) in netlist order:
      cross        the gate of each device is on the drain of the other
      common       both sources on one net that is not a supply; different gates and drains; neither is diode-connected
      degenerated  same master and L; the two source nets are joined by a passive, directly or through one common net
    Two devices that only share a supply as their source are not a pair here: most unrelated devices look like that.
    """
    order = {id(m): k for k, m in enumerate(mos)}
    typ = {id(m): kinds.mos(m) for m in mos}
    by_drain, by_gate, by_source = (collections.defaultdict(list) for _ in range(3))
    for m in mos:
        by_drain[m["nodes"][0]].append(m)
        by_gate[m["nodes"][1]].append(m)
        by_source[m["nodes"][2]].append(m)
    reach = collections.defaultdict(set)
    for p in passives:
        if len(p["nodes"]) in (2, 3):
            n1, n2 = p["nodes"][:2]
            reach[n1].add(n2)
            reach[n2].add(n1)
    cross, common, degenerated = [], [], []
    for x in mos:
        xd, xg, xs, _ = x["nodes"]

        def later(y):
            return order[id(y)] > order[id(x)] and typ[id(y)] == typ[id(x)]

        crossed = set()
        for y in by_drain[xg]:
            if later(y) and y["nodes"][1] == xd and y["nodes"][0] != xd:
                cross.append((x, y))
                crossed.add(id(y))
        if xd == xg or kinds.supply(xs):
            continue
        for y in by_source[xs]:
            yd, yg = y["nodes"][0], y["nodes"][1]
            if later(y) and id(y) not in crossed and xg != yg and xd != yd and yd != yg:
                common.append((x, y))
        if kinds.supply(xg) or not reach[xs]:
            continue
        near = set(reach[xs])
        for mid in reach[xs]:
            if not kinds.supply(mid):
                near |= reach[mid]
        near.discard(xs)
        found = [y for ys in near if not kinds.supply(ys) for y in by_source[ys]]
        for y in sorted(found, key=lambda m: order[id(m)]):
            yd, yg = y["nodes"][0], y["nodes"][1]
            if later(y) and id(y) not in crossed and xg != yg and xd != yd and yd != yg and not kinds.supply(yg) \
                    and x["m"] == y["m"] and x["p"].get("l") == y["p"].get("l"):
                degenerated.append((x, y))
    # a device of a cross-coupled pair has an output on its gate: it is no input pair with a neighbour on the same source
    latched = {id(m) for pair in cross for m in pair}
    common = [p for p in common if id(p[0]) not in latched and id(p[1]) not in latched]
    degenerated = [p for p in degenerated if id(p[0]) not in latched and id(p[1]) not in latched]
    return cross, common, degenerated, by_drain, by_gate


def cmd_roles(subs, a, kinds):
    ports, leaves = _flatten_subckt(subs, a.subckt, kinds) if a.flatten else (list(get(subs, a.subckt)["ports"]), get(subs, a.subckt)["inst"])
    mos, passives, dummies = _merge_parallel(leaves, kinds)
    port_set = set(ports)
    print(f"=== Functional & Structural Recognition: {a.subckt} ({'flattened' if a.flatten else 'single-level'})")
    print(f"  ports ({len(ports)}): {' '.join(ports)}")
    print(f"  preprocessed: {len(leaves)} leaf instances -> {len(mos)} merged MOS, {len(passives)} passives/other, {len(dummies)} dummies")

    cross, common, degenerated, by_drain, by_gate = _pair_scan(mos, passives, kinds)
    diodes = {i["n"]: i for i in mos if i["nodes"][0] == i["nodes"][1] and not kinds.supply(i["nodes"][0])}
    # Level-1 & Level-2 composites
    by_gate_type = collections.defaultdict(list)
    for i in mos:
        by_gate_type[(i["nodes"][1], kinds.mos(i))].append(i)

    mirrors = []
    for (gate, typ), lst in by_gate_type.items():
        if kinds.supply(gate) or len(lst) < 2:
            continue
        refs, via = [i for i in lst if i["n"] in diodes], None
        if not refs:                                # diode-connected through the cascode stacked on the reference
            ref, via = _mirror_reference(lst, by_drain)
            refs = [ref] if ref is not None else []
        outs = [i for i in lst if all(i is not r for r in refs)]
        if refs and outs:
            ref_u = sum(r["units"] for r in refs)
            for o in outs:
                same_src = any(r["nodes"][2] == o["nodes"][2] for r in refs)
                ratio = o["units"] / ref_u if ref_u else 1.0
                mirrors.append((gate, typ, refs[0], o, ratio, same_src, via))

    # Differential pairs, ranked by external-port touch. A cross-coupled pair is not one: its gates are outputs.
    diff_pairs = []
    for mode, pairs in (("common-source", common), ("RC-degenerated", degenerated)):
        for x, y in pairs:
            if x["p"].get("l") == y["p"].get("l"):
                xs, ys = x["nodes"][2], y["nodes"][2]
                ext_score = int(x["nodes"][1] in port_set) + int(y["nodes"][1] in port_set)
                diff_pairs.append((ext_score, mode, x, y, xs if xs == ys else f"{xs}/{ys}"))
    diff_pairs.sort(key=lambda t: -t[0])

    # the two nets of a pair (drains, gates), and the devices that sit on the source net of their own pair
    pair_nets, on_tail = set(), {}
    for x, y in cross + common + degenerated:
        for k in (0, 1):
            n1, n2 = x["nodes"][k], y["nodes"][k]
            if n1 != n2 and not kinds.supply(n1) and not kinds.supply(n2):
                pair_nets.add(frozenset((n1, n2)))
        on_tail[id(x)], on_tail[id(y)] = x["nodes"][2], y["nodes"][2]

    # Cascode pairs (upper.S == lower.D, same polarity, distinct gates). Not a cascode: a device that is off, a pair
    # on its own tail node, a switch that joins the two nets of a pair, and a stack node that is a port.
    cascodes, bridges, off = [], [], []
    for up in mos:
        d, g, mid, _ = up["nodes"]
        if _is_off(up, kinds):
            off.append(up)
        elif frozenset((d, mid)) in pair_nets:
            bridges.append(up)
        elif not kinds.supply(mid) and mid not in port_set and on_tail.get(id(up)) != mid:
            cascodes += [(up, lo, mid) for lo in by_drain[mid]
                         if lo is not up and kinds.mos(lo) == kinds.mos(up) and lo["nodes"][1] != g]

    # Clocked (tri-state) inverter: a two-high P stack and a two-high N stack on one output; one P and one N device
    # share the data gate, the other two are the switches (clock phases or enables). The switches are not cascodes.
    clocked, taken = [], set()
    stacks = collections.defaultdict(lambda: {"P": [], "N": []})
    for up, lo, mid in cascodes:
        if kinds.supply(lo["nodes"][2]):
            stacks[up["nodes"][0]][kinds.mos(up)].append((up, lo))
    for out_net, both in stacks.items():
        for pu, pl in both["P"]:
            for nu, nl in both["N"]:
                shared = {pu["nodes"][1], pl["nodes"][1]} & {nu["nodes"][1], nl["nodes"][1]}
                if len(shared) == 1 and not {id(pu), id(pl), id(nu), id(nl)} & taken:
                    data = next(iter(shared))
                    pd, ps = (pu, pl) if pu["nodes"][1] == data else (pl, pu)
                    nd, ns = (nu, nl) if nu["nodes"][1] == data else (nl, nu)
                    clocked.append((data, out_net, pd, nd, ps, ns))
                    taken.update((id(pu), id(pl), id(nu), id(nl)))
    cascodes = [c for c in cascodes if id(c[0]) not in taken]

    # Transmission gates & regenerative cross-coupled inverters
    n_by_dg, n_by_ends = collections.defaultdict(list), collections.defaultdict(list)
    for n in mos:
        if kinds.mos(n) == "N":
            n_by_dg[(n["nodes"][0], n["nodes"][1])].append(n)
            n_by_ends[frozenset((n["nodes"][0], n["nodes"][2]))].append(n)
    inv_map = {}
    for p in mos:
        if kinds.mos(p) == "P":
            for n in n_by_dg.get((p["nodes"][0], p["nodes"][1]), ()):
                inv_map[(p["nodes"][1], p["nodes"][0])] = (p, n)
    latches = []
    seen_l = set()
    for (in1, out1), pn1 in inv_map.items():
        if (out1, in1) in inv_map and in1 != out1 and (out1, in1) not in seen_l:
            seen_l.add((in1, out1))
            pn2 = inv_map[(out1, in1)]
            latches.append((in1, out1, pn1, pn2))

    tgates = []
    for p in mos:
        if kinds.mos(p) != "P":
            continue
        ps = {p["nodes"][0], p["nodes"][2]}
        if len(ps) == 2 and not any(kinds.supply(z) for z in ps):
            tgates += [(p, n, sorted(ps)) for n in n_by_ends.get(frozenset(ps), ())]

    # RC series compensation: the node between R and C carries no transistor drain or source
    # (an R and a C on the source of a pair are its degeneration, not a compensation branch)
    res_list = [p for p in passives if _passive_kind(p, kinds) == "R"]
    cap_list = [p for p in passives if _passive_kind(p, kinds) == "C"]
    channel_nets = {m["nodes"][k] for m in mos for k in (0, 2)}
    cap_at = collections.defaultdict(list)
    for c in cap_list:
        for nd in set(c["nodes"][:2]):
            cap_at[nd].append(c)
    rc_comp = []
    for r in res_list:
        rn = set(r["nodes"][:2])
        for mnode in sorted(rn):
            if kinds.supply(mnode) or mnode in port_set or mnode in channel_nets:
                continue
            for c in cap_at[mnode]:
                cn = set(c["nodes"][:2])
                ends = sorted(rn - {mnode}) + sorted(cn - {mnode})          # the far end of R, then the far end of C
                if len(rn & cn) == 1 and len(ends) == 2 and ends[0] != ends[1] and not any(kinds.supply(e) for e in ends):
                    rc_comp.append((r["n"], c["n"], ends[0], mnode, ends[1]))

    if diff_pairs:
        print("\n## Differential Input / Signal Pairs (ranked by port connectivity)")
        for score, mode, x, y, tail in diff_pairs:
            role = "PRIMARY INPUT STAGE" if score == 2 else ("INTERNAL DIFF STAGE" if score == 0 else "ASYMMETRIC PORT PAIR")
            tails = [m["n"] for nd in dict.fromkeys((x["nodes"][2], y["nodes"][2])) for m in by_drain[nd] if m is not x and m is not y]
            loads = [m["n"] for nd in dict.fromkeys((x["nodes"][0], y["nodes"][0])) for m in by_drain[nd] if m is not x and m is not y]
            print(f"  [{role}, {mode}] {x['n']} + {y['n']} ({kinds.mos(x)}): gates {x['nodes'][1]}/{y['nodes'][1]} -> drains {x['nodes'][0]}/{y['nodes'][0]}, tail={tail}"
                  + (f", tail_src={','.join(tails[:3])}" if tails else "")
                  + (f", drain_loads={','.join(loads[:4])}" if loads else ""))
    if cross:
        print("\n## Cross-Coupled Pairs (each gate on the other drain: regeneration, negative resistance or negative capacitance)")
        for x, y in cross[:a.limit]:
            xs, ys = x["nodes"][2], y["nodes"][2]
            print(f"  [CROSS-COUPLED] {x['n']} + {y['n']} ({kinds.mos(x)}): nets {x['nodes'][0]} / {y['nodes'][0]}, "
                  + (f"common source {xs}" if xs == ys else f"sources {xs} / {ys}") + " -> the gates are outputs, not inputs")
    if mirrors:
        print("\n## Current Mirrors & Bias Distribution")
        for gate, typ, ref, out, ratio, same_src, via in mirrors[:a.limit]:
            warn = "" if same_src else " [NOTE: source nets differ -> check degeneration or level shift]"
            how = f", ref diode-connected through series device {via['n']}" if via else ""
            print(f"  [{typ}-mirror {ratio:.3g}x] ref {ref['n']} -> out {out['n']} (gate={gate}, out_drain={out['nodes'][0]}{how}){warn}")
    if cascodes:
        print("\n## Cascode Stacks")
        for up, lo, mid in cascodes[:a.limit]:
            print(f"  [{kinds.mos(up)}-cascode] {up['n']} (gate={up['nodes'][1]}) stacked on {lo['n']} (gate={lo['nodes'][1]}) at mid={mid}")
    if clocked:
        print("\n## Clocked / Tri-State Inverters (a series switch in each branch; the switches are not cascodes)")
        for data, out_net, pd, nd, ps, ns in clocked[:a.limit]:
            print(f"  in {data} -> out {out_net}: data devices {pd['n']} + {nd['n']}, "
                  f"switches {ps['n']} (gate={ps['nodes'][1]}) + {ns['n']} (gate={ns['nodes'][1]})")
        if len(clocked) > a.limit:
            print(f"  ... {len(clocked) - a.limit} more (--limit)")
    if bridges:
        print("\n## Switches Between the Two Nets of a Pair (reset, equalise or short; not a cascode)")
        for m in bridges[:a.limit]:
            print(f"  [BRIDGE SWITCH] {m['n']} ({kinds.mos(m)}, gate={m['nodes'][1]}) joins {m['nodes'][0]} and {m['nodes'][2]}")
    if off:
        print("\n## Off Devices (gate on the rail that turns the device off: dummy, leaker or protection)")
        for m in off[:a.limit]:
            print(f"  [OFF] {m['n']} ({kinds.mos(m)}, gate={m['nodes'][1]}) between {m['nodes'][0]} and {m['nodes'][2]}")
    if latches:
        print("\n## Regenerative Latch / Cross-Coupled Inverters")
        for n1, n2, (p1, m1), (p2, m2) in latches:
            print(f"  nodes {n1} <-> {n2}: ({p1['n']}+{m1['n']}) cross-coupled with ({p2['n']}+{m2['n']})")
    if tgates:
        print("\n## Complementary Transmission Gates")
        for p, n, ends in tgates:
            print(f"  {p['n']}(P, gate={p['nodes'][1]}) || {n['n']}(N, gate={n['nodes'][1]}) between {ends[0]} and {ends[1]}")
    if rc_comp:
        print("\n## Series-RC Compensation / Zero-Pole Branches")
        for rn, cn, e1, mid, e2 in rc_comp:
            print(f"  {rn} + {cn} between {e1} and {e2} (internal node {mid})")
    in_latch = {id(m) for _, _, pn1, pn2 in latches for m in pn1 + pn2}
    inverters = [(p, n) for p, n in inv_map.values() if id(p) not in in_latch]
    if inverters:
        print(f"\n## CMOS Inverters / Logic Stages (shared gate and drain): {len(inverters)}")
        for p, n in inverters[:a.limit]:
            print(f"  {p['n']} + {n['n']}: in {p['nodes'][1]} -> out {p['nodes'][0]}")
        if len(inverters) > a.limit:
            print(f"  ... {len(inverters) - a.limit} more (--limit)")

    labelled = {id(m) for _, _, x, y, _ in diff_pairs for m in (x, y)} | {id(m) for pair in cross for m in pair} | in_latch
    labelled |= {id(m) for row in mirrors for m in (row[2], row[3])} | {id(m) for up, lo, _ in cascodes for m in (up, lo)}
    labelled |= taken | {id(m) for m in bridges + off} | {id(m) for p, n, _ in tgates for m in (p, n)} | {id(m) for pair in inverters for m in pair}
    rest = [m for m in mos if id(m) not in labelled]
    if rest:
        print(f"\n## No Label: {len(rest)} of {len(mos)} transistors")
        print("  " + ", ".join(m["n"] for m in rest[:a.limit]) + (f", ... {len(rest) - a.limit} more" if len(rest) > a.limit else ""))
        print("  No pattern above fits them (single devices, tail and bias sources, unusual structures). Read their nets with "
              "`show` / `nets` and name the role yourself; no label does not mean no function.")

    # Safety Audit 1: High-Z unservoed internal nodes (drains/gates/caps only, no diode, no R, no source)
    net_roles = collections.defaultdict(set)
    for m in mos:
        d, g, s, _ = m["nodes"]
        net_roles[d].add("D_diode" if d == g else "D")
        net_roles[g].add("G")
        net_roles[s].add("S")
        if _is_ground(g) if kinds.mos(m) == "P" else kinds.supply(g) and not _is_ground(g):
            net_roles[d].add("S")           # gate on the rail that turns it on: a closed switch, its drain follows its source
    for r in res_list:
        for nd in r["nodes"][:2]:
            net_roles[nd].add("R")

    def held(nd):
        """The node is defined without an outer loop: diode-connected through a cascode, or driven by a CMOS gate."""
        drivers = by_drain[nd]
        if any(b["nodes"][0] == c["nodes"][2] for c in drivers for b in by_gate[nd]):
            return True                 # the device whose gate is here has its drain under the device that drives here
        gates = {kind: {m["nodes"][1] for m in drivers if kinds.mos(m) == kind} for kind in "NP"}
        return bool(gates["N"] & gates["P"])    # a P and an N device with one gate net drive it: a logic output

    high_z = [
        nd for nd, rl in net_roles.items()
        if not kinds.supply(nd) and nd not in port_set and "D" in rl
        and not (rl & {"S", "D_diode", "R"}) and not held(nd)
    ]
    if high_z:
        print("\n## Electrical Audit: High-Impedance Internal Nodes (verify CMFB / DC servo / clocked reset)")
        for nd in sorted(high_z):
            print(f"  [HIGH-Z] {nd}: driven only by drains ({sorted(net_roles[nd])}) -> needs CMFB, outer DC feedback or reset switch")

    # Safety Audit 2: Bulk-tie hazards (NMOS bulk not on ground/VSS)
    bulk_hazards = []
    for m in mos:
        if kinds.mos(m) == "N":
            _, _, s, b = m["nodes"]
            if not _is_ground(b) and b not in port_set:
                bulk_hazards.append((m["n"], s, b))
    if bulk_hazards:
        print("\n## Process Audit: Non-Ground NMOS Bulk Connections")
        for nm, s, b in bulk_hazards:
            print(f"  [WELL CHECK] {nm}: NMOS bulk={b} (source={s}) is not VSS/GND -> valid ONLY for isolated deep-N-well / SOI devices!")
    print("\nConnectivity only: a label says how the devices are wired, not what they do. Confirm sign, gain and bias by simulation.")


def _mirror_reference(group, by_drain):
    """(reference device, series device or None) of devices that share a gate net: the one that is diode-connected,
    directly or through one device in series between its drain and the gate net (a cascode stacked on it, or a
    switch such as a power-down device, either way round)."""
    for r in group:
        if r["nodes"][0] == r["nodes"][1]:
            return r, None
    for r in group:
        gate, drain = r["nodes"][1], r["nodes"][0]
        for c in by_drain[gate]:
            if c is not r and c["nodes"][2] == drain:
                return r, c
        for c in by_drain[drain]:
            if c is not r and c["nodes"][2] == gate and c["nodes"][1] != gate:
                return r, c
    return None, None


POLARITY = (("p", "n"), ("p", "m"), ("t", "c"), ("pos", "neg"), ("plus", "minus"), ("", "b"), ("", "_b"), ("", "bar"), ("", "_bar"), ("", "_n"))


def _named_pairs(names):
    """Names that differ only by a polarity mark: (inp, inn), (ck, ckb), (d_p, d_n), (q<3>, qb<3>). A name is no proof."""
    def parts(n):
        m = re.match(r"^(.*?)((?:<\d+>|\[\d+\])?)$", n.lower())
        return m.group(1), m.group(2)

    by_low = {}
    for n in names:
        by_low.setdefault(n.lower(), n)
    out, used = [], set()
    for n in names:
        base, index = parts(n)
        if n in used or not base:
            continue
        for mark, other in POLARITY:
            if mark and not base.endswith(mark):
                continue
            partner = by_low.get((base[:len(base) - len(mark)] if mark else base) + other + index)
            if partner and partner != n and partner not in used and (base[:len(base) - len(mark)] if mark else base):
                out.append((n, partner))
                used.update((n, partner))
                break
    return out


def _index_run(names):
    """('NB<1:16>', 16) for NB<1>..NB<16>; (first name, 1) when the names are not one bus."""
    found = [re.match(r"^(.*)<(\d+)>$", n) for n in names]
    if len(names) < 2 or not all(found) or len({m.group(1) for m in found}) != 1:
        return names[0], 1
    idx = sorted(int(m.group(2)) for m in found)
    return f"{found[0].group(1)}<{idx[0]}:{idx[-1]}>", len(names)


def cmd_constraints(subs, a, kinds):
    ports, leaves = _flatten_subckt(subs, a.subckt, kinds) if a.flatten else (list(get(subs, a.subckt)["ports"]), get(subs, a.subckt)["inst"])
    mos, passives, _ = _merge_parallel(leaves, kinds)
    print(f"=== Symmetry, Matching & Layout Constraints: {a.subckt}")
    cross, common, degenerated, by_drain, by_gate = _pair_scan(mos, passives, kinds)

    # Every device that can have a mirror-image partner. "t" are the terminals that must map onto the partner's:
    # D, G, S of a transistor; the two ends of a passive (either way round); every pin of a subcircuit instance.
    elems = []
    for m in mos:
        elems.append({"n": m["n"], "t": tuple(m["nodes"][:3]), "swap": False, "bulk": m["nodes"][3], "what": f"{m['m']} {size(m)}",
                      "kind": ("M", kinds.mos(m)), "key": ("M", kinds.mos(m), m["m"], m["p"].get("l", ""), f"{m['units']:g}", f"{m['w_sum']:.6g}")})
    for p in passives:
        two = len(p["nodes"]) in (2, 3) and p["m"] not in kinds.subs
        terms = tuple(p["nodes"][:2] if two else p["nodes"])
        if len(set(terms)) > 1:
            elems.append({"n": p["n"], "t": terms, "swap": two, "bulk": None, "what": f"{p['m']} {size(p)}".strip(),
                          "kind": ("X", p["m"]), "key": ("X", p["m"], tuple(sorted(p["p"].items())))})
    by_name = {e["n"]: e for e in elems}
    place = {e["n"]: k for k, e in enumerate(elems)}
    on_net = collections.defaultdict(list)                  # net -> [(element, terminal position)]
    for e in elems:
        for pos, net in enumerate(e["t"]):
            on_net[net].append((e, pos))

    mate, partner = {}, {}                                  # net -> mirror-image net; device name -> partner name
    sym_pairs, mismatches, work, undecided = [], [], [], {}
    by_name_only = set()                                    # nets whose mirror image rests on a port name, not on wiring

    def fit(xt, yt):
        """None when yt cannot be the mirror image of xt; else the net pairs that this match adds.
        A net that both devices share (a common bias, a tail, a supply) always fits."""
        new = {}
        for n1, n2 in zip(xt, yt):
            if n1 == n2:
                continue
            if kinds.supply(n1) or kinds.supply(n2):
                return None                                 # two different supplies, or a supply against a signal
            known = mate.get(n1, new.get(n1))
            if known is not None:
                if known != n2:
                    return None
            elif n2 in mate or n2 in new:
                return None
            else:
                new[n1], new[n2] = n2, n1
        return new

    def accept(x, y, why, new, weak=False):
        if place[y["n"]] < place[x["n"]]:
            x, y = y, x
        sym_pairs.append((x, y, why))
        partner[x["n"]], partner[y["n"]] = y["n"], x["n"]
        for n1, n2 in new.items():
            if n1 not in mate:
                mate[n1] = n2
                if weak:
                    by_name_only.add(n1)
                if n1 < n2:
                    work.append((n1, n2))
        if x["bulk"] is not None:
            (xs, xb), (ys, yb) = (x["t"][2], x["bulk"]), (y["t"][2], y["bulk"])
            if (xb == xs) != (yb == ys) or (kinds.supply(xb) and kinds.supply(yb) and xb != yb):
                mismatches.append(f"{x['n']} vs {y['n']}: asymmetric bulk tie ({xb} vs {yb})")

    def facing(x, pos, y, q):
        """Terminals of y in the order that puts its terminal q opposite terminal pos of x; None when that cannot be."""
        if q == pos:
            return y["t"]
        return y["t"][::-1] if x["swap"] else None

    # 1. Pairs that the wiring itself proves (cross-coupled, common source, degenerated sources).
    for why, pairs in (("wired as a pair: cross-coupled", cross), ("wired as a pair: common source", common),
                       ("wired as a pair: degenerated sources", degenerated)):
        for mx, my in pairs:
            x, y = by_name[mx["n"]], by_name[my["n"]]
            if x["n"] in partner or y["n"] in partner:
                continue
            new = fit(x["t"], y["t"])
            if new is None:
                continue
            if x["key"] == y["key"]:
                accept(x, y, why, new)
            else:
                mismatches.append(f"{x['n']} vs {y['n']}: {why}, but not the same device ({x['what']} vs {y['what']}): an intended ratio, or a mismatch")
    #    The same for cells: two instances of one master with two pins exchanged and every other pin shared
    #    (two inverters back to back, two halves of a latch) are a cross-coupled pair of cells.
    cells = collections.defaultdict(list)
    for e in elems:
        if e["kind"][0] == "X" and not e["swap"]:
            cells[e["key"]].append(e)
    for same in cells.values():
        for i, x in enumerate(same[:200]):
            for y in same[i + 1:200]:
                differ = [k for k, (n1, n2) in enumerate(zip(x["t"], y["t"])) if n1 != n2]
                if x["n"] in partner or y["n"] in partner or len(differ) != 2:
                    continue
                p, q = differ
                new = fit(x["t"], y["t"]) if (x["t"][p], x["t"][q]) == (y["t"][q], y["t"][p]) else None
                if new is not None:
                    accept(x, y, "wired as a pair: cross-coupled cells", new)

    # 2. Follow the symmetry outwards. Two equal devices are a pair when one hangs on a net and the other on its
    #    mirror-image net, and every other terminal is shared, already mirror-image, or defines a new mirror-image net pair.
    #    Loads on a common bias, cascodes, mirrors behind cascodes, feedback and degeneration passives are found this way.
    skipped, tried, rollback, before = 0, set(), None, 0
    while True:
        if not work:
            # 3. Last and weakest: ports named as a pair (inp/inn, ck/ckb). Kept only when equal devices hang on both.
            seed = next(((n1, n2) for n1, n2 in _named_pairs([p for p in ports if not kinds.supply(p)])
                         if n1 not in mate and n2 not in mate and (n1, n2) not in tried), None)
            if seed is None:
                break
            tried.add(seed)
            before = len(sym_pairs)
            mate[seed[0]], mate[seed[1]] = seed[1], seed[0]
            by_name_only.update(seed)
            work.append(seed)
            rollback = seed
        n1, n2 = work.pop(0)
        weak = n1 in by_name_only
        where = f"mirror image on {n1} / {n2}" + (", ports named as a pair: confirm" if weak else "")
        left = [(e, pos) for e, pos in on_net[n1] if e["n"] not in partner]
        right = [(e, pos) for e, pos in on_net[n2] if e["n"] not in partner]
        if len(left) * len(right) > 40000:
            skipped += 1
            left = right = []
        for exact_only in (True, False):                    # first the matches that need no new net pair
            options = {}
            for x, pos in left:
                if x["n"] in partner:
                    continue
                found = []
                for y, q in right:
                    if y is x or y["n"] in partner or y["kind"] != x["kind"]:
                        continue
                    yt = facing(x, pos, y, q)
                    new = fit(x["t"], yt) if yt is not None else None
                    if new is None or (exact_only and new):
                        continue
                    if y["key"] == x["key"]:
                        found.append((y, yt))
                    elif exact_only and not weak:
                        msg = (f"{x['n']} vs {y['n']}: mirror image on {n1} / {n2}, but not the same device "
                               f"({x['what']} vs {y['what']}): an intended ratio, or a mismatch")
                        if msg not in mismatches:
                            mismatches.append(msg)
                if exact_only and found:                    # equal devices in the same place are interchangeable: take the first
                    accept(x, found[0][0], where, {}, weak)
                elif found:
                    options[x["n"]] = found
            wanted = collections.Counter(y["n"] for found in options.values() for y, _ in found)
            for xn, found in options.items():
                y, yt = found[0]
                new = fit(by_name[xn]["t"], yt)             # again: an earlier match of this round may have settled a net
                if len(found) == 1 and wanted[y["n"]] == 1 and xn not in partner and y["n"] not in partner and new is not None:
                    accept(by_name[xn], y, where, new, weak)
                elif xn not in partner and not weak:
                    undecided[xn] = [cand["n"] for cand, _ in found]
        if rollback == (n1, n2) and len(sym_pairs) == before:   # the name found no equal devices: it stays a name
            for n in rollback:
                mate.pop(n, None)
                by_name_only.discard(n)
        if rollback == (n1, n2):
            rollback = None

    # Devices that join a net to its own mirror image sit on the axis.
    axis = []
    for e in elems:
        if e["n"] in partner:
            continue
        ends = (e["t"][0], e["t"][2]) if e["kind"][0] == "M" else (e["t"][0], e["t"][-1]) if e["swap"] else None
        if ends and ends[0] != ends[1] and mate.get(ends[0]) == ends[1]:
            axis.append(e)
    on_axis = {e["n"] for e in axis}
    undecided = {x: [y for y in ys if y not in partner] for x, ys in undecided.items() if x not in partner}
    undecided = {x: ys for x, ys in undecided.items() if ys}

    # Devices on one gate net with one L: a mirror when the reference is in this block, else a group biased from outside.
    groups = collections.defaultdict(list)
    for m in mos:
        if not kinds.supply(m["nodes"][1]):
            groups[(m["nodes"][1], kinds.mos(m), m["p"].get("l", ""))].append(m)
    mirror_groups, bias_groups = [], []
    for (gate, _, _), lst in groups.items():
        if len(lst) < 2:
            continue
        ref, cas = _mirror_reference(lst, by_drain)
        if ref is not None:
            mirror_groups.append((lst, ref, cas))
        elif not by_drain[gate]:                             # no transistor of this block drives the gate net: a bias input
            bias_groups.append(lst)
    grouped = {m["n"] for lst in [g[0] for g in mirror_groups] + bias_groups for m in lst}
    alone = [e for e in elems if e["n"] not in partner and e["n"] not in on_axis and e["n"] not in grouped]

    limit = a.limit
    print(f"## Symmetric pairs (common-centroid / matched orientation): {len(sym_pairs)}")
    rows = collections.OrderedDict()                        # the bits of a bus are one line
    for x, y, why in sorted(sym_pairs, key=lambda t: place[t[0]["n"]]):
        bus = tuple(re.sub(r"<\d+>", "<>", s) for s in (x["n"], y["n"], why))
        rows.setdefault(bus + (x["what"],) if "<>" in bus[0] and "<>" in bus[1] else (x["n"], y["n"]), []).append((x, y, why))
    for group in list(rows.values())[:limit]:
        x, y, why = group[0]
        (xn, count), (yn, _) = _index_run([g[0]["n"] for g in group]), _index_run([g[1]["n"] for g in group])
        if count == 1 and len(group) > 1:
            xn, yn, count = f"{x['n']} ...", f"{y['n']} ...", len(group)
        advice = ("common-centroid (ABBA), dummies on ends, equal well distance" if x["kind"][0] == "M"
                  else "same unit, orientation and surroundings on both sides")
        print(f"  PAIR ({xn}, {yn}){f' x{count}' if count > 1 else ''}  [{why}] {x['what']} -> {advice}")
    if len(rows) > limit:
        print(f"  ... {len(rows) - limit} more lines (--limit)")
    if axis:
        print(f"## Devices on the symmetry axis: {len(axis)}")
        for e in axis[:limit]:
            print(f"  AXIS {e['n']} ({e['what']}) joins {e['t'][0]} and {e['t'][-1]} -> centre line, or two equal halves")
    print(f"## Same-unit groups (ratioed mirrors): {len(mirror_groups)}")
    for lst, ref, cas in mirror_groups[:limit]:
        ratios = ", ".join(f"{x['n']} x{x['units']:g}" for x in lst)
        how = f"reference {ref['n']}" + (f", diode-connected through series device {cas['n']}" if cas else "")
        print(f"  MIRROR gate={lst[0]['nodes'][1]} ({ratios}) {how} -> interdigitated identical unit fingers, dummy ends")
    if bias_groups:
        print(f"## Same-gate groups biased from outside this block: {len(bias_groups)}")
        for lst in bias_groups[:limit]:
            ratios = ", ".join(f"{x['n']} x{x['units']:g}" for x in lst)
            print(f"  GROUP gate={lst[0]['nodes'][1]} ({ratios}) -> same unit device and orientation when they are current sources or cascodes")
    nets = sorted({tuple(sorted(p)) for p in mate.items()})
    print(f"## Differential nets (mirror-image nets: length/via/shielding match): {len(nets)}")
    for n1, n2 in nets[:limit]:
        print(f"  DIFF_NET ({n1}, {n2}) -> symmetric parasitic C and R, matched crossovers")
    if mismatches:
        print(f"## Symmetry Warnings: {len(mismatches)}")
        for msg in mismatches[:limit]:
            print("  WARNING: " + msg)
    else:
        print("## Symmetry Warnings: 0 (every listed pair has the same master, L, width, units and bulk tie)")
    if undecided:
        print(f"## Candidates the wiring does not decide: {len(undecided)}")
        for x, ys in list(undecided.items())[:limit]:
            print(f"  CANDIDATE {x} with one of: {', '.join(ys[:6])}")
    if alone:
        names = ", ".join(e["n"] for e in alone[:limit]) + (f", ... {len(alone) - limit} more" if len(alone) > limit else "")
        print(f"## Not paired and in no group: {len(alone)} of {len(elems)} devices")
        print(f"  {names}")
        print("  That means: single-ended, a tail or bias device, or a partner that this search did not reach. It does not mean "
              "'needs no matching'.")
    if skipped:
        print(f"NOTE: {skipped} net pair(s) carry too many devices to pair one by one; they were left out.")
    inside = sum(1 for e in elems if e["kind"][0] == "X" and e["kind"][1] in kinds.subs)
    if inside and not a.flatten:
        print(f"NOTE: {inside} device(s) at this level are cells; they were compared as units, by their pins. "
              + ("No pair was found at this level: run" if not sym_pairs else "Run")
              + " again with --flatten to pair the transistors inside them.")
    print("Connectivity only: this is evidence, not the constraint list. A pair comes from wiring and equal size; decide what must "
          "match from the function of the circuit (offset, gain error, ratio accuracy) and add what the search cannot see.")


def _canon_graph(subs: dict, sub_name: str, kinds: Kinds):
    ports, leaves = _flatten_subckt(subs, sub_name, kinds)
    mos, passives, _ = _merge_parallel(leaves, kinds)
    devs = []
    for m in mos:
        d, g, s, b = m["nodes"]
        # Canonicalize MOS: gate & bulk are distinct; drain & source are interchangeable in symmetric bulk MOS
        sig = ("MOS", m["m"], m["p"].get("l", ""), f"{m['w_sum']:.5e}", f"{m['units']:.6g}")
        devs.append((sig, (("G", g), ("B", b), ("SD", d), ("SD", s))))
    for p in passives:
        if len(p["nodes"]) >= 2:
            # Passive 2-terminal (first two terminals are the main body, optional 3rd is substrate)
            par = tuple((k, f"{_val_num(v):.5e}" if _val_num(v) is not None else v) for k, v in sorted(p["p"].items()))
            terms = [("T", p["nodes"][0]), ("T", p["nodes"][1])]
            if len(p["nodes"]) >= 3:
                terms.append(("SUB", p["nodes"][2]))
            devs.append((("PAS", p["m"], par), tuple(terms)))
    return set(ports), devs


def _wl_net_hashes(ports: set[str], devs: list, rounds: int = 6):
    nets = {nd for _, terms in devs for _, nd in terms} | set(ports)
    colors = {}
    for nd in nets:
        if nd in ports:
            colors[nd] = f"PORT:{nd}"
        elif re.match(SUPPLY, nd):
            colors[nd] = f"SUP:{nd.lower()}"
        else:
            colors[nd] = "INT"
    for _ in range(rounds):
        dev_c = []
        for sig, terms in devs:
            tc = sorted((role, colors[nd]) for role, nd in terms)
            h = hashlib.sha1(repr((sig, tc)).encode("utf-8")).hexdigest()[:16]
            dev_c.append(h)
        nxt = {}
        for nd in nets:
            inc = sorted(
                (role, dev_c[idx])
                for idx, (_, terms) in enumerate(devs)
                for role, tnd in terms if tnd == nd
            )
            nxt[nd] = hashlib.sha1(repr((colors[nd], inc)).encode("utf-8")).hexdigest()[:16]
        colors = nxt
    dev_multiset = collections.Counter()
    for sig, terms in devs:
        tc = tuple(sorted((role, colors[nd]) for role, nd in terms))
        dev_multiset[(sig, tc)] += 1
    return colors, dev_multiset


def cmd_equiv(subs1, a, kinds):
    subs2 = parse(a.netlist2) if a.netlist2 != a.netlist else subs1
    kinds2 = Kinds(a, subs2)
    p1, d1 = _canon_graph(subs1, a.subckt1, kinds)
    p2, d2 = _canon_graph(subs2, a.subckt2, kinds2)
    print(f"=== LVS / Hierarchical Equivalence Check: {a.subckt1} vs {a.subckt2}")
    print(f"  {a.subckt1}: {len(p1)} ports, {len(d1)} merged live devices")
    print(f"  {a.subckt2}: {len(p2)} ports, {len(d2)} merged live devices")
    diffs = []
    if p1 != p2:
        diffs.append(f"Port mismatch: only in 1={sorted(p1 - p2)}, only in 2={sorted(p2 - p1)}")
    sig1 = collections.Counter(sig for sig, _ in d1)
    sig2 = collections.Counter(sig for sig, _ in d2)
    if sig1 != sig2:
        for k in sorted(set(sig1) | set(sig2)):
            if sig1[k] != sig2[k]:
                diffs.append(f"Device count/size mismatch for {k[1]} ({k[2:]}): {sig1[k]} vs {sig2[k]}")
    _, m1 = _wl_net_hashes(p1, d1)
    _, m2 = _wl_net_hashes(p2, d2)
    if not diffs and m1 != m2:
        diffs.append("Connectivity graph mismatch: devices have identical counts/sizes, but terminal-to-net topology differs")
    if diffs:
        print("Verdict: MISMATCH")
        for msg in diffs[:10]:
            print("  - " + msg)
        sys.exit(1)
    print("Verdict: EQUIVALENT (ports, merged primitive sizes and Weisfeiler-Lehman terminal-net topology match)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--nmos", default=NMOS, help="regex for NMOS master names (default: nmos*, nch*, nfet* or *nmos*)")
    common.add_argument("--pmos", default=PMOS, help="regex for PMOS master names (default: pmos*, pch*, pfet* or *pmos*)")
    common.add_argument("--supply", default=SUPPLY, help="regex for supply and ground net names")
    common.add_argument("--width", type=int, default=220, help="maximum printed line width")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", parents=[common])
    p.add_argument("netlist")
    p.add_argument("--grep", help="only subcircuits whose name matches this regex")
    p = sub.add_parser("tree", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--depth", type=int, default=3)
    p = sub.add_parser("show", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt", nargs="+")
    p.add_argument("--dummies", action="store_true", help="also print dummy devices")
    p = sub.add_parser("nets", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--net", help="print every terminal on this one net")
    p.add_argument("--min", type=int, default=3, help="hide nets with fewer terminals")
    p = sub.add_parser("find", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--limit", type=int, default=12, help="lines printed per structure kind")
    p.add_argument("--no-degenerated", dest="degenerated", action="store_false",
                   help="skip the slower search for source-degenerated pairs")
    p = sub.add_parser("count", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--master", required=True, help="unit-cell master name")
    p = sub.add_parser("roles", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--flatten", action="store_true", help="recursively flatten child subcircuits before recognition")
    p.add_argument("--limit", type=int, default=16)
    p = sub.add_parser("constraints", parents=[common])
    p.add_argument("netlist")
    p.add_argument("subckt")
    p.add_argument("--flatten", action="store_true")
    p.add_argument("--limit", type=int, default=40, help="lines printed per section")
    p = sub.add_parser("equiv", parents=[common])
    p.add_argument("netlist", help="first Spectre netlist")
    p.add_argument("subckt1", help="subcircuit name in first netlist")
    p.add_argument("netlist2", help="second Spectre netlist (may be the same file)")
    p.add_argument("subckt2", help="subcircuit name in second netlist")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        subs = parse(a.netlist)
    except OSError as exc:
        sys.exit(f"ERROR: cannot read {a.netlist}: {exc}")
    if not subs:
        sys.exit("ERROR: no subckt and no instance found. This tool reads Spectre syntax: `name (nodes) master params`.")
    {"list": cmd_list, "tree": cmd_tree, "show": cmd_show, "nets": cmd_nets, "find": cmd_find,
     "count": cmd_count, "roles": cmd_roles, "constraints": cmd_constraints, "equiv": cmd_equiv}[a.cmd](subs, a, Kinds(a, subs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
