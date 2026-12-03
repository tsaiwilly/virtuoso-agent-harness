"""Inspect Virtuoso libraries, cells, symbol ports, and CDF parameters (read-only).

Usage:
  python inspect_cell_info.py --list-libs
  python inspect_cell_info.py --lib MY_LIB --list-cells
  python inspect_cell_info.py --lib MY_LIB --cell MY_CELL
  python inspect_cell_info.py --lib PDK_LIB --cell NMOS_DEVICE --sizing
  python inspect_cell_info.py --lib analogLib --cell vsin --grep phase
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def _ensure_importable() -> None:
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

    raise SystemExit("Cannot import virtuoso_bridge. Run this script with " + bridge_python_hint())


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Virtuoso lib/cell/symbol/CDF (read-only)")
    parser.add_argument("--list-libs", action="store_true", help="List available Virtuoso libraries")
    parser.add_argument("--lib", help="Target library name")
    parser.add_argument("--list-cells", action="store_true", help="List cells in --lib")
    parser.add_argument("--cell", help="Target cell name to inspect views, symbol ports, and CDF")
    parser.add_argument("--sizing", action="store_true",
                        help="With --cell: only the size parameters (length, width, fingers, multiplier, R, C), "
                             "one per line, with editable and callback flags. Use this for PDK devices.")
    parser.add_argument("--params", help="With --cell: only these CDF parameters (comma-separated names)")
    parser.add_argument("--grep", help="With --cell: only parameters whose name or prompt contains this text")
    parser.add_argument("--profile", "-p", default=None, help="Optional virtuoso-bridge profile name")
    args = parser.parse_args()

    _ensure_importable()
    from virtuoso_bridge import VirtuosoClient

    client = VirtuosoClient.from_env(profile=args.profile) if args.profile else VirtuosoClient.from_env()

    if args.list_libs:
        r = client.execute_skill("ddGetLibList()~>name")
        print("WORKING_DIR:", client.execute_skill("getWorkingDir()").output)
        print("LIBS:", r.output)
        if r.errors:
            print("ERRORS:", r.errors, file=sys.stderr)
            return 1
        return 0

    if not args.lib:
        parser.error("--lib is required unless --list-libs is given")

    lib_path = client.execute_skill(f'ddGetObj("{args.lib}")~>readPath').output
    tech_lib = client.execute_skill(f'techGetTechFile(ddGetObj("{args.lib}"))~>libName').output
    print(f"LIB: {args.lib} | path={lib_path} | tech={tech_lib}")

    if args.list_cells or not args.cell:
        cells = client.execute_skill(f'ddGetObj("{args.lib}")~>cells~>name').output
        print("CELLS:", cells)
        return 0

    views = client.execute_skill(f'ddGetObj("{args.lib}" "{args.cell}")~>views~>name').output
    print("VIEWS:", views)

    try:
        ports = client.symbol.read_ports(args.lib, args.cell)
        summary = [
            {"name": t["name"], "direction": t["direction"], "bbox": t["bbox"]}
            for t in ports.get("terms", [])
        ]
        print("SYMBOL_PORTS:", json.dumps(summary, ensure_ascii=False))
    except Exception as exc:
        print(f"SYMBOL_PORTS: (none or unreadable: {exc})")

    if args.sizing or args.params or args.grep:
        return print_selected_cdf(client, args)

    cdf_out = client.execute_skill(
        f'let((cdf) cdf=cdfGetBaseCellCDF(ddGetObj("{args.lib}" "{args.cell}")) '
        f'when(cdf mapcar(lambda((p) list(p~>name p~>paramType p~>defValue p~>prompt)) cdf~>parameters)))'
    ).output
    print("BASE_CDF:", cdf_out)
    return 0


SIZING = re.compile(
    r"^(l|w|wf|wfg|wr|lr|nf|nr|m|r|c|fingers?|multi|simm|totalm|segments?|series|parallel|area|pj)$"
    r"|length|width|finger|multipl|segment|resistance|capacitance", re.IGNORECASE)


def print_selected_cdf(client, args) -> int:
    """One line per selected parameter: name, default, editable, callback, prompt."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    out = client.execute_skill(
        f'let((cdf) cdf=cdfGetBaseCellCDF(ddGetObj("{args.lib}" "{args.cell}")) '
        f'when(cdf mapcar(lambda((p) list(p~>name sprintf(nil "%L" p~>defValue) p~>prompt '
        f'sprintf(nil "%L" p~>editable) if(p~>callback && p~>callback != "" "yes" "no"))) cdf~>parameters)))'
    ).output
    rows = [r for r in (parse_sexpr(out or "") or []) if isinstance(r, list) and len(r) == 5]
    if not rows:
        print("CDF: (no base CDF parameters)")
        return 1
    names = {n.strip() for n in (args.params or "").split(",") if n.strip()}
    picked = []
    for name, default, prompt, editable, callback in rows:
        text = f"{name} {prompt}"
        if (names and name in names) or (args.grep and args.grep.lower() in text.lower()) or (
                args.sizing and (SIZING.search(str(name)) or SIZING.search(str(prompt).strip()))):
            # unset (nil) = editable, as in analogLib; a kit locks a parameter with the expression text "nil"
            locked = "nil" in str(editable) and str(editable).strip() != "nil"
            picked.append((str(name), str(default).strip('"'), "LOCKED" if locked else "editable", callback,
                           str(prompt).strip()))
    missing = sorted(names - {p[0] for p in picked})
    print(f"CDF: {len(picked)} of {len(rows)} parameters  (name | default | editable | callback | prompt)")
    for row in picked:
        print("  " + " | ".join(row))
    if missing:
        print(f"NOT IN CDF: {missing}")
    if args.sizing:
        print("Set only 'editable' parameters. A parameter with callback=yes can be recomputed from others "
              "(total width = finger width x fingers on many kits): after vb.set_cdf_params, the stored values "
              "it returns are the truth.")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
