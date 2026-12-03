#!/usr/bin/env python3
"""First-Pass Publication-Grade Smart Symbol Synthesizer for Cadence Virtuoso.

Generates publication-quality schematic symbols directly from a schematic's terminals
using Virtuoso's native `schematicSymbol` OA shapes/pins/NLP-labels — eliminating ugly
default boxes, `VDD/VSS` top-pin collisions, and repetitive VNC manual symbol fixes.

Pin placement rules (overrideable per call):
  - TOP    (+y): Power rails (VDD, VDDA, VDDD, VSUP, VCC, ...) + Input current sources (IBIAS*, IB_*, IREF*, IPROP*, IINT*)
  - BOTTOM (-y): Ground rails (VSS, VSSA, VSSD, GND, SUB, ...) + Output/sink current ports (ISINK*, IB_OUT*, IREF_OUT*)
  - LEFT   (-x): Data, differential (+ / -), clock (with `>` chevron), and digital control/code inputs
  - RIGHT  (+x): Primary functional voltage or current outputs (paired P/N, I/Q, UP/UPB/DN/DNB, Q/QB)

Supported visual archetypes (`--style auto` or explicit):
  `inv`, `buf`, `nand`, `and`, `nor`, `or`, `ota`, `slicer`, `ctle`, `cp`, `vco`, `summer`, `pfd`, `div`, `dff`, `lpf`, `box`
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vb_helpers as vb  # noqa: E402

GRID = 0.125

_PWR_RE = re.compile(r"^(a?vdd\w*|d?vdd\w*|cvdd\w*|pvdd\w*|vsup\w*|vcc\w*|vpwr\w*|vin_pwr\w*)$", re.I)
_GND_RE = re.compile(r"^(a?vss\w*|d?vss\w*|cvss\w*|pvss\w*|a?gnd\w*|d?gnd\w*|vgnd\w*|sub\w*|vbb\w*)$", re.I)
_ISRC_IN_RE = re.compile(r"^(ibias\w*|ib_\w*|iref\w*|isrc\w*|iprop\w*|iint\w*|icp_bias\w*|itail\w*)$", re.I)
_ISINK_OUT_RE = re.compile(r"^(isink\w*|ibias_out\w*|ib_out\w*|iref_out\w*|iout_sink\w*|idac_sink\w*)$", re.I)
_CLK_RE = re.compile(r"^(ck\b|ck_|clk|clkb|fref|fb\b|ref_clk)", re.I)


def snap(val: float, grid: float = GRID) -> float:
    return round(round(val / grid) * grid, 6)


def _pin_sort_key_left(name: str) -> tuple[int, str, int]:
    u = name.upper()
    # 1. Analog/diff inputs first (P before N; proportional VCTRL_P before integral VCTRL_I)
    if u == "VCTRL_I":
        return (1, u[:3], 1)
    if any(u.startswith(p) for p in ("INP", "VIP", "VINP", "DP", "PLUS", "VCTRL")):
        return (0, u[:3], 0)
    if any(u.startswith(p) for p in ("INN", "VIN", "VINN", "DN_IN", "MINUS")):
        return (1, u[:3], 1)
    # 2. Clocks / PFD inputs (FREF before FB; CK before CKB)
    if u == "FREF":
        return (2, "A", 0)
    if u == "FB":
        return (2, "B", 1)
    if _CLK_RE.match(u):
        return (3, u, 1 if u.endswith("B") else 0)
    # 3. PFD UP/DN control bus into CP/LPF
    if u in ("UP", "UPB", "DN", "DNB"):
        return (4, "", ["UP", "UPB", "DN", "DNB"].index(u))
    # 4. Data D before enable/reset
    if u in ("D", "DATA", "DIN", "A", "B", "C"):
        return (5, u, 0)
    # 5. Numbered control bits MSB -> LSB (e.g. B2, B1, B0; M4..M0)
    m = re.match(r"^([A-Z_]+?)(\d+)$", u)
    if m:
        return (7, m.group(1), -int(m.group(2)))
    return (6, u, 0)


def _pin_sort_key_right(name: str) -> tuple[int, str, int]:
    u = name.upper()
    if u in ("UP", "UPB", "DN", "DNB"):
        return (0, "", ["UP", "UPB", "DN", "DNB"].index(u))
    if u in ("VCTRL_P", "VCTRL_I"):
        return (1, "", 0 if u == "VCTRL_P" else 1)
    if u in ("CK_I", "CK_Q", "CK_DIV"):
        return (2, "", ["CK_I", "CK_Q", "CK_DIV"].index(u))
    if u.endswith("P") and not u.endswith("UP"):
        return (3, u[:-1], 0)
    if u.endswith("N") and not u.endswith("DN"):
        return (3, u[:-1], 1)
    if u in ("Q", "OUT", "Y", "VOUT", "CP_OUT", "CK_FB"):
        return (4, u, 0)
    if u in ("QB", "OUTB", "YB", "CK_FBB"):
        return (5, u, 1)
    return (6, u, 0)


def classify_pins(
    terminals: list[dict],
    *,
    top_pins: Iterable[str] | None = None,
    bottom_pins: Iterable[str] | None = None,
    left_pins: Iterable[str] | None = None,
    right_pins: Iterable[str] | None = None,
) -> dict[str, list[dict]]:
    """Classify schematic terminals onto (top, bottom, left, right) edges."""
    by_name = {t["name"]: dict(t) for t in terminals}
    explicit_top = list(top_pins or [])
    explicit_bot = list(bottom_pins or [])
    explicit_lft = list(left_pins or [])
    explicit_rgt = list(right_pins or [])
    assigned = set(explicit_top + explicit_bot + explicit_lft + explicit_rgt)

    top, bot, lft, rgt = (
        [by_name[n] for n in explicit_top if n in by_name],
        [by_name[n] for n in explicit_bot if n in by_name],
        [by_name[n] for n in explicit_lft if n in by_name],
        [by_name[n] for n in explicit_rgt if n in by_name],
    )

    auto_top_ib, auto_top_pwr = [], []
    auto_bot_gnd, auto_bot_isink = [], []
    auto_lft, auto_rgt = [], []

    for t in terminals:
        nm = t["name"]
        if nm in assigned:
            continue
        d = t.get("direction", "inputOutput")
        if _PWR_RE.match(nm):
            auto_top_pwr.append(t)
        elif _GND_RE.match(nm):
            auto_bot_gnd.append(t)
        elif d == "input" and _ISRC_IN_RE.match(nm):
            auto_top_ib.append(t)
        elif d == "output" and _ISINK_OUT_RE.match(nm):
            auto_bot_isink.append(t)
        elif d == "output":
            auto_rgt.append(t)
        else:
            auto_lft.append(t)

    # Top order: current-bias inputs on left half, supplies on right/center
    auto_top_ib.sort(key=lambda x: x["name"])
    auto_top_pwr.sort(key=lambda x: (0 if x["name"].upper() == "VSUP" else 1, x["name"]))
    auto_bot_gnd.sort(key=lambda x: x["name"])
    auto_bot_isink.sort(key=lambda x: x["name"])
    auto_lft.sort(key=lambda x: _pin_sort_key_left(x["name"]))
    auto_rgt.sort(key=lambda x: _pin_sort_key_right(x["name"]))

    return {
        "top": top + auto_top_ib + auto_top_pwr,
        "bottom": bot + auto_bot_isink + auto_bot_gnd,
        "left": lft + auto_lft,
        "right": rgt + auto_rgt,
    }


def detect_archetype(cell: str, sides: dict[str, list[dict]]) -> str:
    c = cell.lower()
    lnames = {t["name"].upper() for t in sides["left"]}
    rnames = {t["name"].upper() for t in sides["right"]}
    if re.search(r"(^|_)inv($|_|\d)", c) and len(sides["left"]) == 1 and len(sides["right"]) == 1:
        return "inv"
    if re.search(r"(^|_)buf($|_|\d)", c) and len(sides["left"]) == 1 and len(sides["right"]) == 1:
        return "buf"
    if "nand" in c and len(sides["right"]) == 1:
        return "nand"
    if re.search(r"(^|_)and\d*($|_)", c) and len(sides["right"]) == 1:
        return "and"
    if "nor" in c and len(sides["right"]) == 1:
        return "nor"
    if re.search(r"(^|_)or\d*($|_)", c) and len(sides["right"]) == 1:
        return "or"
    if any(k in c for k in ("slicer", "strongarm", "comp")):
        return "slicer"
    if any(k in c for k in ("ctle", "vga", "eq_stage")):
        return "ctle"
    if any(k in c for k in ("ota", "opamp", "miller", "folded", "amp")) and len(sides["left"]) <= 4 and len(sides["right"]) <= 2:
        return "ota"
    if any(k in c for k in ("summer", "vsum", "adder", "sum")):
        return "summer"
    if any(k in c for k in ("qvco", "vco", "dco", "osc")):
        return "vco"
    if re.search(r"(^|_)(cp|chargepump)($|_)", c) and "dualpath" not in c:
        return "cp"
    if "pfd" in c or ({"FREF", "FB"} <= lnames and {"UP", "DN"} <= rnames):
        return "pfd"
    if any(k in c for k in ("dualpath", "lpf", "loop_filter", "flt")):
        return "lpf"
    if any(k in c for k in ("mmd", "div", "prescaler")):
        return "div"
    if any(k in c for k in ("dff", "latch", "flipflop")):
        return "dff"
    return "box"


def _spread_centered(n: int, step: float = 0.375) -> list[float]:
    """Return n grid-snapped symmetric coordinates centered near 0 (top-to-bottom or left-to-right)."""
    if n <= 0:
        return []
    if n == 1:
        return [0.0]
    span = (n - 1) * step
    top0 = snap(0.5 * span, GRID)
    return [snap(top0 - i * step, GRID) for i in range(n)]


def _sine_points(cx: float, cy: float, rx: float, ry: float, n: int = 17) -> list[tuple[float, float]]:
    pts = []
    for i in range(n):
        u = i / (n - 1)
        x = cx - rx + 2.0 * rx * u
        y = cy + ry * math.sin(2.0 * math.pi * u)
        pts.append((round(x, 4), round(y, 4)))
    return pts


def _semi_arc_right(x_flat: float, x_tip: float, half_h: float, n: int = 11) -> list[tuple[float, float]]:
    """D-shaped AND/NAND polygon points."""
    rx = x_tip - 0.0
    pts = [(x_flat, -half_h), (x_flat, half_h), (0.0, half_h)]
    for i in range(1, n):
        th = 0.5 * math.pi - math.pi * (i / n)
        pts.append((round(rx * math.cos(th), 4), round(half_h * math.sin(th), 4)))
    pts.append((0.0, -half_h))
    return pts


def build_symbol_skill_ops(cell: str, terminals: list[dict], *, style: str = "auto",
                           top_pins=None, bottom_pins=None, left_pins=None, right_pins=None) -> tuple[str, list[str]]:
    """Build list of SKILL expressions using virtuoso_bridge.virtuoso.symbol.ops."""
    vb.ensure_bridge_importable()
    from virtuoso_bridge.virtuoso.symbol.ops import (
        symbol_check,
        symbol_create_ellipse,
        symbol_create_instance_label,
        symbol_create_label,
        symbol_create_line,
        symbol_create_logical_label,
        symbol_create_pin,
        symbol_create_polygon,
        symbol_create_rect,
        symbol_create_selection_box,
        symbol_set_term_order,
    )

    sides = classify_pins(terminals, top_pins=top_pins, bottom_pins=bottom_pins,
                          left_pins=left_pins, right_pins=right_pins)
    arch = detect_archetype(cell, sides) if style == "auto" else style.lower()
    ops: list[str] = []
    term_order = [t["name"] for s in ("left", "right", "top", "bottom") for t in sides[s]]

    # ---- Archetype Group A: Compact IEEE Logic Gates (inv, buf, nand, and, nor, or) ----
    if arch in ("inv", "buf", "nand", "and", "nor", "or") and len(sides["top"]) <= 1 and len(sides["bottom"]) <= 1:
        is_inv = arch in ("inv", "nand", "nor")
        n_in = max(len(sides["left"]), 1)
        hh = max(0.375, snap(0.25 * n_in, GRID))
        x_l = -0.375 if arch in ("inv", "buf") else -0.50
        x_tip = 0.25
        x_bub = 0.375 if is_inv else x_tip
        x_pin_l = snap(x_l - 0.25, GRID)
        x_pin_r = snap(x_bub + 0.25, GRID)

        if arch in ("inv", "buf"):
            ops.append(symbol_create_polygon("device", "drawing", [(x_l, -hh), (x_l, hh), (x_tip, 0.0)]))
        elif arch in ("nand", "and"):
            ops.append(symbol_create_polygon("device", "drawing", _semi_arc_right(x_l, x_tip, hh)))
        else:
            # Curved-shield OR/NOR polygon
            ops.append(symbol_create_polygon("device", "drawing", [
                (x_l, -hh), (x_l + 0.10, 0.0), (x_l, hh), (-0.10, hh), (x_tip, 0.0), (-0.10, -hh)
            ]))
        if is_inv:
            ops.append(symbol_create_ellipse("device", "drawing", x_tip, -0.0625, x_bub, 0.0625))

        ys_in = _spread_centered(len(sides["left"]), step=0.25)
        for t, y in zip(sides["left"], ys_in):
            ops.append(symbol_create_line("device", "drawing", [(x_pin_l, y), (x_l, y)]))
            ops.append(symbol_create_pin(t["name"], x_pin_l, y, direction=t["direction"],
                                         label_x=x_l + 0.06, label_y=y, label_justification="centerLeft"))
        if sides["right"]:
            t_out = sides["right"][0]
            ops.append(symbol_create_line("device", "drawing", [(x_bub, 0.0), (x_pin_r, 0.0)]))
            ops.append(symbol_create_pin(t_out["name"], x_pin_r, 0.0, direction=t_out["direction"],
                                         label_x=x_pin_r - 0.08, label_y=0.10, label_justification="centerRight"))

        y_rail = snap(hh + 0.25, GRID)
        y_body_rail = hh * 0.60 if arch in ("inv", "buf") else hh
        if sides["top"]:
            tp = sides["top"][0]
            ops.append(symbol_create_line("device", "drawing", [(-0.125, y_body_rail), (-0.125, y_rail)]))
            ops.append(symbol_create_pin(tp["name"], -0.125, y_rail, direction=tp["direction"], label=False))
        if sides["bottom"]:
            bp = sides["bottom"][0]
            ops.append(symbol_create_line("device", "drawing", [(-0.125, -y_body_rail), (-0.125, -y_rail)]))
            ops.append(symbol_create_pin(bp["name"], -0.125, -y_rail, direction=bp["direction"], label=False))

        ops.append(symbol_create_instance_label(x_l, y_rail + 0.05))
        ops.append(symbol_create_logical_label(0.10, -y_rail + 0.06))
        ops.append(symbol_create_selection_box(x_pin_l, -y_rail, x_pin_r, y_rail))
        ops.append(symbol_set_term_order(term_order))
        ops.append(symbol_check())
        return arch, ops

    # ---- Archetype Group B: IEEE Amplifier / Slicer / CTLE Triangle (ota, slicer, ctle) ----
    if arch in ("ota", "slicer", "ctle") and len(sides["left"]) <= 4 and len(sides["right"]) <= 2:
        hh = 1.00
        x_l, x_r = -1.00, 1.00
        x_pl, x_pr = -1.375, 1.375
        ops.append(symbol_create_polygon("device", "drawing", [(x_l, -hh), (x_l, hh), (x_r, 0.0)]))

        # Draw internal functional emblem
        if arch == "slicer":
            # Regenerative slicer step/latch threshold icon inside triangle
            ops.append(symbol_create_line("device", "drawing", [(-0.42, -0.22), (-0.18, -0.22), (-0.18, 0.22), (0.06, 0.22)]))
            ops.append(symbol_create_line("device", "drawing", [(-0.18, -0.30), (-0.18, 0.30)]))
        elif arch == "ctle":
            # High-frequency EQ boost curve + tuning arrow inside triangle
            ops.append(symbol_create_line("device", "drawing", [(-0.55, -0.15), (-0.25, -0.15), (0.05, 0.18), (0.22, 0.05)]))
            ops.append(symbol_create_label("device", "drawing", -0.22, -0.38, "CTLE", "centerCenter", "R0", "stick", 0.09))

        ys_in = _spread_centered(len(sides["left"]), step=0.50 if len(sides["left"]) <= 2 else 0.375)
        for idx, (t, y) in enumerate(zip(sides["left"], ys_in)):
            nm_u = t["name"].upper()
            ops.append(symbol_create_line("device", "drawing", [(x_pl, y), (x_l, y)]))
            if _CLK_RE.match(nm_u):
                ops.append(symbol_create_line("device", "drawing", [(x_l, y + 0.09), (x_l + 0.14, y), (x_l, y - 0.09)]))
            elif any(k in nm_u for k in ("P", "PLUS")) and idx == 0:
                ops.append(symbol_create_label("device", "drawing", x_l + 0.12, y, "+", "centerLeft", "R0", "stick", 0.13))
            elif any(k in nm_u for k in ("N", "MINUS")) and idx in (0, 1):
                ops.append(symbol_create_label("device", "drawing", x_l + 0.12, y, "-", "centerLeft", "R0", "stick", 0.13))
            ops.append(symbol_create_pin(t["name"], x_pl, y, direction=t["direction"],
                                         label_x=x_l - 0.05, label_y=y + 0.11, label_justification="centerRight"))

        if len(sides["right"]) == 1:
            to = sides["right"][0]
            ops.append(symbol_create_line("device", "drawing", [(x_r, 0.0), (x_pr, 0.0)]))
            ops.append(symbol_create_pin(to["name"], x_pr, 0.0, direction=to["direction"],
                                         label_x=x_pr - 0.06, label_y=0.12, label_justification="centerRight"))
        elif len(sides["right"]) == 2:
            for to, y in zip(sides["right"], [0.375, -0.375]):
                x_slant = x_r - 2.0 * abs(y)  # exact x on triangle slant y = +-0.5*(1 - x)
                ops.append(symbol_create_line("device", "drawing", [(x_slant, y), (x_pr, y)]))
                ops.append(symbol_create_pin(to["name"], x_pr, y, direction=to["direction"],
                                             label_x=x_pr - 0.06, label_y=y + 0.11, label_justification="centerRight"))

        # Top & bottom power/bias pins meeting the triangle slants cleanly!
        xs_top = [snap(-0.50 + 0.50 * i, GRID) for i in range(len(sides["top"]))]
        for tp, xt in zip(sides["top"], xs_top):
            yt_slant = max(0.0, 0.5 * (1.0 - xt))
            ops.append(symbol_create_line("device", "drawing", [(xt, yt_slant), (xt, 1.25)]))
            ops.append(symbol_create_pin(tp["name"], xt, 1.25, direction=tp["direction"],
                                         label_x=xt + 0.08, label_y=1.08, label_justification="centerLeft", label_rotation="R90"))
        xs_bot = [snap(-0.25 + 0.50 * i, GRID) for i in range(len(sides["bottom"]))]
        for bp, xb in zip(sides["bottom"], xs_bot):
            yb_slant = -max(0.0, 0.5 * (1.0 - xb))
            ops.append(symbol_create_line("device", "drawing", [(xb, yb_slant), (xb, -1.25)]))
            ops.append(symbol_create_pin(bp["name"], xb, -1.25, direction=bp["direction"],
                                         label_x=xb + 0.08, label_y=-1.12, label_justification="centerRight", label_rotation="R90"))

        ops.append(symbol_create_instance_label(x_l, 1.32))
        ops.append(symbol_create_logical_label(-0.35, 0.0))
        ops.append(symbol_create_selection_box(x_pl, -1.25, x_pr, 1.25))
        ops.append(symbol_set_term_order(term_order))
        ops.append(symbol_check())
        return arch, ops

    # ---- Archetype Group C: publication-style macro frames with Custom Internal Pictograms ----
    n_lr = max(len(sides["left"]), len(sides["right"]), 2)
    n_tb = max(len(sides["top"]), len(sides["bottom"]), 1)
    step_y = 0.375 if n_lr <= 7 else 0.25
    step_x = 0.50

    half_h = max(0.75, snap(0.5 * (n_lr - 1) * step_y + 0.375, GRID))
    max_lbl_l = max((len(t["name"]) for t in sides["left"]), default=2)
    max_lbl_r = max((len(t["name"]) for t in sides["right"]), default=2)
    min_w_for_pins = snap(0.5 * (n_tb - 1) * step_x + 0.625, GRID)
    min_w_for_text = snap(0.045 * (max_lbl_l + max_lbl_r) + 0.85, GRID)
    half_w = max(1.00, min_w_for_pins, min_w_for_text)
    if arch in ("vco", "cp", "summer", "lpf"):
        half_w = max(half_w, 1.25)
        half_h = max(half_h, 0.875)

    stub = 0.375
    ops.append(symbol_create_rect("device", "drawing", -half_w, -half_h, half_w, half_h))

    # Draw distinctive center pictogram on ("device", "drawing")
    if arch == "vco":
        tag_txt = "QVCO" if "q" in cell.lower() or len(sides["right"]) >= 2 else "VCO"
        ops.append(symbol_create_ellipse("device", "drawing", -0.38, 0.02, 0.38, 0.78))
        ops.append(symbol_create_line("device", "drawing", _sine_points(0.0, 0.48, 0.22, 0.11)))
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.24, tag_txt, "centerCenter", "R0", "stick", 0.11))
        # Diagonal tuning arrow across oscillator circle
        ops.append(symbol_create_line("device", "drawing", [(-0.32, 0.08), (0.34, 0.74)]))
        ops.append(symbol_create_line("device", "drawing", [(0.20, 0.74), (0.34, 0.74), (0.34, 0.60)]))
    elif arch == "cp":
        # Two stacked IEEE current-source circles + internal downward current arrows + output T-switch
        ops.append(symbol_create_ellipse("device", "drawing", -0.22, 0.10, 0.22, 0.54))
        ops.append(symbol_create_line("device", "drawing", [(0.0, 0.46), (0.0, 0.18)]))
        ops.append(symbol_create_line("device", "drawing", [(-0.07, 0.26), (0.0, 0.18), (0.07, 0.26)]))
        ops.append(symbol_create_ellipse("device", "drawing", -0.22, -0.54, 0.22, -0.10))
        ops.append(symbol_create_line("device", "drawing", [(0.0, -0.18), (0.0, -0.46)]))
        ops.append(symbol_create_line("device", "drawing", [(-0.07, -0.38), (0.0, -0.46), (0.07, -0.38)]))
        ops.append(symbol_create_label("device", "drawing", 0.48, 0.08, "CP", "centerCenter", "R0", "stick", 0.13))
    elif arch == "summer":
        ops.append(symbol_create_ellipse("device", "drawing", -0.35, -0.25, 0.35, 0.45))
        ops.append(symbol_create_line("device", "drawing", [(0.14, 0.28), (-0.14, 0.28), (0.04, 0.10), (-0.14, -0.08), (0.14, -0.08)]))
    elif arch == "pfd":
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.12, "PFD", "centerCenter", "R0", "stick", 0.14))
    elif arch == "lpf":
        lbl = "P / I" if "dualpath" in cell.lower() else "LPF"
        sub = "Rp||Cp + Ci" if "dualpath" in cell.lower() else "R+C1||C2"
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.22, lbl, "centerCenter", "R0", "stick", 0.13))
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.02, sub, "centerCenter", "R0", "stick", 0.09))
    elif arch == "div":
        lbl = "DIV 2/3" if "23" in cell.lower() else ("MMD /N" if "mmd" in cell.lower() else "DIV /N")
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.12, lbl, "centerCenter", "R0", "stick", 0.13))
    elif arch == "dff":
        lbl = "DFF-R" if cell.lower().endswith("_r") else "DFF"
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.12, lbl, "centerCenter", "R0", "stick", 0.13))
    else:
        short = cell.split("_")[-1].upper()[:8]
        ops.append(symbol_create_label("device", "drawing", 0.0, 0.12, short, "centerCenter", "R0", "stick", 0.13))

    # Place LEFT pins (+ automatic clock `>` chevron on clock inputs!)
    ys_l = _spread_centered(len(sides["left"]), step=step_y)
    for t, y in zip(sides["left"], ys_l):
        ops.append(symbol_create_line("device", "drawing", [(-half_w - stub, y), (-half_w, y)]))
        is_clk = bool(_CLK_RE.match(t["name"]))
        if is_clk:
            ops.append(symbol_create_line("device", "drawing", [(-half_w, y + 0.09), (-half_w + 0.15, y), (-half_w, y - 0.09)]))
        lx = -half_w + (0.20 if is_clk else 0.08)
        ops.append(symbol_create_pin(t["name"], -half_w - stub, y, direction=t["direction"],
                                     label_x=lx, label_y=y, label_justification="centerLeft"))

    # Place RIGHT pins
    ys_r = _spread_centered(len(sides["right"]), step=step_y)
    for t, y in zip(sides["right"], ys_r):
        ops.append(symbol_create_line("device", "drawing", [(half_w, y), (half_w + stub, y)]))
        ops.append(symbol_create_pin(t["name"], half_w + stub, y, direction=t["direction"],
                                     label_x=half_w - 0.08, label_y=y, label_justification="centerRight"))

    # Place TOP pins (Power + Current-Source Inputs, spaced by step_x = 0.50 -> zero collision!)
    xs_t = list(reversed(_spread_centered(len(sides["top"]), step=step_x)))
    for t, x in zip(sides["top"], xs_t):
        ops.append(symbol_create_line("device", "drawing", [(x, half_h), (x, half_h + stub)]))
        # Vertical R270 label inside top edge when >=2 top pins so long names like IBIAS_PROP never touch!
        if len(sides["top"]) >= 2:
            ops.append(symbol_create_pin(t["name"], x, half_h + stub, direction=t["direction"],
                                         label_x=x, label_y=half_h - 0.08, label_justification="centerLeft", label_rotation="R270"))
        else:
            ops.append(symbol_create_pin(t["name"], x, half_h + stub, direction=t["direction"],
                                         label_x=x, label_y=half_h - 0.14, label_justification="centerCenter"))

    # Place BOTTOM pins (GND + Current-Source Outputs/Sinks, spaced by step_x = 0.50!)
    xs_b = list(reversed(_spread_centered(len(sides["bottom"]), step=step_x)))
    for t, x in zip(sides["bottom"], xs_b):
        ops.append(symbol_create_line("device", "drawing", [(x, -half_h - stub), (x, -half_h)]))
        if len(sides["bottom"]) >= 2:
            ops.append(symbol_create_pin(t["name"], x, -half_h - stub, direction=t["direction"],
                                         label_x=x, label_y=-half_h + 0.08, label_justification="centerRight", label_rotation="R270"))
        else:
            ops.append(symbol_create_pin(t["name"], x, -half_h - stub, direction=t["direction"],
                                         label_x=x, label_y=-half_h + 0.14, label_justification="centerCenter"))

    ops.append(symbol_create_instance_label(-half_w, half_h + stub + 0.08))
    ops.append(symbol_create_logical_label(0.0, -0.32 if arch != "cp" else -0.68))
    ops.append(symbol_create_selection_box(-half_w - stub, -half_h - stub, half_w + stub, half_h + stub))
    ops.append(symbol_set_term_order(term_order))
    ops.append(symbol_check())
    return arch, ops


def generate_smart_symbol(
    client,
    lib: str,
    cell: str,
    *,
    schematic_view: str = "schematic",
    symbol_view: str = "symbol",
    style: str = "auto",
    top_pins: Iterable[str] | None = None,
    bottom_pins: Iterable[str] | None = None,
    left_pins: Iterable[str] | None = None,
    right_pins: Iterable[str] | None = None,
) -> dict:
    """Read real terminals from `lib/cell/schematic` and create a publication-grade `symbol` view."""
    skill_terms = f'''
let((cv out)
  cv = dbOpenCellViewByType("{vb.skill_escape(lib)}" "{vb.skill_escape(cell)}" "{vb.skill_escape(schematic_view)}" "schematic" "r")
  unless(cv error("cannot open schematic to read terminals"))
  out = mapcar(lambda((tm) sprintf(nil "{{\\"name\\":\\"%s\\",\\"direction\\":\\"%s\\"}}" tm~>name tm~>direction)) cv~>terminals)
  dbClose(cv)
  sprintf(nil "[%s]" buildString(out ","))
)
'''
    r = vb.run_skill_safe(client, skill_terms)
    raw = (r.output or "").strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = json.loads(raw)
    terminals = json.loads(raw)
    if not terminals:
        raise RuntimeError(f"Schematic {lib}/{cell}/{schematic_view} has zero terminals")

    arch, ops = build_symbol_skill_ops(
        cell, terminals, style=style,
        top_pins=top_pins, bottom_pins=bottom_pins, left_pins=left_pins, right_pins=right_pins,
    )
    with client.symbol.create(lib, cell, view=symbol_view) as sym:
        for op in ops:
            sym.add(op)
    ports = client.symbol.read_ports(lib, cell, view=symbol_view)
    ports["archetype"] = arch
    return ports


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--cell", required=True)
    ap.add_argument("--style", default="auto",
                    choices=["auto", "inv", "buf", "nand", "and", "nor", "or", "ota", "slicer",
                             "ctle", "cp", "vco", "summer", "pfd", "div", "dff", "lpf", "box"])
    ap.add_argument("--top-pins", help="comma-separated pin names forced to TOP")
    ap.add_argument("--bottom-pins", help="comma-separated pin names forced to BOTTOM")
    ap.add_argument("--left-pins", help="comma-separated pin names forced to LEFT")
    ap.add_argument("--right-pins", help="comma-separated pin names forced to RIGHT")
    ap.add_argument("--profile", "-p", default=None)
    a = ap.parse_args(argv)

    split_csv = lambda s: [x.strip() for x in s.split(",") if x.strip()] if s else None
    client = vb.get_client(profile=a.profile)
    info = generate_smart_symbol(
        client, a.lib, a.cell, style=a.style,
        top_pins=split_csv(a.top_pins), bottom_pins=split_csv(a.bottom_pins),
        left_pins=split_csv(a.left_pins), right_pins=split_csv(a.right_pins),
    )
    print(f"SYMBOL_OK {a.lib}/{a.cell} style={info['archetype']} terms={[t['name'] for t in info['terms']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
