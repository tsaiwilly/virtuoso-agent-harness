#!/usr/bin/env python3
"""Offline publication-grade schematic geometry auditor & obstacle-avoiding orthogonal router.

Standard library only (no Virtuoso connection required). The router uses
segment, bend, crossing & buffer penalties; the audit covers symmetry/rail/flow checks and
schematic drafting standards (staggered 3-way T-junctions, no 4-way dot junctions, no body-piercing wires).

Subcommands:
  audit  check a schematic readback / layout JSON for overlaps, symmetry, grid snap, rail/flow order,
         body-piercing wires, collinear overlaps and forbidden 4-way junctions
  route  compute collision-free orthogonal wire polylines around symbol bounding boxes on the Virtuoso snap grid

Usage:
  python schematic_layout_check.py audit layout.json --pairs M1:M2,M3:M4
  python schematic_layout_check.py route route_req.json --out routes.json
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
from pathlib import Path

MIRROR_OK = {frozenset({"R0", "MY"}), frozenset({"R180", "MX"}), frozenset({"R90", "MXR90"}), frozenset({"R270", "MYR90"})}


def _norm_bbox(b) -> tuple[float, float, float, float] | None:
    if not b:
        return None
    if len(b) == 2 and isinstance(b[0], (list, tuple)):
        x0, y0 = float(b[0][0]), float(b[0][1])
        x1, y1 = float(b[1][0]), float(b[1][1])
    elif len(b) == 4:
        x0, y0, x1, y1 = (float(v) for v in b)
    else:
        return None
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _on_grid(val: float, grid: float, tol: float = 1e-5) -> bool:
    if grid <= 0:
        return True
    q = round(val / grid) * grid
    return abs(val - q) <= tol


def _boxes_gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    dx = max(0.0, max(a[0] - b[2], b[0] - a[2]))
    dy = max(0.0, max(a[1] - b[3], b[1] - a[3]))
    if dx == 0.0 and dy == 0.0:
        # Negative = overlap penetration depth
        ox = min(a[2], b[2]) - max(a[0], b[0])
        oy = min(a[3], b[3]) - max(a[1], b[1])
        return -min(ox, oy)
    return math.hypot(dx, dy)


def _seg_pierces_box(p0: tuple[float, float], p1: tuple[float, float],
                     box: tuple[float, float, float, float], inset: float = 0.06) -> bool:
    """True if segment p0->p1 passes strictly through the interior of box (shrunk by inset for pin stubs)."""
    x0, y0, x1, y1 = box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset
    if x1 <= x0 or y1 <= y0:
        return False
    sx0, sy0 = p0
    sx1, sy1 = p1
    if abs(sy0 - sy1) < 1e-6:  # horizontal
        y = sy0
        if y0 < y < y1:
            lo, hi = min(sx0, sx1), max(sx0, sx1)
            return max(lo, x0) < min(hi, x1) - 1e-6
    elif abs(sx0 - sx1) < 1e-6:  # vertical
        x = sx0
        if x0 < x < x1:
            lo, hi = min(sy0, sy1), max(sy0, sy1)
            return max(lo, y0) < min(hi, y1) - 1e-6
    return False


def _extract_segments(wires_raw):
    segs = []
    for idx, w in enumerate(wires_raw or []):
        pts = w.get("points") if isinstance(w, dict) else w
        net = w.get("net", f"wire_{idx}") if isinstance(w, dict) else f"wire_{idx}"
        if not pts or len(pts) < 2:
            continue
        pts_t = [(float(p[0]), float(p[1])) for p in pts]
        for i in range(len(pts_t) - 1):
            if pts_t[i] != pts_t[i + 1]:
                segs.append((net, pts_t[i], pts_t[i + 1]))
    return segs


def audit_layout(data: dict, *, pairs: list[tuple[str, str]] = (), grid: float = 0.03125,
                 min_gap: float = 0.125, allow_diagonal: bool = False,
                 check_annotations: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    insts = {}
    for raw in data.get("instances") or []:
        if (raw.get("lib"), raw.get("cell")) == ("basic", "noConn") or str(raw.get("cell", "")).lower() == "noconn":
            continue  # tiny Cadence pin-termination X marker; carries no electrical body or cdsParam text
        nm = raw["name"]
        xy = tuple(float(v) for v in raw["xy"]) if "xy" in raw and raw["xy"] is not None else None
        bb = _norm_bbox(raw.get("bBox") or raw.get("bbox"))
        if bb is None and xy is not None:
            bb = (xy[0] - 0.25, xy[1] - 0.25, xy[0] + 0.25, xy[1] + 0.25)
        has_cdf_params = bool(raw["params"]) if "params" in raw else True
        insts[nm] = {
            "name": nm,
            "xy": xy,
            "orient": raw.get("orient", "R0"),
            "bbox": bb,
            "cell": str(raw.get("cell", "")),
            "has_cdf_params": has_cdf_params,
        }

    # 1. Grid snap & instance overlaps
    names = list(insts)
    for i, n1 in enumerate(names):
        a = insts[n1]
        if a["xy"] and not (_on_grid(a["xy"][0], grid) and _on_grid(a["xy"][1], grid)):
            warnings.append(f"Off-grid instance {n1} at {a['xy']} (grid={grid:g})")
        for n2 in names[i + 1:]:
            b = insts[n2]
            if a["bbox"] and b["bbox"]:
                g = _boxes_gap(a["bbox"], b["bbox"])
                if g < 0:
                    errors.append(f"Overlapping instances {n1} and {n2} (overlap {-g:.3g})")
                elif g < min_gap - 1e-6:
                    warnings.append(f"Tight spacing between {n1} and {n2}: {g:.3g} < {min_gap:g}")

    # 2. Symmetry audit on declared matched pairs
    axes = []
    for left, right in pairs:
        if left not in insts or right not in insts:
            errors.append(f"Declared symmetric pair ({left}, {right}) missing from schematic")
            continue
        a, b = insts[left], insts[right]
        if not (a["xy"] and b["xy"]):
            warnings.append(f"Pair ({left}, {right}) lacks xy coordinates for symmetry check")
            continue
        if abs(a["xy"][1] - b["xy"][1]) > 1e-4:
            errors.append(f"Asymmetric Y in pair ({left}, {right}): y={a['xy'][1]:g} vs {b['xy'][1]:g}")
        if a["xy"][0] >= b["xy"][0]:
            warnings.append(f"Pair ({left}, {right}) left/right swapped: x={a['xy'][0]:g} >= {b['xy'][0]:g}")
        if frozenset({a["orient"], b["orient"]}) not in MIRROR_OK:
            warnings.append(f"Pair ({left}, {right}) orientations ({a['orient']}, {b['orient']}) are not mirror-symmetric (e.g. R0/MY)")
        axes.append((f"{left}:{right}", 0.5 * (a["xy"][0] + b["xy"][0])))
    if len(axes) >= 2:
        x0 = axes[0][1]
        for lbl, xc in axes[1:]:
            if abs(xc - x0) > 1e-3:
                warnings.append(f"Symmetry axis drift: {lbl} center x={xc:g} != {axes[0][0]} center x={x0:g}")

    # 3. Rail vertical hierarchy (PMOS above NMOS; VDD top, VSS bottom)
    pmos_y = [v["xy"][1] for v in insts.values() if v["xy"] and any(k in v["cell"].lower() for k in ("pch", "pmos", "pfet"))]
    nmos_y = [v["xy"][1] for v in insts.values() if v["xy"] and any(k in v["cell"].lower() for k in ("nch", "nmos", "nfet"))]
    if pmos_y and nmos_y and min(pmos_y) < max(nmos_y) - 1e-4:
        warnings.append(f"Vertical polarity inversion: some PMOS (min y={min(pmos_y):g}) placed below NMOS (max y={max(nmos_y):g})")

    pins_raw = data.get("pins") or {}
    pin_list = (
        [{"name": k, **(v if isinstance(v, dict) else {})} for k, v in pins_raw.items()]
        if isinstance(pins_raw, dict) else list(pins_raw)
    )
    in_x = [float(p["xy"][0]) for p in pin_list if p.get("xy") and p.get("direction") == "input"
            and not any(r in p["name"].lower() for r in ("vdd", "vss", "gnd"))]
    out_x = [float(p["xy"][0]) for p in pin_list if p.get("xy") and p.get("direction") == "output"]
    if in_x and out_x and min(in_x) >= max(out_x):
        warnings.append(f"Right-to-left signal flow: input pin x={min(in_x):g} is right of output pin x={max(out_x):g}")

    # 4. Wire geometry: orthogonality, body piercing, collinear overlaps & forbidden 4-way junctions
    segs = _extract_segments(data.get("wires"))
    crossings = 0
    degree_at_pt: dict[tuple[float, float], int] = {}
    for idx, (net1, p0, p1) in enumerate(segs):
        for p in (p0, p1):
            if not (_on_grid(p[0], grid) and _on_grid(p[1], grid)):
                warnings.append(f"Off-grid wire vertex {p} on {net1}")
        horiz1 = abs(p0[1] - p1[1]) < 1e-6
        vert1 = abs(p0[0] - p1[0]) < 1e-6
        if not (horiz1 or vert1) and not allow_diagonal:
            errors.append(f"Non-orthogonal wire segment on {net1}: {p0} -> {p1}")
            continue
        for p in (p0, p1):
            key = (round(p[0], 5), round(p[1], 5))
            degree_at_pt[key] = degree_at_pt.get(key, 0) + 1
        for ins in insts.values():
            if ins["bbox"] and _seg_pierces_box(p0, p1, ins["bbox"]):
                errors.append(f"Wire {net1} ({p0}->{p1}) pierces through instance body {ins['name']}")
        for net2, q0, q1 in segs[idx + 1:]:
            horiz2 = abs(q0[1] - q1[1]) < 1e-6
            vert2 = abs(q0[0] - q1[0]) < 1e-6
            if horiz1 and horiz2 and abs(p0[1] - q0[1]) < 1e-6:
                lo = max(min(p0[0], p1[0]), min(q0[0], q1[0]))
                hi = min(max(p0[0], p1[0]), max(q0[0], q1[0]))
                if hi - lo > 1e-5:
                    errors.append(f"Collinear overlapping horizontal wires ({net1}, {net2}) at y={p0[1]:g}, x=[{lo:g},{hi:g}]")
            elif vert1 and vert2 and abs(p0[0] - q0[0]) < 1e-6:
                lo = max(min(p0[1], p1[1]), min(q0[1], q1[1]))
                hi = min(max(p0[1], p1[1]), max(q0[1], q1[1]))
                if hi - lo > 1e-5:
                    errors.append(f"Collinear overlapping vertical wires ({net1}, {net2}) at x={p0[0]:g}, y=[{lo:g},{hi:g}]")
            elif (horiz1 and vert2) or (vert1 and horiz2):
                hp0, hp1 = (p0, p1) if horiz1 else (q0, q1)
                vp0, vp1 = (q0, q1) if horiz1 else (p0, p1)
                hx0, hx1, hy = min(hp0[0], hp1[0]), max(hp0[0], hp1[0]), hp0[1]
                vy0, vy1, vx = min(vp0[1], vp1[1]), max(vp0[1], vp1[1]), vp0[0]
                in_h = hx0 + 1e-5 < vx < hx1 - 1e-5
                in_v = vy0 + 1e-5 < hy < vy1 - 1e-5
                on_h = hx0 - 1e-5 <= vx <= hx1 + 1e-5
                on_v = vy0 - 1e-5 <= hy <= vy1 + 1e-5
                if in_h and in_v:
                    if net1 == net2:
                        errors.append(f"Forbidden 4-way self-junction on {net1} at ({vx:g}, {hy:g}) -> stagger into two 3-way T-junctions")
                    else:
                        crossings += 1
                elif (in_h and on_v) or (on_h and in_v):
                    # T-intersection: valid only if same net; if distinct explicit nets, that's an unintended short!
                    if net1 != net2 and not (net1.startswith("wire_") or net2.startswith("wire_")):
                        errors.append(f"Unintended T-short between {net1} and {net2} at ({vx:g}, {hy:g})")

    for pt, deg in degree_at_pt.items():
        if deg >= 4:
            errors.append(f"Forbidden 4-way endpoint junction at {pt} (degree={deg}) -> split into staggered 3-way T-junctions")
    if crossings > 6:
        warnings.append(f"High wire crossover count ({crossings}) -> consider mirroring/re-ordering channels")

    # 5. Label collisions
    lbls = []
    for lb in data.get("labels") or []:
        bb = _norm_bbox(lb.get("bBox") or lb.get("bbox"))
        if bb is None and lb.get("xy"):
            x, y = float(lb["xy"][0]), float(lb["xy"][1])
            w = max(0.125, 0.06 * len(str(lb.get("text", ""))))
            bb = (x, y - 0.05, x + w, y + 0.05)
        if bb:
            lbls.append((str(lb.get("text", "")), bb))
    for i, (t1, b1) in enumerate(lbls):
        for t2, b2 in lbls[i + 1:]:
            if _boxes_gap(b1, b2) < -1e-4:
                warnings.append(f"Overlapping labels {t1!r} and {t2!r}")

    # 6. Optional cdsParam() PDK annotation-halo & bulk-label collision check
    if check_annotations:
        halos = []
        for nm, ins in insts.items():
            if not ins["bbox"] or not ins.get("has_cdf_params", True):
                continue
            x0, y0, x1, y1 = ins["bbox"]
            ori = str(ins["orient"]).upper()
            cell_lc = ins["cell"].lower()
            is_passive = any(k in cell_lc for k in ("mom", "mim", "cap", "res", "poly"))
            y_drop = 0.50 if is_passive else 0.35
            # Virtuoso PDK symbols place multi-line cdsParam() text (~0.95 wide x 0.70 tall) on the bulk/right side (R0)
            # and mirror it to the left in MY -> bulk-facing (R0 left, MY right) pairs project BOTH halos inward (need dx >= 2.75)!
            if ori in ("R90", "R270"):
                halo = (x0, y0 - 0.15, x1 + 0.45, y1 + 0.70)
            elif ori == "MY":
                halo = (x0 - 0.95, y0 - y_drop, x1, y1 + 0.15)
            else:
                halo = (x0, y0 - y_drop, x1 + 0.95, y1 + 0.15)
            halos.append((nm, halo))
        for i, (n1, h1) in enumerate(halos):
            for n2, h2 in halos[i + 1:]:
                if _boxes_gap(h1, h2) < -0.05:
                    warnings.append(
                        f"cdsParam() annotation halo overlap between {n1} and {n2} -> "
                        "widen pitch (bulk-facing R0/MY pairs need dx >= 2.75..3.25; vertical passive rows need dy >= 1.1)"
                    )
        for txt_lb, lb_box in lbls:
            for nm, h_box in halos:
                if _boxes_gap(lb_box, h_box) < -0.02:
                    warnings.append(
                        f"Label {txt_lb!r} overlaps cdsParam() annotation halo of {nm} -> "
                        "wire bulk/rail directly instead of short bulk label stub, or offset label outside halo"
                    )

    # 7. Connectivity graph check: catch floating parallel pass-gate / transmission-gate ends that Virtuoso schCheck misses!
    # (Virtuoso schCheck treats MOS S/D as bidirectional inputOutput, so MP_TG.S wired ONLY to MN_TG.S with no driver emits 0 warnings!)
    pin_names_set = {str(p.get("name", "")) for p in pin_list if p.get("name")}
    net_terms: dict[str, list[tuple[str, str, dict]]] = {}
    for raw in data.get("instances") or []:
        tmap = raw.get("terms")
        if not isinstance(tmap, dict):
            continue
        for tname, nname in tmap.items():
            if nname:
                net_terms.setdefault(str(nname), []).append((raw["name"], str(tname), raw))

    def _is_mos(raw_i: dict) -> bool:
        ts = set((raw_i.get("terms") or {}).keys())
        return {"D", "G", "S"} <= ts

    for nname, conn in net_terms.items():
        if nname in pin_names_set or any(k in nname.lower() for k in ("vdd", "vss", "gnd", "sub")):
            continue
        if len(conn) >= 2 and all(_is_mos(r_i) and tm in ("S", "D") for _, tm, r_i in conn):
            other_ch_nets = set()
            for _, tm, r_i in conn:
                opp = "D" if tm == "S" else "S"
                opp_net = (r_i.get("terms") or {}).get(opp)
                if opp_net:
                    other_ch_nets.append(opp_net) if isinstance(other_ch_nets, list) else other_ch_nets.add(str(opp_net))
            # In a valid series stack (e.g. NAND2 / cascode), the opposite S/D ends go to >=2 distinct nets;
            # if ALL connected MOS devices share <=1 opposite channel net, this end of a parallel TG/finger group is undriven!
            if len(other_ch_nets) <= 1:
                inst_str = ", ".join(f"{inm}.{tm}" for inm, tm, _ in conn)
                errors.append(
                    f"Undriven parallel MOS/transmission-gate island on net {nname!r} ({inst_str}) -> "
                    "Virtuoso schCheck misses 2-MOS S/D islands; wire this TG terminal to its driving signal!"
                )

    return errors, warnings


def _simplify_poly(pts: list[tuple[float, float]]) -> list[list[float]]:
    if len(pts) <= 2:
        return [[round(x, 6), round(y, 6)] for x, y in pts]
    out = [pts[0]]
    for prev, cur, nxt in zip(pts, pts[1:], pts[2:]):
        same_x = abs(prev[0] - cur[0]) < 1e-7 and abs(cur[0] - nxt[0]) < 1e-7
        same_y = abs(prev[1] - cur[1]) < 1e-7 and abs(cur[1] - nxt[1]) < 1e-7
        if not (same_x or same_y):
            out.append(cur)
    out.append(pts[-1])
    return [[round(x, 6), round(y, 6)] for x, y in out]


def route_orthogonal(spec: dict) -> dict:
    """Obstacle-avoiding orthogonal grid A* router (bend / crossing / proximity penalty model)."""
    grid = float(spec.get("grid", 0.125))
    buf = float(spec.get("buffer", grid))
    bend_pen = float(spec.get("bend_penalty", 3.0 * grid))
    cross_pen = float(spec.get("crossing_penalty", 8.0 * grid))
    obstacles = [_norm_bbox(o["bbox"]) for o in spec.get("obstacles", []) if o.get("bbox")]
    nets = spec.get("nets", [])

    def to_g(pt) -> tuple[int, int]:
        return (int(round(float(pt[0]) / grid)), int(round(float(pt[1]) / grid)))

    def to_xy(gp: tuple[int, int]) -> tuple[float, float]:
        return (gp[0] * grid, gp[1] * grid)

    all_x = [b[0] for b in obstacles] + [b[2] for b in obstacles] + [float(n["from"][0]) for n in nets] + [float(n["to"][0]) for n in nets]
    all_y = [b[1] for b in obstacles] + [b[3] for b in obstacles] + [float(n["from"][1]) for n in nets] + [float(n["to"][1]) for n in nets]
    margin_g = int(spec.get("margin_steps", 8))
    gx_min, gx_max = int(math.floor(min(all_x) / grid)) - margin_g, int(math.ceil(max(all_x) / grid)) + margin_g
    gy_min, gy_max = int(math.floor(min(all_y) / grid)) - margin_g, int(math.ceil(max(all_y) / grid)) + margin_g

    def blocked(gp: tuple[int, int], start: tuple[int, int], goal: tuple[int, int]) -> bool:
        if gp in (start, goal):
            return False
        x, y = to_xy(gp)
        for bx0, by0, bx1, by1 in obstacles:
            # Allow the immediate 1-step terminal stub exiting start/goal if start/goal sits on that obstacle's boundary
            sx, sy = to_xy(start)
            gx_, gy_ = to_xy(goal)
            on_start_box = (bx0 - 1e-6 <= sx <= bx1 + 1e-6) and (by0 - 1e-6 <= sy <= by1 + 1e-6)
            on_goal_box = (bx0 - 1e-6 <= gx_ <= bx1 + 1e-6) and (by0 - 1e-6 <= gy_ <= by1 + 1e-6)
            pad = 1e-6 if (on_start_box and abs(gp[0]-start[0])+abs(gp[1]-start[1]) <= 1) or (on_goal_box and abs(gp[0]-goal[0])+abs(gp[1]-goal[1]) <= 1) else buf - 1e-6
            if (bx0 - pad) < x < (bx1 + pad) and (by0 - pad) < y < (by1 + pad):
                return True
        return False

    used_edges: dict[tuple[tuple[int, int], tuple[int, int]], str] = {}
    used_nodes: dict[tuple[int, int], set[str]] = {}
    routed = []
    dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))

    for req in nets:
        name = req["name"]
        s, t = to_g(req["from"]), to_g(req["to"])
        pq = [(abs(s[0] - t[0]) * grid + abs(s[1] - t[1]) * grid, 0.0, s[0], s[1], -1)]
        best: dict[tuple[int, int, int], float] = {}
        parent: dict[tuple[int, int, int], tuple[int, int, int] | None] = {(s[0], s[1], -1): None}
        goal_state = None

        while pq:
            _, cost, x, y, d_prev = heapq.heappop(pq)
            state = (x, y, d_prev)
            if cost > best.get(state, math.inf):
                continue
            if (x, y) == t:
                goal_state = state
                break
            for d_idx, (dx, dy) in enumerate(dirs):
                nx, ny = x + dx, y + dy
                if not (gx_min <= nx <= gx_max and gy_min <= ny <= gy_max):
                    continue
                if blocked((nx, ny), s, t):
                    continue
                ekey = tuple(sorted(((x, y), (nx, ny))))
                owner = used_edges.get(ekey)
                if owner is not None and owner != name:
                    continue  # Never share a collinear grid edge with a different net!
                # Prevent foreign net touching at a bend/endpoint; allow perpendicular straight-through crossover only
                occupants = used_nodes.get((nx, ny), set()) - {name}
                step_cost = grid
                if d_prev != -1 and d_prev != d_idx:
                    if occupants:
                        continue
                    step_cost += bend_pen
                if occupants:
                    if (nx, ny) == t:
                        continue
                    step_cost += cross_pen
                ncost = cost + step_cost
                nstate = (nx, ny, d_idx)
                if ncost < best.get(nstate, math.inf):
                    best[nstate] = ncost
                    parent[nstate] = state
                    h = (abs(nx - t[0]) + abs(ny - t[1])) * grid
                    heapq.heappush(pq, (ncost + h, ncost, nx, ny, d_idx))

        if goal_state is None:
            raise ValueError(f"No collision-free orthogonal route found for net {name!r} ({req['from']} -> {req['to']})")
        chain_g = []
        cur = goal_state
        while cur is not None:
            chain_g.append((cur[0], cur[1]))
            cur = parent[cur]
        chain_g.reverse()
        for a_pt, b_pt in zip(chain_g, chain_g[1:]):
            used_edges[tuple(sorted((a_pt, b_pt)))] = name
        for pt in chain_g:
            used_nodes.setdefault(pt, set()).add(name)
        poly = _simplify_poly([to_xy(p) for p in chain_g])
        routed.append({"net": name, "points": poly, "bends": max(0, len(poly) - 2)})

    return {"grid": grid, "routes": routed}


def cmd_audit(a) -> int:
    data = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
    pairs = []
    if a.pairs:
        for tok in a.pairs.split(","):
            if ":" not in tok:
                sys.exit(f"ERROR: --pairs needs LEFT:RIGHT, got {tok!r}")
            l, r = tok.split(":", 1)
            pairs.append((l.strip(), r.strip()))
    errors, warnings = audit_layout(data, pairs=pairs, grid=a.grid, min_gap=a.min_gap,
                                    allow_diagonal=a.allow_diagonal, check_annotations=a.check_annotations)
    print(f"=== Schematic Layout Audit: {a.file} ({len(errors)} errors, {len(warnings)} warnings)")
    for e in errors:
        print("  ERROR: " + e)
    for w in warnings:
        print("  WARN:  " + w)
    if not errors and not warnings:
        print("  CLEAN: grid-snapped, symmetric, orthogonal, no body-piercing wires and no 4-way junctions.")
    return 1 if errors or (a.strict and warnings) else 0


def cmd_route(a) -> int:
    spec = json.loads(Path(a.file).read_text(encoding="utf-8-sig"))
    res = route_orthogonal(spec)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"=== Orthogonal Obstacle-Avoiding Router (grid={res['grid']:g}, {len(res['routes'])} nets routed)")
    for r in res["routes"]:
        pts = " -> ".join(f"({p[0]:g},{p[1]:g})" for p in r["points"])
        print(f"  {r['net']} ({r['bends']} bends): {pts}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("audit", help="audit schematic readback/layout JSON for overlaps, symmetry & wire errors")
    s.add_argument("file")
    s.add_argument("--pairs", help="comma list of matched pairs LEFT:RIGHT, e.g. M1:M2,M3:M4")
    s.add_argument("--grid", type=float, default=0.03125)
    s.add_argument("--min-gap", type=float, default=0.125)
    s.add_argument("--allow-diagonal", action="store_true")
    s.add_argument("--check-annotations", action="store_true",
                   help="also check PDK cdsParam() multi-line text halos for visual overlap")
    s.add_argument("--strict", action="store_true", help="also fail on warnings")
    s.set_defaults(fn=cmd_audit)

    s = sub.add_parser("route", help="compute collision-free orthogonal wire routes around symbol bboxes")
    s.add_argument("file")
    s.add_argument("--out", help="write routed JSON to file")
    s.set_defaults(fn=cmd_route)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
