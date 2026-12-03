"""Composable, non-rigid Python building blocks for Virtuoso & Spectre automation.

Import these helpers in custom AI-generated Python scripts whenever you want
tested Maestro/Spectre primitives (on the tested release, see SKILL.md) without reinventing boilerplate,
while retaining full freedom to customize topologies, analyses, corners, or SKILL.
"""

from __future__ import annotations

import math
import re
import sys
import uuid
from pathlib import Path
from typing import Any


def ensure_bridge_importable() -> None:
    try:
        import virtuoso_bridge  # noqa: F401
        return
    except ImportError:
        pass
    toolkit_rec = Path.home() / ".virtuoso-bridge" / "toolkit_dir.txt"
    if toolkit_rec.exists():
        tk = Path(toolkit_rec.read_text(encoding="utf-8", errors="replace").strip())
        sp = tk / "virtuoso-bridge-lite" / ".venv" / "Lib" / "site-packages"
        if sp.is_dir() and str(sp) not in sys.path:
            sys.path.insert(0, str(sp))
            return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _paths import bridge_python_hint

    raise ImportError("Cannot import virtuoso_bridge. Run with " + bridge_python_hint())


def get_client(profile: str | None = None):
    ensure_bridge_importable()
    from virtuoso_bridge import VirtuosoClient

    return VirtuosoClient.from_env(profile=profile) if profile else VirtuosoClient.from_env()


def skill_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
    )


def run_skill_safe(client, code: str, *, timeout: int = 30) -> Any:
    """Execute SKILL and enrich undefined-function / arg-error diagnostics via live skill-find."""
    res = client.execute_skill(code, timeout=timeout)
    if not res.errors:
        return res
    err_text = " | ".join(res.errors)
    m_undef = re.search(r"undefined function[\"'\s:-]+([A-Za-z0-9_]+)", err_text)
    if m_undef:
        fn = m_undef.group(1)
        try:
            hits = client.find_skill(fn[:8], mode="prefix", limit=10)
            res.warnings.append(f"SKILL hint for '{fn}': {hits}")
        except Exception:
            pass
    m_arg = re.search(r"([A-Za-z0-9_]+):\s*too (?:few|many) arguments", err_text)
    if m_arg:
        fn = m_arg.group(1)
        try:
            sig = client.execute_skill(f"errset(arglist('{fn}))").output
            res.warnings.append(f"SKILL arglist('{fn}) => {sig}")
        except Exception:
            pass
    return res


_ENG = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
_ENG_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]*)\s*$")


def _skill_list(text: str | None):
    """Printed SKILL list -> nested Python lists (strings, floats, None for nil, True for t). No bridge needed."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    from results_to_csv import parse_skill_list

    try:
        return parse_skill_list(text or "")
    except (IndexError, ValueError):
        return None


def eng_number(text: Any) -> float | None:
    """'480n' -> 4.8e-07, '5.76u' -> 5.76e-06, '1meg' -> 1e6; None if the text is not a plain number."""
    m = _ENG_RE.match(str(text))
    if not m:
        return None
    base, suffix = float(m.group(1)), m.group(2)
    if suffix.lower().startswith("meg"):
        return base * 1e6
    if not suffix:
        return base
    return base * _ENG[suffix[0]] if suffix[0] in _ENG else None


def same_cdf_value(requested: Any, stored: Any) -> bool:
    """Equal as numbers ('180n' == '180.0n' == 1.8e-07) or, for names and expressions, as exact text."""
    a, b = eng_number(requested), eng_number(stored)
    if a is not None and b is not None:
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-30)
    return str(requested).strip() == str(stored).strip()


def read_cdf_values(client, lib: str, cell: str, inst_name: str, names: list[str]) -> dict[str, str]:
    """Stored CDF values of one schematic instance (read-only), as text."""
    wanted = " ".join(f'"{skill_escape(n)}"' for n in names)
    res = client.execute_skill(
        f'''
let((cv inst cdf)
  cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "schematic" "schematic" "r")
  inst = car(setof(x cv~>instances x~>name == "{skill_escape(inst_name)}"))
  unless(inst error("Instance not found"))
  cdf = cdfGetInstCDF(inst)
  mapcar(lambda((n) list(n when(get(cdf n) sprintf(nil "%L" get(cdf n)~>value)))) list({wanted}))
)
'''
    )
    if res.errors:
        raise RuntimeError(f"read_cdf_values failed for {inst_name}: {res.errors}")
    out: dict[str, str] = {}
    for entry in _skill_list(res.output) or []:
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
            out[entry[0]] = "" if entry[1] is None else str(entry[1]).strip().strip('"')
    return out


def set_cdf_params(
    client,
    lib: str,
    cell: str,
    inst_name: str,
    params: dict[str, str],
    *,
    run_callbacks: bool = True,
    verify: bool = True,
) -> dict[str, str]:
    """Set CDF parameters on any schematic instance headlessly (no GUI window required).

    Validates parameter names against the live instance CDF, optionally fires
    CDF callbacks in order, runs schCheck + dbSave, then reads the instance back
    and returns the values that are really stored.

    A PDK callback can overwrite a value you set (many kits derive the total width
    from finger width x fingers, or snap sizes to a grid). With verify=True (default)
    that raises ValueError naming the requested and the stored value, so a wrong size
    never reaches the simulation unnoticed. The values are already saved at that
    point: set the parameter the callback derives from and call again.
    """
    ensure_bridge_importable()
    from virtuoso_bridge.virtuoso.schematic.params import (
        _read_instance_cdf,
        _resolve_instance_master,
        _run_batched_param_update,
    )

    if not params:
        return {}
    inst_lib, inst_cell = _resolve_instance_master(client, lib, cell, inst_name)
    cdf = _read_instance_cdf(client, lib, cell, inst_name)
    unknown = sorted(k for k in params if k not in cdf)
    if unknown:
        valid = sorted(cdf.keys())
        raise ValueError(
            f"{inst_lib}/{inst_cell} ({inst_name}) has no CDF parameter(s) {unknown}. "
            f"Available: {valid}"
        )
    str_params = {k: str(v) for k, v in params.items()}
    if run_callbacks:
        _run_batched_param_update(client, lib, cell, inst_name, str_params)
        stored = read_cdf_values(client, lib, cell, inst_name, list(str_params))
        changed = {k: (v, stored.get(k)) for k, v in str_params.items() if not same_cdf_value(v, stored.get(k))}
        if changed and verify:
            detail = "; ".join(f"{k}: requested {req!r}, stored {got!r}" for k, (req, got) in changed.items())
            raise ValueError(
                f"{inst_lib}/{inst_cell} ({inst_name}): a CDF callback changed the value(s) you set -> {detail}. "
                "The stored values are saved. Read the CDF prompts (inspect_cell_info.py --cell <device> --sizing) "
                "and set the parameter the callback derives from, e.g. finger width and finger count instead of "
                "the total width."
            )
        return stored

    assigns = " ".join(
        f'let((p) p = cdfFindParamByName(cdf "{skill_escape(k)}") when(p p~>value = "{skill_escape(v)}"))'
        for k, v in str_params.items()
    )
    skill = f'''
let((cv inst cdf)
  cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "schematic" nil "a")
  inst = car(setof(x cv~>instances x~>name == "{skill_escape(inst_name)}"))
  unless(inst error("Instance not found"))
  cdf = cdfGetInstCDF(inst)
  {assigns}
  schCheck(cv)
  dbSave(cv)
  dbClose(cv)
  t
)
'''
    res = client.execute_skill(skill)
    if res.errors:
        raise RuntimeError(f"set_cdf_params failed: {res.errors}")
    return str_params


def generate_symbol(
    client,
    lib: str,
    cell: str,
    *,
    schematic_view: str = "schematic",
    style: str = "auto",
    top_pins=None,
    bottom_pins=None,
    left_pins=None,
    right_pins=None,
) -> dict:
    """First-pass publication-grade symbol generator (`style='auto'` uses `symbol_gen.py`; `style='plain'` uses Cadence box).

    Default `style='auto'` places Power + Current-Source Inputs on TOP, Ground + Current-Source Sinks on BOTTOM,
    Data/Clk/Ctrl inputs on LEFT, Outputs on RIGHT, and draws standard archetypes (inv, nand, ota, slicer, ctle,
    cp, vco, summer, pfd, div, dff, lpf, box) on the very first pass.
    """
    if style != "plain":
        import symbol_gen as _sg
        return _sg.generate_smart_symbol(
            client, lib, cell, schematic_view=schematic_view, style=style,
            top_pins=top_pins, bottom_pins=bottom_pins, left_pins=left_pins, right_pins=right_pins,
        )
    res = client.execute_skill(
        f'''
let((pinList ok)
  pinList = schSchemToPinList("{skill_escape(lib)}" "{skill_escape(cell)}" "{skill_escape(schematic_view)}")
  unless(pinList error("schSchemToPinList returned nil"))
  ok = schPinListToSymbol("{skill_escape(lib)}" "{skill_escape(cell)}" "symbol" pinList)
  list(ok pinList)
)
'''
    )
    if res.errors:
        raise RuntimeError(f"generate_symbol failed: {res.errors}")
    return client.symbol.read_ports(lib, cell)


def set_lvs_ignore_cap(client, lib: str, cell: str, inst_name: str, cap_val: str) -> None:
    """Configure an `analogLib/cap` instance on a critical DUT node as an LVS-ignored parasitic estimate (`lvsIgnore=t`).

    Spectre includes `c = cap_val` in pre-layout DC/AC/Tran/PSS/PNoise so bandwidth, VCO frequency, and phase margin
    reflect realistic layout routing capacitance to ground, while Calibre/PVS/Assura LVS (`auCdl`) ignores the instance.
    """
    skill = f'''
let((cv inst cdf pC pIgn)
  cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "schematic" "" "a")
  unless(cv error("cannot open schematic"))
  inst = dbFindAnyInstByName(cv "{skill_escape(inst_name)}")
  unless(inst dbClose(cv) error("instance not found: {skill_escape(inst_name)}"))
  cdf = cdfGetInstCDF(inst)
  pC = cdfFindParamByName(cdf "c")
  when(pC pC~>value = "{skill_escape(str(cap_val))}")
  pIgn = cdfFindParamByName(cdf "lvsIgnore")
  if(pIgn then pIgn~>value = t else dbReplaceProp(inst "lvsIgnore" "boolean" t))
  dbSave(cv)
  dbClose(cv)
  t
)
'''
    run_skill_safe(client, skill)


def label_wires_clean(
    client,
    lib: str,
    cell: str,
    inst_pin_to_net: dict[tuple[str, str], str],
):
    """Attach wire labels directly to existing wire figures (avoids Floating net stub warnings)."""
    cond_clauses = " ".join(
        f'(exists(t1 fig~>net~>instTerms t1~>inst~>name == "{skill_escape(iname)}" && t1~>name == "{skill_escape(pname)}") '
        f'schCreateWireLabel(cv fig centerBox(fig~>bBox) "{skill_escape(net)}" "centerCenter" "R0" "stick" 0.0625 nil))'
        for (iname, pname), net in inst_pin_to_net.items()
    )
    skill = f'''
let((cv)
  cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "schematic" nil "a")
  foreach(fig cv~>shapes
    when(fig~>objType == "line" && fig~>net
      cond({cond_clauses})
    )
  )
  schCheck(cv)
  dbSave(cv)
  dbClose(cv)
  t
)
'''
    res = client.execute_skill(skill)
    if res.errors:
        raise RuntimeError(f"label_wires_clean failed: {res.errors}")
    return client.schematic.check_and_save(lib, cell)


def read_all_term_xy(
    client,
    lib: str,
    cell: str,
    *,
    view: str = "schematic",
) -> dict[str, dict[str, list[float]]]:
    """Read exact transformed terminal center [x, y] of every instance in a schematic.

    Works across any PDK symbol and any orientation (R0, MY, MX, R90, R180, R270),
    eliminating manual pin-offset arithmetic before drawing orthogonal polylines.
    """
    import json as _json

    skill_json = f'''
let((cv parts instParts p fig bb cx cy)
  cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "{skill_escape(view)}" "schematic" "r")
  unless(cv error("cannot open schematic"))
  parts = nil
  foreach(i cv~>instances
    instParts = nil
    foreach(tm i~>master~>terminals
      p = car(tm~>pins)
      fig = when(p car(p~>figs))
      bb = when(fig dbTransformBBox(fig~>bBox i~>transform))
      when(bb
        cx = (xCoord(car(bb)) + xCoord(cadr(bb))) / 2.0
        cy = (yCoord(car(bb)) + yCoord(cadr(bb))) / 2.0
        instParts = cons(sprintf(nil "\\"%s\\":[%.6f,%.6f]" tm~>name cx cy) instParts)
      )
    )
    parts = cons(sprintf(nil "\\"%s\\":{{%s}}" i~>name buildString(instParts ",")) parts)
  )
  dbClose(cv)
  sprintf(nil "{{%s}}" buildString(parts ","))
)
'''
    rj = run_skill_safe(client, skill_json)
    txt = (rj.output or "").strip()
    if txt.startswith('"') and txt.endswith('"'):
        txt = _json.loads(txt)
    return _json.loads(txt)


def wire_and_glued_label(
    points: list[tuple[float, float]],
    net_name: str,
    lx: float,
    ly: float,
    *,
    just: str = "lowerCenter",
    rot: str = "R0",
    height: float = 0.0625,
    cv_expr: str = "cv",
) -> str:
    """Draw a multi-vertex orthogonal polyline AND glue a wire label onto the wire object.

    Keep (lx, ly) directly ON one of the wire segments and use just='lowerCenter' (horizontal)
    or 'centerRight'/'centerLeft' (vertical) so Cadence glues the label with 0 warnings.
    Do NOT add a separate wire label on nets that already have a schematic pin.
    """
    clean_pts: list[tuple[float, float]] = []
    for x, y in points:
        pt = (float(x), float(y))
        if clean_pts and abs(clean_pts[-1][0] - pt[0]) < 1e-6 and abs(clean_pts[-1][1] - pt[1]) < 1e-6:
            continue
        if len(clean_pts) >= 2:
            p0, p1 = clean_pts[-2], clean_pts[-1]
            same_x = abs(p0[0] - p1[0]) < 1e-6 and abs(p1[0] - pt[0]) < 1e-6
            same_y = abs(p0[1] - p1[1]) < 1e-6 and abs(p1[1] - pt[1]) < 1e-6
            if same_x or same_y:
                clean_pts[-1] = pt
                continue
        clean_pts.append(pt)
    if len(clean_pts) < 2:
        raise ValueError(f"wire_and_glued_label({net_name!r}) requires >=2 distinct points; got {points!r}")
    pts_skill = "list(" + " ".join(f"list({x:g} {y:g})" for x, y in clean_pts) + ")"
    return (
        "let((rbW rbWObj) "
        f'rbW = schCreateWire({cv_expr} "draw" "full" {pts_skill} 0 0 0 nil nil) '
        "rbWObj = if(listp(rbW) car(rbW) rbW) "
        f'when(rbWObj schCreateWireLabel({cv_expr} rbWObj list({lx:g} {ly:g}) '
        f'"{skill_escape(net_name)}" "{skill_escape(just)}" "{skill_escape(rot)}" "stick" {height:g} nil)))'
    )


def open_and_fit_schematic(
    client,
    lib: str,
    cell: str,
    *,
    view: str = "schematic",
    mode: str = "r",
    bbox_px: tuple[int, int, int, int] = (60, 50, 1820, 1020),
    zoom_fill: float = 0.95,
) -> int:
    """Show a schematic, symbol, layout, or maestro view on VNC, resize, flush X11, and fit.

    A window that already shows this cellview is used as it is: it is not closed and its edit mode is not changed
    (it may be the window the user is working in). Otherwise the view is opened read-only ('r') by default.
    """
    import time as _time

    eff_mode = "a" if str(mode).lower() == "a" else "r"
    if eff_mode == "r":
        # No window on it yet: a cellview that a script left open in 'a' without changes is reopened in 'r' first
        # (no popup when !cv~>modified), then the read-only window is opened.
        run_skill_safe(
            client,
            f'let((cv wcv shown) cv = dbFindOpenCellView(ddGetObj("{skill_escape(lib)}") "{skill_escape(cell)}" "{skill_escape(view)}") '
            f'when(cv foreach(win hiGetWindowList() wcv = car(errset(geGetWindowCellView(win))) when(wcv == cv shown = t))) '
            f'unless(shown '
            f'when(cv && cv~>mode != "r" && !cv~>modified dbReopen(cv "r")) '
            f'geOpen(?lib "{skill_escape(lib)}" ?cell "{skill_escape(cell)}" ?view "{skill_escape(view)}" ?mode "r")) '
            f'shown)',
        )
    else:
        client.open_window(lib, cell, view=view)

    wins = client.list_windows()
    matches = [int(w["num"]) for w in wins if cell in w.get("name", "")]
    if not matches:
        raise RuntimeError(f"Could not find opened window for {lib}/{cell}/{view}")
    wnum = matches[-1]
    x1, y1, x2, y2 = bbox_px
    run_skill_safe(
        client,
        f"let((w) w = window({wnum}) when(w hiSetCurrentWindow(w) "
        f"hiResizeWindow(w list({x1}:{y1} {x2}:{y2})) hiRaiseWindow(w) hiFlush()))",
    )
    _time.sleep(0.25)
    if view in ("schematic", "symbol"):
        run_skill_safe(
            client,
            f"let((w) w = window({wnum}) when(w hiSetCurrentWindow(w) "
            f"schZoomFit(1.0 {zoom_fill:g} w) hiRedraw(w) hiFlush()))",
        )
    return wnum


def export_view_image(
    client,
    lib: str,
    cell: str,
    out_png: str | Path,
    *,
    view: str = "schematic",
    width: int = 2400,
    theme: str = "cad",
    hide_grid: bool = False,
) -> Path:
    """Export a high-resolution lossless PNG of a Virtuoso schematic, symbol, or layout WITHOUT hijacking VNC!

    - Primary visual verification path: uses Virtuoso's native `hiExportImage(?exportRegion 'entireDesign)`
      to rasterize the ENTIRE design at crisp `width` px regardless of zoom level.
    - Zero workspace disruption: if `lib/cell/view` is already open in a window, exports directly from that
      window ID without raising, resizing, or stealing focus. Otherwise, opens a temporary read-only ('r')
      window, exports in <0.15 s, and immediately closes the temporary window so zero stray windows or
      `.cdslck` locks remain.
    - `theme="cad"` keeps full-color dark CAD layers; `theme="paper"` exports crisp black-on-white bicolor
      suitable for publication documentation (and automatically hides grid/axes).
    """
    import uuid as _uuid

    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    remote_png = f"/tmp/vb_export_{_uuid.uuid4().hex}.png"
    esc_lib = skill_escape(lib)
    esc_cell = skill_escape(cell)
    esc_view = skill_escape(view)
    esc_file = skill_escape(remote_png)

    use_paper = str(theme).strip().lower() in {"paper", "white", "bicolor", "print"}
    do_hide_grid = hide_grid or use_paper
    win_props = ' ?windowProps list(list("drawAxesOn" nil) list("drawGridOn" nil))' if do_hide_grid else ""
    color_opts = ' ?colorType \'biColor ?bgColor "white" ?fgColor "black"' if use_paper else ""

    skill = f'''
let((dd existingWin tmpWin targetWin ok errMsg)
  unless(isCallable('hiExportImage)
    error("hiExportImage is unavailable in this Virtuoso version; fall back to noVNC read-only inspection"))
  dd = ddGetObj("{esc_lib}" "{esc_cell}" "{esc_view}")
  unless(dd error("cellView does not exist: {esc_lib}/{esc_cell}/{esc_view}"))
  existingWin = nil
  foreach(w hiGetWindowList()
    let((wcv)
      wcv = car(errset(geGetWindowCellView(w)))
      when(wcv && wcv~>libName == "{esc_lib}" && wcv~>cellName == "{esc_cell}" && wcv~>viewName == "{esc_view}"
        existingWin = w)))
  tmpWin = nil
  if(existingWin then
    targetWin = existingWin
  else
    tmpWin = deOpenCellView("{esc_lib}" "{esc_cell}" "{esc_view}" "" nil "r")
    unless(tmpWin
      tmpWin = geOpen(?lib "{esc_lib}" ?cell "{esc_cell}" ?view "{esc_view}" ?mode "r"))
    targetWin = tmpWin
  )
  unless(targetWin error("failed to open read-only window for hiExportImage"))
  hiFlush()
  ok = errset(
    hiExportImage(
      ?fileName "{esc_file}"
      ?window targetWin
      ?exportRegion 'entireDesign
      ?width {int(width)}
      ?keepAspect t{color_opts}{win_props}
    )
  )
  when(tmpWin errset(hiCloseWindow(tmpWin)))
  hiFlush()
  unless(ok && car(ok)
    errMsg = if(errset.errset sprintf(nil "%L" errset.errset) "hiExportImage returned nil")
    error(strcat("hiExportImage failed: " errMsg)))
  "{esc_file}"
)
'''
    run_skill_safe(client, skill, timeout=60)
    try:
        client.download_file(remote_png, out_path)
    finally:
        try:
            client.execute_skill(f'when(isFile("{esc_file}") deleteFile("{esc_file}"))')
        except Exception:
            pass
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise RuntimeError(f"Downloaded PNG is missing or empty: {out_path}")
    return out_path


def open_maestro_results_readonly(
    client,
    lib: str,
    tb_cell: str,
    *,
    view: str = "maestro",
    history: str | None = None,
    bbox_px: tuple[int, int, int, int] = (50, 45, 1840, 1030),
) -> dict[str, Any]:
    """Open a Maestro cellview in Read-Only ('r') GUI mode and switch directly to its Results tab on VNC.

    Use after a background Maestro simulation completes (and after closing any editable session so no '.cdslck'
    remains), letting the user browse PASS/FAIL scalar outputs and click waveform plots safely in read-only mode.
    """
    x1, y1, x2, y2 = bbox_px
    hist_arg = f'"{skill_escape(history)}"' if history else "nil"
    skill = f'''
let((win sess sdb hlist targetHist hsdb wnum)
  win = deOpenCellView("{skill_escape(lib)}" "{skill_escape(tb_cell)}" "{skill_escape(view)}" "" nil "r")
  unless(win error("deOpenCellView read-only failed for Maestro view"))
  wnum = hiGetWindowNum(win)
  errset(hiSetCurrentWindow(win))
  errset(hiResizeWindow(or(hiGetSessionWindow(win) win) list({x1}:{y1} {x2}:{y2})))
  errset(hiRaiseWindow(or(hiGetSessionWindow(win) win)))
  sess = axlGetWindowSession(win)
  when(sess
    sdb = axlGetMainSetupDB(sess)
    hlist = cadr(axlGetHistory(sdb))
    targetHist = if({hist_arg} {hist_arg} car(last(hlist)))
    when(targetHist
      hsdb = axlGetHistoryEntry(sdb targetHist)
      when(hsdb errset(axlViewHistoryResults(sess hsdb)))
    )
  )
  hiFlush()
  sprintf(nil "{{\\"window\\":%d,\\"session\\":\\"%s\\",\\"history\\":\\"%s\\"}}"
    (wnum || 0) (sess || "") (targetHist || ""))
)
'''
    res = run_skill_safe(client, skill, timeout=60)
    raw = (res.output or "").strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = json.loads(raw)
    return json.loads(raw) if raw.startswith("{") else {"raw": raw}


def add_schematic_note(
    client,
    lib: str,
    cell: str,
    x: float,
    y: float,
    text: str,
    *,
    view: str = "schematic",
    height: float = 0.125,
    font: str = "roman",
    just: str = "lowerLeft",
) -> None:
    """Place a clean multi-line annotation note block on a schematic or testbench (paper-grade documentation)."""
    esc = skill_escape(text).replace("\n", "\\n")
    code = (
        f'let((cv) cv = dbOpenCellViewByType("{skill_escape(lib)}" "{skill_escape(cell)}" "{skill_escape(view)}" "" "a") '
        f'unless(cv error("cannot open schematic for note")) '
        f'schCreateNoteLabel(cv list({x:g} {y:g}) "{esc}" "{skill_escape(just)}" "R0" "{skill_escape(font)}" {height:g} "normalLabel") '
        f'dbSave(cv) dbClose(cv) t)'
    )
    run_skill_safe(client, code)


def read_maestro_corners_and_vars(
    client,
    lib: str,
    tb_cell: str,
    *,
    view: str = "maestro",
) -> dict[str, Any]:
    """Headlessly inspect tests, global variables, and defined corners of a Maestro view in read-only ('r') mode.

    Returns {"exists", "tests", "variables", "corners": {name: {var: value}}, "corner_models": {name: [(file, section)]},
    "corner_enabled": {name: bool}, "nominal_enabled": bool}. Only enabled model entries are listed.
    """
    exists = client.execute_skill(
        f'ddGetObj("{skill_escape(lib)}" "{skill_escape(tb_cell)}" "{skill_escape(view)}")'
    ).output
    if not exists or exists.strip() == "nil":
        return {"exists": False, "tests": [], "variables": {}, "corners": {}, "corner_models": {}, "corner_enabled": {},
                "nominal_enabled": False}

    res = run_skill_safe(
        client,
        f'''
let((sess sdb tests vnames vars cnames corners ch cvars cmods mh nom)
  sess = maeOpenSetup("{skill_escape(lib)}" "{skill_escape(tb_cell)}" "{skill_escape(view)}" ?mode "r")
  unless(sess error("maeOpenSetup read-only failed"))
  sdb = axlGetMainSetupDB(sess)
  tests = maeGetSetup(?session sess)
  vnames = cadr(axlGetVars(sdb))
  vars = mapcar(lambda((vn) list(vn axlGetVarValue(axlGetVar(sdb vn)))) vnames)
  cnames = cadr(axlGetCorners(sdb))
  corners = mapcar(lambda((cn)
    ch = axlGetCorner(sdb cn)
    cvars = mapcar(lambda((vn) list(vn axlGetVarValue(axlGetVar(ch vn)))) cadr(axlGetVars(ch)))
    cmods = nil
    foreach(mn cadr(axlGetModels(ch))
      mh = axlGetModel(ch mn)
      when(axlGetEnabled(mh) cmods = cons(list(axlGetModelFile(mh) axlGetModelSection(mh)) cmods)))
    list(cn cvars reverse(cmods) if(axlGetEnabled(ch) "on" "off"))
  ) cnames)
  nom = if(car(errset(axlGetNominalCornerEnabled(sdb))) "on" "off")
  maeCloseSession(?session sess)
  list(tests vars corners nom)
)
''',
        timeout=60,
    )
    if res.errors:
        raise RuntimeError(f"read_maestro_corners_and_vars failed: {res.errors}")
    parsed = _skill_list(res.output) or [[], [], []]
    tests_l = [str(t) for t in (parsed[0] or []) if isinstance(t, str)] if len(parsed) > 0 else []
    vars_d = {
        str(p[0]): ("" if p[1] is None else str(p[1]))
        for p in (parsed[1] or [])
        if isinstance(p, list) and len(p) >= 2
    } if len(parsed) > 1 else {}
    corners_d: dict[str, dict[str, str]] = {}
    models_d: dict[str, list[tuple[str, str]]] = {}
    enabled_d: dict[str, bool] = {}
    if len(parsed) > 2:
        for c_entry in (parsed[2] or []):
            if isinstance(c_entry, list) and len(c_entry) >= 2 and isinstance(c_entry[0], str):
                corners_d[c_entry[0]] = {
                    str(vp[0]): ("" if vp[1] is None else str(vp[1]))
                    for vp in (c_entry[1] or [])
                    if isinstance(vp, list) and len(vp) >= 2
                }
                models_d[c_entry[0]] = [
                    (str(mp[0]), "" if len(mp) < 2 or mp[1] is None else str(mp[1]))
                    for mp in ((c_entry[2] if len(c_entry) > 2 else None) or [])
                    if isinstance(mp, list) and mp and mp[0] is not None
                ]
                enabled_d[c_entry[0]] = len(c_entry) < 4 or c_entry[3] != "off"
    return {"exists": True, "tests": tests_l, "variables": vars_d, "corners": corners_d, "corner_models": models_d,
            "corner_enabled": enabled_d, "nominal_enabled": len(parsed) > 3 and parsed[3] == "on"}


_INCLUDE_LINE = re.compile(r'include\s+"([^"]+)"(?:\s+section\s*=\s*([^\s"]+))?')
# SKILL: names in `others` of the enabled corners that have no enabled model file (they depend on the models of the test)
_BARE_CORNERS = ('setof(n others progn(oc = axlGetCorner(sdb n) '
                 'axlGetEnabled(oc) && !exists(mn cadr(axlGetModels(oc)) axlGetEnabled(axlGetModel(oc mn)))))')


def corner_models(entry: dict, model_file: str | None = None) -> list[tuple[str, str]]:
    """(model file, section) pairs of one corner entry of a `netlist_tool.py pvt17` matrix.

    Accepts "models": [[file, section], ...], or "add_include": ['include "file" section=x', ...],
    or "section": "x" together with model_file (a PDK with one model file for all devices).
    """
    if entry.get("models"):
        return [(str(m[0]), "" if len(m) < 2 or m[1] is None else str(m[1])) for m in entry["models"]]
    lines = entry.get("add_include") or []
    out = [(m.group(1), m.group(2) or "") for m in (_INCLUDE_LINE.search(ln) for ln in ([lines] if isinstance(lines, str) else lines)) if m]
    if not out and entry.get("section"):
        if not model_file:
            raise ValueError('this corner names only a "section": also give the model file (model_file= / --model-file)')
        out.append((str(model_file), str(entry["section"])))
    return out


def setup_maestro_corners(
    client,
    lib: str,
    tb_cell: str,
    test_name: str,
    corners: dict[str, dict],
    *,
    model_file: str | None = None,
    enabled: list[str] | None = None,
    disable_nominal: bool = True,
    clear_test_models: bool | None = None,
    disable_others: bool = False,
    view: str = "maestro",
) -> dict[str, Any]:
    """Write a PVT corner table into an existing Maestro view and read it back (checked on the tested release, no window opens).

    corners: the JSON written by `netlist_tool.py pvt17` — {name: {"temp": 85, "params": {"VDD": "1.0"},
             "add_include": ['include "<file>" section=<s>', ...] | "section": "<s>" | "models": [[file, section], ...]}}.
    enabled: corner names to switch on (default: all of them); the others are written but left off.
    Each corner gets the simulator temperature, its variable values and its own complete model list (an old model list
    of a corner with the same name is replaced). Because every corner then carries its models, the model files of the
    test itself are cleared and the empty Nominal column is switched off (clear_test_models=False / disable_nominal=False
    keep them). Corners that are not in `corners` are left alone, or switched off with disable_others=True.
    Nothing is written (RuntimeError) when an enabled corner that is not in `corners` has no model files of its own:
    it runs on the model files of the test, which this call would clear. Choose disable_others=True,
    clear_test_models=False, or add that corner to `corners`.
    Raises RuntimeError when the read-back differs from what was asked. The setup session is always closed.
    """
    if not corners:
        raise ValueError("corners is empty: build it with `netlist_tool.py pvt17 --rail VAR=NOM,LOW,HIGH ... --out corners17.json`")
    q = lambda s: f'"{skill_escape(str(s))}"'   # noqa: E731
    plan = {name: corner_models(entry, model_file) for name, entry in corners.items()}
    if clear_test_models is None:
        clear_test_models = all(plan.values())
    if clear_test_models and not disable_nominal:
        raise ValueError("the Nominal column has no model files once the test-level model files are cleared: "
                         "keep both (clear_test_models=False, --keep-test-models) or switch Nominal off")
    on = set(corners) if enabled is None else set(enabled)
    unknown = on - set(corners)
    if unknown:
        raise ValueError(f"enabled names not in corners: {sorted(unknown)}")

    body = []
    for name, entry in corners.items():
        body.append(f'ch = axlPutCorner(sdb {q(name)})')
        body.append(f'unless(integerp(ch) && plusp(ch) error("axlPutCorner failed: {skill_escape(name)}"))')
        if entry.get("temp") is not None:
            body.append(f'axlPutVar(ch "temperature" {q(entry["temp"])})')
        for var, value in (entry.get("params") or {}).items():
            body.append(f'axlPutVar(ch {q(var)} {q(value)})')
        if plan[name]:
            body.append('foreach(mn cadr(axlGetModels(ch)) mh = axlGetModel(ch mn) '
                        'unless(car(errset(axlRemoveElement(mh))) axlSetEnabled(mh nil)))')
        for idx, (path, section) in enumerate(plan[name], 1):
            tag = f"{path.replace(chr(92), '/').rsplit('/', 1)[-1]}:{idx}"
            body.append(f'mh = axlPutModel(ch {q(tag)})')
            body.append(f'axlSetModelFile(mh {q(path)})')
            if section:
                body.append(f'axlSetModelSection(mh {q(section)})')
            body.append('axlSetEnabled(mh t)')
        body.append(f'axlSetEnabled(ch {"t" if name in on else "nil"})')
    names = " ".join(q(n) for n in corners)
    skill = f'''
let((sess ok msg sdb ch mh prev others bare oc)
  sess = maeOpenSetup({q(lib)} {q(tb_cell)} {q(view)} ?mode "a")
  unless(sess error("maeOpenSetup failed"))
  ok = errset(progn(
    sdb = axlGetMainSetupDB(sess)
    unless(member({q(test_name)} maeGetSetup(?session sess)) error("test not in this Maestro view: {skill_escape(test_name)}"))
    others = setof(n cadr(axlGetCorners(sdb)) !member(n list({names})))
    bare = {_BARE_CORNERS if clear_test_models and not disable_others else 'nil'}
    if(bare then
      list("stopped" bare)
    else
      prev = car(errset(maeGetEnvOption({q(test_name)} ?option "modelFiles" ?session sess)))
      {f'maeSetEnvOption({q(test_name)} ?options list(list("modelFiles" nil)) ?session sess)' if clear_test_models else ''}
      {'axlSetNominalCornerEnabled(sdb nil)' if disable_nominal else ''}
      {'foreach(n others axlSetEnabled(axlGetCorner(sdb n) nil))' if disable_others else ''}
      {" ".join(body)}
      maeSaveSetup(?lib {q(lib)} ?cell {q(tb_cell)} ?view {q(view)} ?session sess)
      list(sprintf(nil "%L" prev) others))))
  msg = unless(ok sprintf(nil "%L" errset.errset))
  maeCloseSession(?session sess ?forceClose t)
  unless(ok error(strcat("corners not saved: " msg)))
  car(ok)
)
'''
    res = client.execute_skill(skill, timeout=120)
    if res.errors:
        raise RuntimeError(f"setup_maestro_corners failed: {res.errors}")
    parsed = _skill_list(res.output) or []
    if parsed and parsed[0] == "stopped":
        bare = [str(n) for n in (parsed[1] if len(parsed) > 1 and isinstance(parsed[1], list) else [])]
        raise RuntimeError(
            "setup_maestro_corners: nothing was written. Enabled corner(s) of this view that are not in the new table have no "
            f"model files of their own: {', '.join(bare)}. They run on the model files of the test, which this call would clear. "
            "Choose one: disable_others=True (--disable-others) switches them off; clear_test_models=False (--keep-test-models) "
            "keeps the model files of the test; or add those corners, with their models, to the table.")
    back = read_maestro_corners_and_vars(client, lib, tb_cell, view=view)
    wrong = []
    for name, entry in corners.items():
        got = back["corners"].get(name)
        if got is None:
            wrong.append(f"{name}: missing")
            continue
        want = dict(entry.get("params") or {})
        if entry.get("temp") is not None:
            want["temperature"] = entry["temp"]
        wrong += [f"{name}.{k}: asked {v}, stored {got.get(k)!r}" for k, v in want.items() if not same_cdf_value(v, got.get(k, ""))]
        if plan[name] and sorted(back["corner_models"].get(name) or []) != sorted(plan[name]):
            wrong.append(f"{name}: models stored {back['corner_models'].get(name)} differ from asked {plan[name]}")
        if back["corner_enabled"].get(name) != (name in on):
            wrong.append(f"{name}: enabled={back['corner_enabled'].get(name)}, asked {name in on}")
    if wrong:
        raise RuntimeError("setup_maestro_corners: read-back differs: " + "; ".join(wrong[:12]))
    return {
        "corners": list(corners),
        "enabled": [n for n in corners if n in on],
        "other_corners": [str(n) for n in (parsed[1] if len(parsed) > 1 and isinstance(parsed[1], list) else [])],
        "previous_test_models": parsed[0] if parsed else None,
        "test_models_cleared": bool(clear_test_models),
        "nominal_enabled": back["nominal_enabled"],
    }


def create_veriloga_cell(
    client,
    lib: str,
    cell: str,
    va_code: str,
    *,
    overwrite: bool = False,
) -> dict:
    """Create/update a Verilog-A DUT + symbol + netlist.oa/data.dm shadow DB with 0 modal popups."""
    if not overwrite:
        existing = client.execute_skill(f'ddGetObj("{skill_escape(lib)}" "{skill_escape(cell)}" "veriloga")').output
        if existing and existing != "nil":
            raise FileExistsError(f"{lib}/{cell}/veriloga already exists (pass overwrite=True to replace)")

    va_esc = skill_escape(va_code)
    err_log = f"/tmp/va_err_{cell}.txt"
    skill = f'''
let((libPath cellDir viewDir fp1 fp2 vaFile dpl pinList symOk info ext closed)
  libPath = ddGetObj("{skill_escape(lib)}")~>readPath
  unless(libPath error("Library not found"))
  cellDir = strcat(libPath "/{skill_escape(cell)}")
  viewDir = strcat(cellDir "/veriloga")
  unless(isDir(cellDir) createDir(cellDir))
  unless(isDir(viewDir) createDir(viewDir))
  fp1 = outfile(strcat(viewDir "/master.tag") "w")
  fprintf(fp1 "-- Master.tag File, Rev:1.0\\nveriloga.va\\n")
  close(fp1)
  fp2 = outfile(strcat(viewDir "/veriloga.va") "w")
  fprintf(fp2 "%s" "{va_esc}")
  close(fp2)
  ddUpdateLibList()
  vaFile = ddGetObj("{skill_escape(lib)}" "{skill_escape(cell)}" "veriloga" "veriloga.va")~>readPath
  dpl = VerAParseModule(vaFile "{skill_escape(cell)}" "{err_log}")
  unless(dpl->status error(strcat("VerAParseModule failed — check " "{err_log}")))
  pinList = list(nil 'ports mapcar(lambda((p) list(nil 'name p->name 'direction p->direction)) dpl->pinList))
  symOk = schPinListToSymbol("{skill_escape(lib)}" "{skill_escape(cell)}" "symbol" pinList)
  info = _teDMOpenCellView("{skill_escape(lib)}" "{skill_escape(cell)}" "veriloga" "text.veriloga" "a")
  ext = _teExtractLCVInfo(info)
  closed = _teDMCloseCellView(info->fileObj nil)
  list(symOk ext closed)
)
'''
    res = client.execute_skill(skill, timeout=45)
    if res.errors:
        raise RuntimeError(f"create_veriloga_cell failed: {res.errors}")
    return client.symbol.read_ports(lib, cell)


def _skill_options_list(opts: dict[str, Any]) -> str:
    items = []
    for k, v in opts.items():
        if isinstance(v, bool):
            items.append(f'("{skill_escape(k)}" {"t" if v else "nil"})')
        else:
            items.append(f'("{skill_escape(k)}" "{skill_escape(str(v))}")')
    return "`(" + " ".join(items) + ")"


def setup_maestro(
    client,
    lib: str,
    tb_cell: str,
    test_name: str,
    *,
    analyses: dict[str, dict[str, Any]] | None = None,
    variables: dict[str, str] | None = None,
    net_outputs: dict[str, str] | None = None,
    expr_outputs: dict[str, str] | None = None,
    specs: dict[str, tuple[str, Any]] | None = None,
    simulator: str = "spectre",
) -> None:
    """Create or update a Maestro view with arbitrary analyses, variables, outputs, and specs.

    analyses: {name: {option key: value}}. Keys are checked against maeGetAnalysis(?includeEmpty t) before
    anything is written; an unknown key raises RuntimeError that lists the valid keys (list them yourself
    with maestro_analysis_keys). An existing output with the same name is replaced. The setup session is
    closed in every case; on an error nothing is saved.
    """
    stmts: list[str] = []
    for ana_name, opts in (analyses or {}).items():
        enable = opts.get("_enable", True)
        clean_opts = {k: v for k, v in opts.items() if k != "_enable"}
        stmts.append(
            f'maeSetAnalysis("{skill_escape(test_name)}" "{skill_escape(ana_name)}" '
            f'?enable {"t" if enable else "nil"} ?options {_skill_options_list(clean_opts)} ?session sess)'
        )
    for var_name, var_val in (variables or {}).items():
        stmts.append(
            f'maeSetVar("{skill_escape(var_name)}" "{skill_escape(str(var_val))}" ?session sess)'
        )
    # maeAddOutput can return t for a name that already exists and keep the OLD expression: delete first,
    # so that re-running setup_maestro really changes an output.
    for out_name in list(net_outputs or {}) + list(expr_outputs or {}):
        stmts.append(
            f'errset(maeDeleteOutput("{skill_escape(out_name)}" "{skill_escape(test_name)}" ?session sess))'
        )
    for out_name, sig in (net_outputs or {}).items():
        stmts.append(
            f'maeAddOutput("{skill_escape(out_name)}" "{skill_escape(test_name)}" '
            f'?outputType "net" ?signalName "{skill_escape(sig)}" ?session sess)'
        )
    for out_name, expr in (expr_outputs or {}).items():
        stmts.append(
            f'maeAddOutput("{skill_escape(out_name)}" "{skill_escape(test_name)}" '
            f'?outputType "point" ?expr "{skill_escape(expr)}" ?session sess)'
        )
    for out_name, (op, limit) in (specs or {}).items():
        op_raw = op.lstrip("?")
        # In maeSetSpec (tested release), ?gt / ?lt are lower/upper pass-fail limits, whereas ?minimum / ?maximum are optimizer goals!
        op_key = {"min": "gt", "max": "lt"}.get(op_raw, op_raw)
        if isinstance(limit, (list, tuple)):
            lim_skill = "list(" + " ".join(f'"{skill_escape(str(x))}"' for x in limit) + ")"
        elif op_key == "range":
            parts = [p for p in str(limit).replace(",", " ").split() if p]
            if len(parts) != 2:
                raise ValueError(f"range spec for {out_name!r} requires two bounds, got {limit!r}")
            lim_skill = f'list("{skill_escape(parts[0])}" "{skill_escape(parts[1])}")'
        else:
            lim_skill = f'"{skill_escape(str(limit))}"'
        stmts.append(
            f'unless(maeSetSpec("{skill_escape(out_name)}" "{skill_escape(test_name)}" '
            f'?{op_key} {lim_skill} ?session sess) '
            f'error("maeSetSpec failed for {skill_escape(out_name)}"))'
        )

    # Unknown option keys: Maestro ignores them without an error and the analysis runs with defaults.
    # Compare with the keys Maestro itself lists before anything is written.
    key_checks = " ".join(
        f'let((known bad) '
        f'known = mapcar(lambda((p) car(p)) car(errset(maeGetAnalysis("{skill_escape(test_name)}" '
        f'"{skill_escape(ana)}" ?includeEmpty t ?session sess)))) '
        f'bad = setof(k list({" ".join(chr(34) + skill_escape(k) + chr(34) for k in opts if k != "_enable")}) '
        f'!member(k known)) '
        f'when(known && bad error(sprintf(nil "analysis %s has no option key %L. Valid keys: %L" '
        f'"{skill_escape(ana)}" bad known))))'
        for ana, opts in (analyses or {}).items() if any(k != "_enable" for k in opts)
    )
    # The setup session is always closed, also after an error: a session left open blocks the next call.
    skill = f'''
let((sess ok msg)
  sess = maeOpenSetup("{skill_escape(lib)}" "{skill_escape(tb_cell)}" "maestro" ?mode "a")
  unless(sess error("maeOpenSetup failed"))
  ok = errset(progn(
    unless(member("{skill_escape(test_name)}" maeGetSetup(?session sess))
      maeCreateTest("{skill_escape(test_name)}" ?lib "{skill_escape(lib)}" ?cell "{skill_escape(tb_cell)}" ?view "schematic" ?simulator "{skill_escape(simulator)}" ?session sess)
    )
    {key_checks}
    {" ".join(stmts)}
    maeSaveSetup(?lib "{skill_escape(lib)}" ?cell "{skill_escape(tb_cell)}" ?view "maestro" ?session sess)
    t))
  msg = unless(ok sprintf(nil "%L" errset.errset))
  maeCloseSession(?session sess ?forceClose t)
  unless(ok error(strcat("setup not saved: " msg)))
  t
)
'''
    res = client.execute_skill(skill, timeout=60)
    if res.errors:
        raise RuntimeError(f"setup_maestro failed: {res.errors}")


def read_maestro_scalars(client, session: str, test_name: str, history: str) -> str:
    """Scalar output readback via maeOpenResults + maeGetOutputValue (safe on the tested release)."""
    res = client.execute_skill(
        f'''
let((outs)
  maeOpenResults(?session "{skill_escape(session)}" ?history "{skill_escape(history)}")
  outs = maeGetResultOutputs(?testName "{skill_escape(test_name)}")
  mapcar(lambda((o) list(o maeGetOutputValue(o "{skill_escape(test_name)}"))) outs)
)
'''
    )
    if res.errors:
        raise RuntimeError(f"read_maestro_scalars failed: {res.errors}")
    return res.output


def maestro_analysis_keys(client, lib: str, tb_cell: str, test_name: str, analysis: str) -> dict[str, Any]:
    """Every option key of one Maestro analysis with its current value (read-only).

    This is the documented way to learn the keys for maeSetAnalysis / setup_maestro(analyses=...):
    maeGetAnalysis(<test> <analysis> ?includeEmpty t). It works for an analysis that is not enabled yet
    (stb, noise, dcmatch, pss ...). The test must exist: create it first with setup_maestro and a dc analysis.
    """
    res = client.execute_skill(
        f'''
let((sess out)
  sess = maeOpenSetup("{skill_escape(lib)}" "{skill_escape(tb_cell)}" "maestro" ?mode "r")
  unless(sess error("maeOpenSetup failed"))
  out = errset(maeGetAnalysis("{skill_escape(test_name)}" "{skill_escape(analysis)}" ?includeEmpty t ?session sess))
  maeCloseSession(?session sess)
  car(out)
)
''',
        timeout=60,
    )
    if res.errors:
        raise RuntimeError(f"maestro_analysis_keys failed: {res.errors}")
    pairs = _skill_list(res.output)
    if not isinstance(pairs, list) or not pairs:
        raise ValueError(f"Maestro returned no options for analysis {analysis!r} of test {test_name!r}: "
                         "check the analysis name and that the test exists")
    return {str(p[0]): (p[1] if len(p) > 1 else None) for p in pairs if isinstance(p, list) and p}


_POINT_PATTERN = "spectre completes with|terminated prematurely|Error found by spectre|FATAL"


def maestro_point_logs(client, session: str, history: str, test_name: str,
                       *, download_to: str | Path | None = None) -> list[dict]:
    """Read-only check of every simulated point of one test in one Maestro history.

    Finds the run directory with axlGetPointPsfDir (so it works on bridge versions without check_points),
    then reads the verdict line of each point's spectre.out. Returns one dict per point:
      {"log": <path below the history>, "status": "ok" | "failed", "errors": [...], "summary": <verdict line>,
       "psf_dir": <remote folder>, "netlist": <remote input.scs of that point>}
    download_to=<folder>: also copies spectre.out and input.scs of the first point there, to confirm with
    netlist_tool.py info that Maestro simulated the analyses and variable values you set.
    The session must still be open. Maestro `done` does not prove this: a point can fail inside a done run.
    """
    res = client.execute_skill(
        f'axlGetPointPsfDir(axlGetHistoryEntry(axlGetMainSetupDB("{skill_escape(session)}") '
        f'"{skill_escape(history)}") "{skill_escape(test_name)}")'
    )
    psf = (res.output or "").strip().strip('"')
    if res.errors or not psf.startswith("/"):
        raise RuntimeError(f"no result directory for {history}/{test_name}: {res.errors or res.output}")
    marker = f"/{history}/"
    if marker not in psf:
        raise RuntimeError(f"unexpected result directory {psf!r}: history name {history!r} is not in the path")
    root = psf[: psf.index(marker) + len(marker) - 1]
    found = client.run_shell_command(f"find {root} -name spectre.out -print", timeout=60)
    logs = [ln.strip() for ln in (found.output or "").splitlines() if ln.strip().endswith("/spectre.out")]
    logs = [p for p in logs if f"/{test_name}/" in p] or logs
    if not found.ok or not logs:
        raise RuntimeError(f"no spectre.out below {root}: {found.errors or found.output}")
    verdict = client.run_shell_command(
        f"find {root} -name spectre.out -exec grep -H -E '{_POINT_PATTERN}' {{}} \\;", timeout=120)
    lines: dict[str, list[str]] = {}
    for ln in (verdict.output or "").splitlines():
        path, sep, text = ln.partition(":")
        if sep and path in logs:
            lines.setdefault(path, []).append(text.strip())
    points = []
    for path in sorted(logs):
        got = lines.get(path, [])
        done = [t for t in got if t.startswith("spectre completes with")]
        m = re.search(r"completes with (\d+) errors?", done[-1]) if done else None
        bad = [t for t in got if not t.startswith("spectre completes with")]
        ok = bool(m) and int(m.group(1)) == 0 and not bad
        folder = path.rsplit("/", 1)[0]
        points.append({
            "log": path[len(root) + 1:], "status": "ok" if ok else "failed",
            "errors": bad or ([] if ok else [done[-1] if done else "no 'spectre completes' line: the run did not finish"]),
            "summary": done[-1] if done else "", "psf_dir": folder, "netlist": f"{folder}/../netlist/input.scs",
        })
    if download_to and points:
        dest = Path(download_to)
        dest.mkdir(parents=True, exist_ok=True)
        client.download_file(f"{points[0]['psf_dir']}/spectre.out", str(dest / "point_spectre.out"))
        client.download_file(points[0]["netlist"], str(dest / "point_input.scs"))
    return points


def export_maestro_csv(client, session: str, history: str, local_csv: str | Path) -> Path:
    """Detail CSV export that omits ?testName, which the tested release rejects."""
    remote_csv = f"/tmp/vb_mae_{uuid.uuid4().hex}.csv"
    res = client.execute_skill(
        f'maeExportOutputView(?session "{skill_escape(session)}" ?historyName "{skill_escape(history)}" '
        f'?view "Detail" ?fileName "{remote_csv}")'
    )
    if res.errors:
        raise RuntimeError(f"maeExportOutputView failed: {res.errors}")
    dest = Path(local_csv)
    dest.parent.mkdir(parents=True, exist_ok=True)
    client.download_file(remote_csv, str(dest))
    client.execute_skill(f'deleteFile("{remote_csv}")')
    return dest


def inspect_psf_raw(raw_dir: str | Path, *, include_info: bool = False) -> dict[str, list[str]]:
    """List readable PSF ASCII files in a Spectre .raw directory and their signal/key names."""
    ensure_bridge_importable()
    from virtuoso_bridge.spectre.psf import read_psf_ascii

    root = Path(raw_dir)
    inventory: dict[str, list[str]] = {}
    for p in sorted(root.iterdir()):
        if not p.is_file() or p.name in ("logFile", "logStatus"):
            continue
        if not include_info and (p.name.endswith(".info") or ".info." in p.name):
            continue
        try:
            data = read_psf_ascii(p)
            if isinstance(data, dict) and data:
                inventory[p.name] = list(data.keys())
        except Exception:
            continue
    return inventory


def read_psf_sweep_collision(path: str | Path) -> dict[str, list[float]] | None:
    """Swept PSF ASCII file whose sweep variable has the same name as a saved signal (`dc param=VIN` with a net VIN).

    Spectre then writes that name twice per point and a name-keyed reader mixes the two columns (NaN, shifted data).
    Returns {"sweep:<name>": [...], "<trace>": [...]} read by position, or None when there is no such collision.
    Pure Python."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    section, sweep, traces = "", None, []
    k = 0
    while k < len(lines) and lines[k].strip() != "VALUE":
        ln = lines[k].strip()
        k += 1
        if ln in ("HEADER", "TYPE", "SWEEP", "TRACE"):
            section = ln
            continue
        m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+"', ln)
        if m and section == "SWEEP" and sweep is None:
            sweep = m.group(1)
        elif m and section == "TRACE":
            traces.append(m.group(1))
    if sweep is None or sweep not in traces:
        return None
    names = [f"sweep:{sweep}"] + traces
    data: dict[str, list[float]] = {n: [] for n in names}
    pos = 0
    for ln in lines[k + 1:]:
        m = re.match(r'^"((?:[^"\\]|\\.)+)"\s+(\S+)\s*$', ln.strip())
        if not m:
            continue
        try:
            value = float(m.group(2))
        except ValueError:
            continue
        if m.group(1) == sweep and pos % len(names) != traces.index(sweep) + 1:
            pos = (pos // len(names) + (1 if pos % len(names) else 0)) * len(names)      # start of the next point
        data[names[pos % len(names)]].append(value)
        pos += 1
    n = min(len(v) for v in data.values())
    return {name: v[:n] for name, v in data.items()}


def to_real_list(values: list[Any]) -> list[float]:
    """Convert PSF vector elements (which may be complex with +0j in DC/Tran) cleanly to float."""
    return [float(v.real if isinstance(v, complex) else v) for v in values]


def ac_mag_phase(values: list[complex]) -> tuple[list[float], list[float], list[float]]:
    """Return (magnitude, magnitude_dB, phase_deg) for a complex AC PSF vector."""
    mags = [abs(v) for v in values]
    dbs = [20.0 * math.log10(m) if m > 0.0 else -300.0 for m in mags]
    phases = [math.degrees(math.atan2(v.imag, v.real)) for v in values]
    return mags, dbs, phases


def series_csv_rows(data: dict[str, Any], signal: str, file_name: str = "") -> tuple[list[str], list[list[float]]]:
    """Turn one signal of a parsed PSF file into CSV rows with the headers the analysis tools expect.

    AC (complex signal):  freq, mag_db, phase_deg      (phase unwrapped)
    Transient:            time, v
    Noise (out / in):     freq, vn             (V/sqrt(Hz))
    Other sweeps:         <sweep variable>, v
    The x axis is the key named freq/time if present, else the first other vector of equal length.
    """
    if signal not in data:
        raise KeyError(f"signal {signal!r} not in file; available: {list(data.keys())[:40]}")
    y = data[signal]
    if not isinstance(y, list):
        raise ValueError(f"{signal!r} is a single value ({y!r}), not a swept vector")
    n = len(y)
    x_key = None
    for cand in ("freq", "time"):
        if cand in data and isinstance(data[cand], list) and len(data[cand]) == n and cand != signal:
            x_key = cand
            break
    if x_key is None:
        for k, v in data.items():
            if k != signal and isinstance(v, list) and len(v) == n and not any(
                isinstance(e, complex) and abs(e.imag) > 0 for e in v
            ):
                x_key = k
                break
    xs = to_real_list(data[x_key]) if x_key else [float(i) for i in range(n)]
    is_complex = any(isinstance(e, complex) and abs(e.imag) > 0 for e in y) or (
        x_key == "freq" and file_name.endswith(".ac")
    )
    if is_complex:
        _, dbs, phases = ac_mag_phase([complex(e) for e in y])
        unwrapped = [phases[0]] if phases else []
        for ph in phases[1:]:
            d = ph - unwrapped[-1]
            d -= 360.0 * round(d / 360.0)
            unwrapped.append(unwrapped[-1] + d)
        return ["freq", "mag_db", "phase_deg"], [[x, m, p] for x, m, p in zip(xs, dbs, unwrapped)]
    if file_name.endswith(".noise") and x_key == "freq":          # density in V/sqrt(Hz): the header `analog_calc.py noise` reads
        return ["freq", "vn"], [[x, v] for x, v in zip(xs, to_real_list(y))]
    return [(x_key or "index").split("sweep:", 1)[-1], "v"], [[x, v] for x, v in zip(xs, to_real_list(y))]


def write_series_csv(data: dict[str, Any], signal: str, out_path: str | Path, file_name: str = "") -> Path:
    import csv

    header, rows = series_csv_rows(data, signal, file_name)
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows([[repr(float(c)) for c in r] for r in rows])
    return dest


def op_expr_outputs(
    devices: dict[str, str],
    params: tuple[str, ...] = ("id", "gm", "gds", "vds", "vdsat", "region"),
) -> dict[str, str]:
    """Build Maestro expression outputs that read device operating-point values.

    devices maps a short name to the schematic instance path, e.g. {"M1": "/I0/M1", "M5": "/I0/M5"}.
    Returns {"M1.id": 'OP("/I0/M1" "id")', ...} for use as setup_maestro(expr_outputs=...).
    Needs the dc analysis with saveOppoint enabled. After the run, feed the scalar readback to
    op_table.py --scalars-file to check currents, headroom and regions against the hand design.
    Parameter names depend on the device model (BSIM: id, gm, gds, vds, vdsat, vth, region); if an
    output evaluates to nil, look up the real names in the Results Browser once.
    """
    out: dict[str, str] = {}
    for name, path in devices.items():
        if not path.startswith("/"):
            raise ValueError(f"instance path must start with '/': {path!r}")
        for par in params:
            out[f"{name}.{par}"] = f'OP("{path}" "{par}")'
    return out
