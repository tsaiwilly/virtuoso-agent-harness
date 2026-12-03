#!/usr/bin/env python3
"""Spec check and revision comparison. Standard library only.

  check    one result set vs spec -> Markdown table: margin, PASS/FAIL/INVALID/NOT RUN,
           THIN (margin below target) and OVER (margin far above target = wasted power/area)
  compare  several result sets (revisions) vs the same spec -> feasibility, worst-case values,
           Pareto dominance on objectives, and which revisions survive
  sens     baseline + one result set per perturbed knob (e.g. each device W +20 %) -> sensitivity matrix,
           which knob fixes the failing metric with the least damage, or which knob saves power/area
  morris   Morris global elementary-effects screening: generate trajectory plan or analyze mu, mu*, sigma
  yield    statistical Monte Carlo signoff: Cpk, sample-size 3-sigma CI, Clopper-Pearson failure bound, bimodality check
  pred     signed prediction-error audit (measured - predicted): flags model/bench gaps and physical root causes
  space    search-space boundary-clustering, dead-knob pruning & pre-to-post-PEX guardband audit

Spec file (JSON):
{
  "cell": "ota5t",
  "conditions": ["tt_27", "ss_125", "ff_m40"],          # every metric must be measured at all of these
  "default_target_margin": 0.10,                         # relative; 0.10 = 10 %
  "overdesign_factor": 3,                                # OVER if margin > factor * target
  "metrics": [
    {"name": "A0",   "unit": "dB",  "min": 40, "target_margin_abs": 3},
    {"name": "GBW",  "unit": "Hz",  "min": 50e6},
    {"name": "PM",   "unit": "deg", "min": 60, "target_margin_abs": 5},
    {"name": "Idd",  "unit": "A",   "max": 50e-6, "objective": "minimize"},
    {"name": "Area", "unit": "um2", "objective": "minimize"}           # objective only, no limit
  ]
}
Results file: CSV with columns metric,condition,value  (value may be INVALID or NOT RUN)
          or JSON {"A0": {"tt_27": 42.1, ...}, ...}  or  {"A0": 42.1} (single condition "nominal").
Usage:
  python spec_check.py check   --spec spec.json results.csv
  python spec_check.py compare --spec spec.json revA.csv revB.csv [--names A B]
  python spec_check.py sens    --spec spec.json --base base.csv --pert "M1_W+20%=m1w.csv" --pert "Itail+20%=it.csv"
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
import sys

_SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


def _parse_si(text: str) -> float:
    m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-zµ]*)\s*$", str(text))
    if not m:
        raise ValueError(f"cannot parse number {text!r}")
    v, suf = float(m.group(1)), m.group(2)
    if suf.lower().startswith("meg"):
        return v * 1e6
    return v * _SI[suf[0]] if suf and suf[0] in _SI else v

BAD = ("INVALID", "NOT RUN", "NOTRUN", "NAN", "ERROR", "")


def load_spec(path):
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    spec.setdefault("conditions", [])
    spec.setdefault("default_target_margin", 0.10)
    spec.setdefault("overdesign_factor", 3)
    for m in spec["metrics"]:
        if "min" in m and "max" in m:
            m.setdefault("kind", "window")
        elif "min" in m:
            m.setdefault("kind", "min")
        elif "max" in m:
            m.setdefault("kind", "max")
        else:
            m.setdefault("kind", "objective")
        if "objective" not in m:
            m["objective"] = {"min": "maximize", "max": "minimize"}.get(m["kind"])
    return spec


def load_results(path):
    res: dict[str, dict[str, str]] = {}
    if path.lower().endswith(".json"):
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        for k, v in raw.items():
            res[k] = {str(c): str(x) for c, x in v.items()} if isinstance(v, dict) else {"nominal": str(v)}
        return res
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
        res.setdefault(r["metric"], {})[r.get("condition") or "nominal"] = r.get("value", "")
    return res


def to_float(s):
    if s is None or str(s).strip().upper() in BAD:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def margin(m, v):
    """Return (abs_margin, rel_margin). Positive = passing."""
    cands = []
    if "min" in m:
        a = v - m["min"]
        cands.append((a, a / abs(m["min"]) if m["min"] else math.inf))
    if "max" in m:
        a = m["max"] - v
        cands.append((a, a / abs(m["max"]) if m["max"] else math.inf))
    return min(cands, key=lambda c: c[0]) if cands else (None, None)


def assess(m, raw, spec):
    v = to_float(raw)
    if raw is None:
        return dict(value=None, status="NOT RUN", note="", abs=None, rel=None)
    if v is None:
        st = "NOT RUN" if str(raw).strip().upper() in ("NOT RUN", "NOTRUN", "") else "INVALID"
        return dict(value=None, status=st, note="", abs=None, rel=None)
    if m["kind"] == "objective":
        return dict(value=v, status="INFO", note="", abs=None, rel=None)
    a, r = margin(m, v)
    status = "PASS" if a >= 0 else "FAIL"
    note = ""
    if status == "PASS":
        if "target_margin_abs" in m:
            tgt, have = m["target_margin_abs"], a
        else:
            tgt, have = m.get("target_margin", spec["default_target_margin"]), r
        if have < tgt:
            note = "THIN"
        elif m.get("overdesign_check", True) and tgt > 0 and have > spec["overdesign_factor"] * tgt:
            note = "OVER"
    return dict(value=v, status=status, note=note, abs=a, rel=r)


def fmt(v):
    if v is None:
        return "-"
    if v == 0:
        return "0"
    if abs(v) >= 1e4 or abs(v) < 1e-2:
        return f"{v:.4g}"
    return f"{v:.4g}"


def limit_str(m):
    parts = []
    if "min" in m:
        parts.append(f">= {fmt(m['min'])}")
    if "max" in m:
        parts.append(f"<= {fmt(m['max'])}")
    return " & ".join(parts) if parts else m.get("objective", "-")


def evaluate(spec, res):
    rows, worst = [], {}
    conds_all = list(spec["conditions"])
    for m in spec["metrics"]:
        got = res.get(m["name"], {})
        conds = conds_all or list(got) or ["nominal"]
        extra = [c for c in got if c not in conds]
        for c in conds + extra:
            a = assess(m, got.get(c), spec)
            rows.append((m, c, a))
        # worst case per metric
        vals = [(c, assess(m, got.get(c), spec)) for c in conds]
        statuses = [x["status"] for _, x in vals]
        if "FAIL" in statuses:
            st = "FAIL"
        elif "INVALID" in statuses:
            st = "INVALID"
        elif "NOT RUN" in statuses:
            st = "NOT RUN"
        elif m["kind"] == "objective":
            st = "INFO"
        else:
            st = "PASS"
        numeric = [(c, x) for c, x in vals if x["value"] is not None]
        if numeric:
            if m["kind"] in ("min", "max", "window"):
                wc, wx = min(numeric, key=lambda t: t[1]["abs"])
            elif m["objective"] == "minimize":
                wc, wx = max(numeric, key=lambda t: t[1]["value"])
            else:
                wc, wx = min(numeric, key=lambda t: t[1]["value"])
            worst[m["name"]] = dict(status=st, value=wx["value"], cond=wc, abs=wx["abs"], rel=wx["rel"], note=wx["note"])
        else:
            worst[m["name"]] = dict(status=st, value=None, cond="-", abs=None, rel=None, note="")
    return rows, worst


def verdict(worst):
    st = [w["status"] for w in worst.values()]
    if "FAIL" in st:
        return "FAIL"
    if "INVALID" in st or "NOT RUN" in st:
        return "INCOMPLETE"
    return "PASS"


def cmd_check(a):
    spec = load_spec(a.spec)
    res = load_results(a.results)
    rows, worst = evaluate(spec, res)
    print(f"## Spec check: {spec.get('cell', '')}  ({a.results})\n")
    print("| metric | condition | limit | measured | margin | margin % | status | note |")
    print("|---|---|---|---|---|---|---|---|")
    for m, c, x in rows:
        rel = f"{100 * x['rel']:.1f}" if x["rel"] is not None and math.isfinite(x["rel"]) else "-"
        unit = m.get("unit", "")
        print(f"| {m['name']} [{unit}] | {c} | {limit_str(m)} | {fmt(x['value'])} | {fmt(x['abs'])} | {rel} | {x['status']} | {x['note']} |")
    print("\n### Worst case per metric\n")
    print("| metric | worst condition | value | margin | status | note |")
    print("|---|---|---|---|---|---|")
    for name, w in worst.items():
        print(f"| {name} | {w['cond']} | {fmt(w['value'])} | {fmt(w['abs'])} | {w['status']} | {w['note']} |")
    v = verdict(worst)
    print(f"\n**Verdict: {v}**")
    fails = [n for n, w in worst.items() if w["status"] == "FAIL"]
    thin = [n for n, w in worst.items() if w["note"] == "THIN"]
    over = [n for n, w in worst.items() if w["note"] == "OVER"]
    missing = [n for n, w in worst.items() if w["status"] in ("NOT RUN", "INVALID")]
    if fails:
        print(f"- FAIL: {', '.join(fails)} -> diagnose the worst condition first (see block card debug table).")
    if missing:
        print(f"- NOT RUN / INVALID: {', '.join(missing)} -> fix the bench or run the missing conditions; not a design failure.")
    if thin:
        print(f"- THIN margin: {', '.join(thin)} -> passes, but below the target margin; strengthen before sign-off.")
    if over:
        print(f"- OVER-designed: {', '.join(over)} -> margin > {spec['overdesign_factor']}x target; "
              "trade it for lower power/area, then re-run all conditions.")
    if v == "PASS" and not thin and not over:
        print("- All metrics pass with target margin and no obvious over-design.")
    return 0 if v == "PASS" else 1


def cmd_compare(a):
    spec = load_spec(a.spec)
    names = [n for part in (a.names or []) for n in part.split(",") if n]
    results = list(a.results)
    if not results and names:
        # `--names A B revA.csv revB.csv`: the option took the files too. Split them by what exists on disk.
        results = [n for n in names if os.path.isfile(n)]
        names = [n for n in names if not os.path.isfile(n)]
    if not results:
        sys.exit("ERROR: give the result files, e.g. compare --spec spec.json revA.csv revB.csv --names A,B")
    names = names or [f"rev{i + 1}" for i in range(len(results))]
    if len(names) != len(results):
        sys.exit(f"ERROR: {len(names)} names for {len(results)} result files; write --names A,B with one name per file")
    table = {}
    for n, path in zip(names, results):
        _, worst = evaluate(spec, load_results(path))
        table[n] = worst
    metrics = [m for m in spec["metrics"]]
    print(f"## Revision comparison: {spec.get('cell', '')}  (worst case over conditions)\n")
    print("| metric | dir | " + " | ".join(names) + " |")
    print("|---|---|" + "---|" * len(names))
    for m in metrics:
        cells = []
        for n in names:
            w = table[n][m["name"]]
            tag = "" if w["status"] in ("PASS", "INFO") else f" ({w['status']})"
            cells.append(f"{fmt(w['value'])}{tag}")
        print(f"| {m['name']} [{m.get('unit', '')}] | {m.get('objective') or '-'} | " + " | ".join(cells) + " |")
    feasible = [n for n in names if verdict(table[n]) == "PASS"]
    print(f"\nFeasible (all limits PASS at all conditions): {', '.join(feasible) or 'NONE'}")
    if not feasible:
        print("No revision meets the contract: report the limiting metric/condition and propose a topology, bias or spec change.")
        return 1
    objs = [m for m in metrics if m.get("objective") in ("minimize", "maximize")]

    def better_or_equal(x, y, m):
        vx, vy = table[x][m["name"]]["value"], table[y][m["name"]]["value"]
        if vx is None or vy is None:
            return False
        return vx <= vy if m["objective"] == "minimize" else vx >= vy

    def strictly_better(x, y, m):
        vx, vy = table[x][m["name"]]["value"], table[y][m["name"]]["value"]
        if vx is None or vy is None:
            return False
        return vx < vy if m["objective"] == "minimize" else vx > vy

    dominated = {}
    for y in feasible:
        for x in feasible:
            if x != y and all(better_or_equal(x, y, m) for m in objs) and any(strictly_better(x, y, m) for m in objs):
                dominated[y] = x
                break
    survivors = [n for n in feasible if n not in dominated]
    for y, x in dominated.items():
        print(f"- {y} is dominated by {x} (no better on any objective) -> discard")
    print(f"Pareto survivors: {', '.join(survivors)}")
    if len(survivors) > 1:
        print("Survivors trade objectives against each other: show the table and decide by the user's stated priority "
              "(ask if no priority was given).")
    return 0


def required_margin(m, spec):
    if "target_margin_abs" in m:
        return m["target_margin_abs"]
    lim = m.get("min", m.get("max", 0)) or 0
    return m.get("target_margin", spec["default_target_margin"]) * abs(lim)


def cmd_sens(a):
    spec = load_spec(a.spec)
    _, base = evaluate(spec, load_results(a.base))
    knobs = []
    for item in a.pert:
        if "=" not in item:
            sys.exit(f'--pert needs "label=file.csv", got {item!r}')
        label, path = item.rsplit("=", 1)
        _, w = evaluate(spec, load_results(path))
        knobs.append((label, w))
    metrics = spec["metrics"]
    print(f"## Sensitivity matrix: {spec.get('cell', '')}  (worst case over conditions; one row per perturbed knob)\n")
    print("Cell = change of the metric value in %, then margin effect: (+) margin/objective better, (-) worse, (0) < 0.5 % change.\n")
    print("| knob | " + " | ".join(f"{m['name']}" for m in metrics) + " |")
    print("|---|" + "---|" * len(metrics))
    print("| baseline | " + " | ".join(f"{fmt(base[m['name']]['value'])} {base[m['name']]['status']}" for m in metrics) + " |")
    table = {}
    for label, w in knobs:
        cells, row = [], {}
        for m in metrics:
            b, x = base[m["name"]], w[m["name"]]
            if b["value"] is None or x["value"] is None:
                cells.append("n/a")
                row[m["name"]] = None
                continue
            dv = x["value"] - b["value"]
            pct = 100 * dv / abs(b["value"]) if b["value"] else math.inf
            if m["kind"] == "objective":
                good = -dv if m.get("objective") == "minimize" else dv
                dm = None
            else:
                dm = x["abs"] - b["abs"]
                good = dm
            sign = "0" if abs(pct) < 0.5 else ("+" if good > 0 else "-")
            cells.append(f"{pct:+.1f}% ({sign})")
            row[m["name"]] = dict(dv=dv, dm=dm, good=good)
        table[label] = row
        print(f"| {label} | " + " | ".join(cells) + " |")

    limited = [m for m in metrics if m["kind"] != "objective" and base[m["name"]]["abs"] is not None]
    need = {m["name"]: required_margin(m, spec) - base[m["name"]]["abs"] for m in limited}
    if a.target:
        targets = [a.target]
    else:
        fails = sorted((n for n in need if base[n]["status"] == "FAIL"), key=lambda n: base[n]["abs"])
        thin = [n for n in need if base[n]["note"] == "THIN"]
        targets = fails[:1] or thin[:1]
    if targets:
        t = targets[0]
        print(f"\n### Which knob fixes {t}  (margin now {fmt(base[t]['abs'])}, target margin {fmt(need[t] + base[t]['abs'])})\n")
        print("| knob | steps needed (x this perturbation) | predicted side effects after that change |")
        print("|---|---|---|")
        ranked = []
        for label, row in table.items():
            r = row.get(t)
            if not r or not r["dm"]:
                continue
            k = need[t] / r["dm"]
            broken, squeezed = [], []
            for m in limited:
                n = m["name"]
                if n == t or not row.get(n) or row[n]["dm"] is None:
                    continue
                after = base[n]["abs"] + k * row[n]["dm"]
                if after < 0 <= base[n]["abs"]:
                    broken.append(n)
                elif after < required_margin(m, spec) <= base[n]["abs"]:
                    squeezed.append(n)
            cost = []
            for m in metrics:
                if m["kind"] == "objective" and row.get(m["name"]):
                    cost.append(f"{m['name']} {100 * k * row[m['name']]['dv'] / abs(base[m['name']]['value']):+.0f}%")
            ranked.append((len(broken), abs(k) > a.max_steps, len(squeezed), abs(k), label, k, broken, squeezed, cost))
        ranked.sort()
        for nb, weak, ns, _, label, k, broken, squeezed, cost in ranked:
            direction = "same direction" if k > 0 else "OPPOSITE direction"
            note = []
            if weak:
                note.append("weak knob (needs a large change; linear estimate unreliable)")
            if broken:
                note.append("would FAIL: " + ", ".join(broken))
            if squeezed:
                note.append("becomes THIN: " + ", ".join(squeezed))
            if cost:
                note.append("objectives: " + ", ".join(cost))
            side = "; ".join(note) or "none predicted"
            print(f"| {label} | {abs(k):.2f} x, {direction} | {side} |")
        if ranked:
            best = ranked[0]
            opp = " in the opposite direction" if best[5] < 0 else ""
            print(f"\nSuggested next change: **{best[4]}**, about {abs(best[5]):.1f} x the tested step{opp}. "
                  "Change only this knob, re-simulate, re-check. The estimate is linear: for more than ~2 x, move in two steps.")
        else:
            print(f"No tested knob moves {t}. Perturb other devices (see the card's device-by-device tuning table) or change topology.")
    else:
        objs = [m for m in metrics if m.get("objective") in ("minimize", "maximize") and base[m["name"]]["value"] is not None]
        print("\n### All limits pass with target margin: knobs that improve the objectives (right-sizing)\n")
        print("| objective | knob | objective change per step | margins that become THIN or FAIL after one step |")
        print("|---|---|---|---|")
        for m in objs:
            rows = []
            for label, row in table.items():
                r = row.get(m["name"])
                if not r:
                    continue
                for sgn, tag in ((1, ""), (-1, " (opposite direction)")):
                    gain = sgn * r["good"]
                    if gain <= 0:
                        continue
                    hurt = []
                    for lm in limited:
                        rr = row.get(lm["name"])
                        if rr and rr["dm"] is not None:
                            after = base[lm["name"]]["abs"] + sgn * rr["dm"]
                            if after < 0:
                                hurt.append(lm["name"] + " FAIL")
                            elif after < required_margin(lm, spec):
                                hurt.append(lm["name"] + " THIN")
                    rows.append((len(hurt), -gain, label + tag, 100 * sgn * r["dv"] / abs(base[m["name"]]["value"]), hurt))
            for _, _, label, pct, hurt in sorted(rows)[:6]:
                print(f"| {m['name']} | {label} | {pct:+.1f}% | {', '.join(hurt) or 'none'} |")
        print("\nTake the first row with no THIN/FAIL, apply it, re-run all conditions, repeat until every candidate squeezes a margin.")
    return 0


def _gen_one_trajectory(k: int, levels: int, delta: float, rng: random.Random):
    # Morris method random orientation matrix on an even p-level grid; step size delta = p / (2*(p-1))
    max_base = 1.0 - delta
    grid = [i / (levels - 1) for i in range(levels) if i / (levels - 1) <= max_base + 1e-12]
    x = [rng.choice(grid) for _ in range(k)]
    pts = [x[:]]
    steps = []
    order = list(range(k))
    rng.shuffle(order)
    for idx in order:
        # From base <= 1-delta, +delta is always legal; if x[idx] >= delta we may also step -delta if chosen
        dirs = [d for d in (delta, -delta) if -1e-12 <= x[idx] + d <= 1.0 + 1e-12]
        step = rng.choice(dirs)
        x = x[:]
        x[idx] = round(min(1.0, max(0.0, x[idx] + step)), 10)
        pts.append(x)
        steps.append({"knob_index": idx, "delta_unit": step})
    return pts, steps


def _traj_dist(t1, t2) -> float:
    return sum(math.sqrt(sum((a - b) ** 2 for a, b in zip(p1, p2))) for p1 in t1 for p2 in t2)


def cmd_morris(a):
    if a.knobs:
        if a.levels < 2 or a.levels % 2 != 0:
            sys.exit("ERROR: --levels must be an even integer >= 4 (e.g. 4, 6, 8)")
        knobs = []
        for tok in a.knobs.split(","):
            parts = [t.strip() for t in tok.split(":")]
            if len(parts) not in (3, 4):
                sys.exit(f"ERROR: knob format is NAME:LO:HI[:log], got {tok!r}")
            nm, lo, hi = parts[0], _parse_si(parts[1]), _parse_si(parts[2])
            scale = parts[3].lower() if len(parts) == 4 else "lin"
            if lo >= hi or (scale == "log" and lo <= 0):
                sys.exit(f"ERROR: invalid bounds for {nm}: {lo}..{hi} ({scale})")
            knobs.append({"name": nm, "lo": lo, "hi": hi, "scale": scale})
        k = len(knobs)
        delta = a.levels / (2.0 * (a.levels - 1))
        rng = random.Random(a.seed)
        pool_n = max(a.trajectories * 8, 24)
        pool = [_gen_one_trajectory(k, a.levels, delta, rng) for _ in range(pool_n)]
        # Campolongo/Ruano greedy max-spread subset selection for uniform space coverage
        chosen = [0]
        while len(chosen) < a.trajectories:
            best_i = max(
                (i for i in range(pool_n) if i not in chosen),
                key=lambda i: sum(_traj_dist(pool[i][0], pool[c][0]) for c in chosen),
            )
            chosen.append(best_i)

        def to_phys(u: float, kb: dict) -> float:
            if kb["scale"] == "log":
                return kb["lo"] * ((kb["hi"] / kb["lo"]) ** u)
            return kb["lo"] + u * (kb["hi"] - kb["lo"])

        runs = []
        trajs = []
        for tr_id, idx in enumerate(chosen):
            pts, steps = pool[idx]
            ids = []
            for pt_id, uvec in enumerate(pts):
                rid = f"t{tr_id}_p{pt_id}"
                ids.append(rid)
                runs.append({
                    "run_id": rid,
                    "unit": uvec,
                    "variables": {kb["name"]: round(to_phys(u, kb), 12) for u, kb in zip(uvec, knobs)},
                })
            trajs.append({"trajectory": tr_id, "run_ids": ids, "steps": steps})
        plan = {"method": "morris_oat", "levels": a.levels, "delta_unit": delta, "seed": a.seed,
                "knobs": knobs, "trajectories": trajs, "runs": runs}
        if a.out_plan:
            with open(a.out_plan, "w", encoding="utf-8") as fh:
                json.dump(plan, fh, indent=2)
        print(f"## Morris global screening plan ({len(trajs)} trajectories x {k + 1} points = {len(runs)} runs, levels={a.levels}, delta={delta:.4g})")
        print("| knob | min | max | scale |")
        print("|---|---|---|---|")
        for kb in knobs:
            print(f"| {kb['name']} | {fmt(kb['lo'])} | {fmt(kb['hi'])} | {kb['scale']} |")
        if a.out_plan:
            print(f"\nWrote {a.out_plan}. Run the {len(runs)} points on the proven bench, save summary CSV (run_id,metric,value), then:")
            print(f"  python spec_check.py morris --plan {a.out_plan} --summary <morris_results.csv>")
        return 0

    if not (a.plan and a.summary):
        sys.exit("ERROR: give either --knobs ... [--out-plan plan.json] OR --plan plan.json --summary results.csv")
    with open(a.plan, encoding="utf-8") as fh:
        plan = json.load(fh)
    vals: dict[str, dict[str, float]] = {}
    with open(a.summary, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items()}
            rid = r.get("run_id") or r.get("run")
            v = to_float(r.get("value"))
            if rid and r.get("metric") and v is not None:
                vals.setdefault(r["metric"], {})[rid] = v
    if not vals:
        sys.exit("ERROR: no valid (run_id, metric, value) rows found in --summary")
    knobs = plan["knobs"]
    print(f"## Morris global sensitivity analysis ({len(plan['trajectories'])} trajectories, {len(knobs)} knobs)\n")
    print("`mu*` = overall importance (mean |elementary effect|); `mu` = signed average direction; `sigma` = nonlinearity / knob interaction.\n")
    for metric, by_run in vals.items():
        ees: dict[int, list[float]] = {j: [] for j in range(len(knobs))}
        for tr in plan["trajectories"]:
            rids = tr["run_ids"]
            for s_idx, st in enumerate(tr["steps"]):
                r0, r1 = rids[s_idx], rids[s_idx + 1]
                if r0 in by_run and r1 in by_run:
                    ees[st["knob_index"]].append((by_run[r1] - by_run[r0]) / st["delta_unit"])
        print(f"### Metric: {metric}\n")
        print("| knob | N_ee | mu* (importance) | mu (signed) | sigma (interaction) | sigma/mu* | behaviour |")
        print("|---|---|---|---|---|---|---|")
        rows = []
        for j, kb in enumerate(knobs):
            lst = ees[j]
            if not lst:
                continue
            mu = sum(lst) / len(lst)
            mu_star = sum(abs(x) for x in lst) / len(lst)
            sig = math.sqrt(sum((x - mu) ** 2 for x in lst) / (len(lst) - 1)) if len(lst) > 1 else 0.0
            ratio = sig / mu_star if mu_star > 1e-30 else 0.0
            beh = "negligible" if mu_star == 0 else (
                "sign-flipping / non-monotonic" if abs(mu) < 0.35 * mu_star and ratio >= 0.5 else
                "strongly interacting / nonlinear" if ratio >= 0.8 else
                "monotonic nonlinear" if ratio >= 0.2 else "nearly linear"
            )
            rows.append((-mu_star, kb["name"], len(lst), mu_star, mu, sig, ratio, beh))
        for _, nm, n_ee, ms, mu, sig, ratio, beh in sorted(rows):
            print(f"| {nm} | {n_ee} | {fmt(ms)} | {fmt(mu)} | {fmt(sig)} | {ratio:.2f} | {beh} |")
        print()
    return 0


def _binom_cdf_le(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 1.0 if k >= n else 0.0
    # Exact log-space binomial sum for N up to several thousand
    lp, lq = math.log(p), math.log(1.0 - p)
    lg_n = math.lgamma(n + 1)
    tot = 0.0
    for i in range(k + 1):
        lw = lg_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
        if lw > -700:
            tot += math.exp(lw)
    return min(1.0, tot)


def _clopper_pearson_upper(k: int, n: int, conf: float) -> float:
    if k >= n:
        return 1.0
    alpha = 1.0 - conf
    if k == 0:
        return 1.0 - alpha ** (1.0 / n)
    lo, hi = k / n, 1.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _binom_cdf_le(k, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _inv_norm(p: float) -> float:
    # Bisection on normal CDF 0.5*(1 + erf(z/sqrt(2)))
    lo, hi = -10.0, 10.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if 0.5 * (1.0 + math.erf(mid / math.sqrt(2.0))) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def cmd_yield(a):
    samples: list[float] = []
    if a.samples:
        with open(a.samples, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            col = a.col or (reader.fieldnames[0] if reader.fieldnames else None)
            for r in reader:
                if a.metric and (r.get("metric") or "").strip() != a.metric:
                    continue
                v = to_float(r.get(col) if col in r else r.get("value"))
                if v is not None:
                    samples.append(v)
        if len(samples) < 3:
            sys.exit("ERROR: need at least 3 numeric Monte Carlo samples")
        n = len(samples)
        mean = sum(samples) / n
        std = math.sqrt(sum((x - mean) ** 2 for x in samples) / (n - 1))
        fails = sum(1 for x in samples if (a.min is not None and x < a.min) or (a.max is not None and x > a.max))
    else:
        if a.n is None or a.n < 2:
            sys.exit("ERROR: give --samples <csv> OR --n <count> [--mean M --std S --fails K]")
        n = a.n
        mean = a.mean
        std = a.std
        fails = a.fails

    print(f"## Statistical Monte Carlo & Yield Audit (N={n}, confidence={100*a.conf:.1f}%, k={a.nsigma:g} sigma)\n")
    p_up = _clopper_pearson_upper(fails, n, a.conf)
    y_lo = 1.0 - p_up
    print(f"- Observed failures: **{fails} / {n}** ({100*fails/n:.2f}%)")
    print(f"- Exact Clopper-Pearson upper failure bound ({100*a.conf:.0f}% CI): **<= {100*p_up:.2f}%**  (proven yield >= **{100*y_lo:.2f}%**)")
    if n < 100 and fails == 0:
        print(f"  WARNING: 0/{n} failures does NOT prove 3-sigma (99.73%) yield! You need >= {math.ceil(math.log(1-a.conf)/math.log(0.9973))} pass samples for binomial proof, or Gaussian parametric margin below.")
    bad = fails > 0
    if mean is not None and std is not None:
        if std == 0.0:
            print("- ERROR / INVALID: sample std = 0.0 -> model section lacks mismatch statistics (or Spectre X dropped mismatch)!")
            return 1
        z_conf = _inv_norm(a.conf)
        # Standard error of (mean +- k*s): SE ~= s * sqrt(1/N + k^2 / (2*(N-1)))
        se_tail = std * math.sqrt(1.0 / n + (a.nsigma ** 2) / (2.0 * (n - 1)))
        hi_pt, lo_pt = mean + a.nsigma * std, mean - a.nsigma * std
        hi_ci, lo_ci = hi_pt + z_conf * se_tail, lo_pt - z_conf * se_tail
        print(f"- Systematic mean: **{fmt(mean)}**, random std: **{fmt(std)}** (±1σ CI ±{100*z_conf/math.sqrt(2*(n-1)):.1f}%)")
        print(f"- Point ±{a.nsigma:g}σ interval: **[{fmt(lo_pt)}, {fmt(hi_pt)}]**")
        print(f"- {100*a.conf:.0f}% confidence conservative ±{a.nsigma:g}σ interval: **[{fmt(lo_ci)}, {fmt(hi_ci)}]**")
        cpks = []
        if a.min is not None:
            cpk_lo = (mean - a.min) / (3.0 * std)
            cpks.append(cpk_lo)
            if lo_ci < a.min:
                bad = True
            print(f"- Lower limit {fmt(a.min)}: Cpk_low = {cpk_lo:.2f}, conservative margin = {fmt(lo_ci - a.min)} ({'PASS' if lo_ci >= a.min else 'FAIL/THIN at CI'})")
        if a.max is not None:
            cpk_hi = (a.max - mean) / (3.0 * std)
            cpks.append(cpk_hi)
            if hi_ci > a.max:
                bad = True
            print(f"- Upper limit {fmt(a.max)}: Cpk_high = {cpk_hi:.2f}, conservative margin = {fmt(a.max - hi_ci)} ({'PASS' if hi_ci <= a.max else 'FAIL/THIN at CI'})")
        if cpks:
            print(f"- Overall Cpk: **{min(cpks):.2f}** (target >= 1.10 for 3σ + margin)")
    if samples:
        s_sorted = sorted(samples)
        med = s_sorted[n // 2]
        mad = sorted(abs(x - med) for x in s_sorted)[n // 2]
        robust_sig = 1.4826 * mad if mad > 0 else std
        outliers = [x for x in samples if robust_sig and abs(x - med) > 5.0 * robust_sig]
        if outliers or (robust_sig > 0 and std / robust_sig > 1.6):
            bad = True
            print(f"- BIMODAL / SECOND-STATE WARNING: {len(outliers)} extreme outlier(s), std/robust_sigma = {std/max(robust_sig,1e-30):.2f} -> inspect startup / latchup / triode collapse!")
    return 1 if bad else 0


_ADDITIVE_UNITS = {"db", "deg", "°", "v", "mv", "uv", "%", "dbc/hz", "dbc"}


def _root_cause_hint(metric: str, diff: float, ratio: float | None) -> str:
    m = metric.lower()
    if "a0" in m or "gain" in m:
        return "lower than predicted -> check |VDS|-Vdsat (high gds near triode) or cascode window" if diff < 0 else "higher -> LUT used pessimistic Vds"
    if "gbw" in m or "ugf" in m or "bw" in m:
        return "lower -> check self-loading C_self/C_total, Miller Cgd, Vsb body effect, or output pole pull" if diff < 0 else "higher -> bias current above hand value or lower CL"
    if "pm" in m or "phase" in m:
        return "lower -> neglected CL pull, RHP zero gm/Cc, mirror pole, or complex pole-pair resonance" if diff < 0 else "higher -> UGF dropped or LHP zero helped"
    if "id" in m or "idd" in m or "power" in m:
        return "off -> check finger-width*nf callback, mirror VDS mismatch, or resistor/bias voltage"
    if "vos" in m or "offset" in m:
        return "systematic VGS mismatch at mirror-to-stage2 interface, or missing mismatch model section"
    return "inspect operating point (op_table.py) and bench boundary conditions"


def cmd_pred(a):
    pred = load_results(a.pred)
    meas = load_results(a.meas)
    units = {}
    if a.spec:
        for m in load_spec(a.spec)["metrics"]:
            units[m["name"]] = m.get("unit", "")
    cond = a.condition
    all_metrics = list(dict.fromkeys(list(pred) + list(meas)))
    print(f"## Signed Prediction-Error Audit (`measured - predicted`, condition={cond})\n")
    print("| metric | predicted | measured | signed error (meas - pred) | status | likely physical cause if flagged |")
    print("|---|---|---|---|---|---|")
    flagged = 0
    for nm in all_metrics:
        vp = to_float(pred.get(nm, {}).get(cond) or next(iter(pred.get(nm, {}).values()), None))
        vm = to_float(meas.get(nm, {}).get(cond) or next(iter(meas.get(nm, {}).values()), None))
        u = units.get(nm, "")
        if vp is None or vm is None:
            print(f"| {nm} [{u}] | {fmt(vp)} | {fmt(vm)} | - | MISSING | run missing measurement or prediction |")
            continue
        diff = vm - vp
        is_add = u.lower() in _ADDITIVE_UNITS or any(k in nm.lower() for k in ("db", "pm", "margin", "phase"))
        if is_add:
            err_str = f"{diff:+.3g} {u}".strip()
            lim = 10.0 if ("pm" in nm.lower() or u.lower() in ("deg", "°")) else 3.0
            warn = abs(diff) > lim
            ratio = None
        else:
            pct = 100.0 * diff / abs(vp) if vp != 0 else math.inf
            ratio = vm / vp if vp != 0 else math.inf
            err_str = f"{pct:+.1f}% ({ratio:.2f}x)"
            warn = ratio < 0.5 or ratio > 2.0 or ("id" in nm.lower() and abs(pct) > 30.0)
        if warn:
            flagged += 1
        st = "FLAG (>gap)" if warn else "AGREES"
        hint = _root_cause_hint(nm, diff, ratio) if warn else "-"
        print(f"| {nm} [{u}] | {fmt(vp)} | {fmt(vm)} | {err_str} | {st} | {hint} |")
    if flagged:
        print(f"\n**{flagged} metric(s) exceed model-vs-simulation agreement bounds** -> resolve physical modelling gap before blind sizing.")
    else:
        print("\n**All predicted metrics agree with simulation** -> hand/nodal model is trustworthy for tuning.")
    return 1 if flagged and a.strict else 0


def cmd_space(a):
    """Boundary-clustering, dead-knob pruning, plateau check & Pre-to-Post-PEX margin guardband."""
    print("## Meta-Optimization Search-Space & Pre-PEX Guardband Audit\n")
    flagged = 0

    if a.bounds and a.history:
        b_map: dict[str, tuple[float, float]] = {}
        for item in a.bounds.split(","):
            parts = [x.strip() for x in item.split(":") if x.strip()]
            if len(parts) < 3:
                sys.exit(f"ERROR: --bounds item must be NAME:LO:HI, got {item!r}")
            b_map[parts[0]] = (_parse_si(parts[1]), _parse_si(parts[2]))

        with open(a.history, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        if len(rows) < 3:
            sys.exit("ERROR: --history needs at least 3 evaluated rows")

        obj_col = a.objective
        parsed_rows = []
        for r in rows:
            ov = to_float(r.get(obj_col))
            if ov is None:
                continue
            kv = {k: _parse_si(r[k]) for k in b_map if k in r and str(r[k]).strip() != ""}
            parsed_rows.append((ov, kv))
        if len(parsed_rows) < 3:
            sys.exit(f"ERROR: fewer than 3 valid numeric rows for objective {obj_col!r}")

        # Check plateau on last patience iterations
        recent = [x[0] for x in parsed_rows[-min(len(parsed_rows), a.patience):]]
        best_so_far = max(x[0] for x in parsed_rows) if a.maximize else min(x[0] for x in parsed_rows)
        span_obj = max(x[0] for x in parsed_rows) - min(x[0] for x in parsed_rows)
        recent_span = max(recent) - min(recent)
        if len(parsed_rows) >= a.patience and span_obj > 0 and (recent_span / span_obj) < 0.02:
            print(f"- **PLATEAU DETECTED**: last {len(recent)} runs moved `{obj_col}` by < 2% of range (best = {fmt(best_so_far)}) -> regenerate bounds or stop!")

        ranked = sorted(parsed_rows, key=lambda x: -x[0] if a.maximize else x[0])
        top_k = ranked[:max(2, min(a.top_k, len(ranked) // 2 + 1))]
        print(f"### Knob Boundary-Clustering & Impact Table (top {len(top_k)} of {len(parsed_rows)} runs on `{obj_col}`)\n")
        print("| knob | [lo, hi] | top-k mean | norm pos [0..1] | corr(|r|) | diagnosis |")
        print("|---|---|---|---|---|---|")
        ys = [x[0] for x in parsed_rows]
        y_mu = sum(ys) / len(ys)
        y_sd = math.sqrt(sum((y - y_mu) ** 2 for y in ys)) or 1e-30

        for k_nm, (lo, hi) in b_map.items():
            xs_top = [kv[k_nm] for _, kv in top_k if k_nm in kv]
            xs_all = [kv[k_nm] for _, kv in parsed_rows if k_nm in kv]
            if not xs_top or hi <= lo:
                continue
            t_mean = sum(xs_top) / len(xs_top)
            npos = (t_mean - lo) / (hi - lo)
            x_mu = sum(xs_all) / len(xs_all)
            x_sd = math.sqrt(sum((x - x_mu) ** 2 for x in xs_all))
            corr = abs(sum((x - x_mu) * (y - y_mu) for x, y in zip(xs_all, ys)) / (x_sd * y_sd)) if x_sd > 0 else 0.0

            if npos >= 0.92:
                diag = "UPPER-BOUND CLUSTER -> expand HI (2x) or check topology limit!"
                flagged += 1
            elif npos <= 0.08:
                diag = "LOWER-BOUND CLUSTER -> lower LO (0.5x) or unfix coupled bias!"
                flagged += 1
            elif corr < 0.12:
                diag = "LOW IMPACT (dead knob) -> freeze at nominal to shrink search dim"
            else:
                diag = "ACTIVE INTERIOR -> healthy search range"
            print(f"| {k_nm} | [{fmt(lo)}, {fmt(hi)}] | {fmt(t_mean)} | {npos:.2f} | {corr:.2f} | {diag} |")
        print()

    if a.spec and a.results and a.pex_shift:
        spec = load_spec(a.spec)
        res = load_results(a.results)
        shifts: dict[str, tuple[str, float]] = {}
        for item in a.pex_shift.split(","):
            if ":" not in item:
                continue
            mn, sv = item.split(":", 1)
            sv = sv.strip()
            if sv.endswith("%"):
                shifts[mn.strip()] = ("pct", float(sv[:-1]) / 100.0)
            else:
                shifts[mn.strip()] = ("abs", float(sv))

        print("### Pre-Layout vs Estimated Post-PEX Survival Check\n")
        print("| metric | worst pre-PEX | expected PEX shift | projected post-PEX | post-PEX margin | verdict |")
        print("|---|---|---|---|---|---|")
        for m in spec["metrics"]:
            if m["kind"] == "objective":
                continue
            nm = m["name"]
            vals = [to_float(v) for v in res.get(nm, {}).values() if to_float(v) is not None]
            if not vals:
                continue
            worst_v = min(vals, key=lambda v: margin(m, v)[0])
            if nm in shifts:
                kind_s, delta = shifts[nm]
                proj_v = worst_v * (1.0 + delta) if kind_s == "pct" else (worst_v + delta)
                sh_str = f"{delta*100:+.1f}%" if kind_s == "pct" else f"{delta:+.3g}"
            else:
                proj_v, sh_str = worst_v, "0"
            p_marg, _ = margin(m, proj_v)
            if p_marg < 0:
                verd = "PEX WILL FAIL -> over-design schematic margin NOW before layout!"
                flagged += 1
            else:
                verd = "SURVIVES PEX"
            print(f"| {nm} [{m.get('unit','')}] | {fmt(worst_v)} | {sh_str} | {fmt(proj_v)} | {fmt(p_marg)} | {verd} |")

    return 1 if flagged and a.strict else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check")
    s.add_argument("--spec", required=True)
    s.add_argument("results")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("compare")
    s.add_argument("--spec", required=True)
    s.add_argument("results", nargs="*")
    s.add_argument("--names", nargs="+", help="one name per result file: A,B or A B")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("sens")
    s.add_argument("--spec", required=True)
    s.add_argument("--base", required=True, help="results of the unmodified design")
    s.add_argument("--pert", action="append", required=True, metavar="LABEL=FILE",
                   help='one perturbed run, e.g. --pert "M1_W+20%%=m1w.csv" (repeat for every knob)')
    s.add_argument("--target", help="metric to fix (default: worst FAIL, else first THIN)")
    s.add_argument("--max-steps", type=float, default=4.0)
    s.set_defaults(fn=cmd_sens)
    s = sub.add_parser("morris")
    s.add_argument("--knobs", help='comma list NAME:LO:HI[:log], e.g. "WF_IN:1u:8u,L_LOAD:0.12u:0.6u,ITAIL:10u:80u:log"')
    s.add_argument("--trajectories", type=int, default=4)
    s.add_argument("--levels", type=int, default=4)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--out-plan", help="write generated Morris trajectory plan JSON")
    s.add_argument("--plan", help="existing Morris plan JSON to analyze")
    s.add_argument("--summary", help="CSV with columns run_id,metric,value")
    s.set_defaults(fn=cmd_morris)
    s = sub.add_parser("yield")
    s.add_argument("--samples", help="raw Monte Carlo CSV")
    s.add_argument("--col", help="value column name in --samples")
    s.add_argument("--metric", help="filter rows where metric column equals this name")
    s.add_argument("--n", type=int, help="sample count when using summary stats")
    s.add_argument("--mean", type=float, help="sample mean")
    s.add_argument("--std", type=float, help="sample standard deviation")
    s.add_argument("--fails", type=int, default=0, help="observed fail count")
    s.add_argument("--min", type=float, help="lower spec limit")
    s.add_argument("--max", type=float, help="upper spec limit")
    s.add_argument("--nsigma", type=float, default=3.0)
    s.add_argument("--conf", type=float, default=0.95)
    s.set_defaults(fn=cmd_yield)
    s = sub.add_parser("pred")
    s.add_argument("--pred", required=True, help="predicted metrics CSV or JSON")
    s.add_argument("--meas", required=True, help="measured metrics CSV or JSON")
    s.add_argument("--spec", help="optional spec.json for units")
    s.add_argument("--condition", default="nominal")
    s.add_argument("--strict", action="store_true", help="exit 1 if any metric exceeds agreement bounds")
    s.set_defaults(fn=cmd_pred)
    s = sub.add_parser("space")
    s.add_argument("--bounds", help='comma list NAME:LO:HI, e.g. "WF_IN:1u:8u,ITAIL:10u:100u"')
    s.add_argument("--history", help="CSV of optimization trials (knob columns + objective column)")
    s.add_argument("--objective", default="fom", help="objective column in --history (default: fom)")
    s.add_argument("--maximize", action="store_true", help="higher objective is better (default: minimize unless set)")
    s.add_argument("--top-k", type=int, default=5, help="top trials used for boundary-clustering check")
    s.add_argument("--patience", type=int, default=5, help="trailing trials checked for plateau")
    s.add_argument("--spec", help="spec.json for Pre-to-Post-PEX survival audit")
    s.add_argument("--results", help="current schematic results.csv for PEX guardband check")
    s.add_argument("--pex-shift", help='comma list METRIC:SHIFT, e.g. "GBW:-20%%,PM:-6,F_MAX:-15%%"')
    s.add_argument("--strict", action="store_true")
    s.set_defaults(fn=cmd_space)
    a = p.parse_args(argv)
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
