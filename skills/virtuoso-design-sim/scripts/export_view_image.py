#!/usr/bin/env python3
"""Export a high-resolution lossless PNG of a Virtuoso schematic, symbol, or layout
via native `hiExportImage(?exportRegion 'entireDesign)` without disrupting VNC windows.

Examples:
  python export_view_image.py --lib my_lib --cell my_ota --view schematic --out ota_sch.png
  python export_view_image.py --lib my_lib --cell my_ota --view symbol    --out ota_sym.png --theme paper
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vb_helpers as vb


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lib", required=True, help="Virtuoso library name")
    p.add_argument("--cell", required=True, help="Virtuoso cell name")
    p.add_argument("--view", default="schematic", help="View name: schematic, symbol, or layout (default: schematic)")
    p.add_argument("--out", required=True, help="Output .png file path")
    p.add_argument("--width", type=int, default=2400, help="Target image width in pixels (default: 2400)")
    p.add_argument("--theme", choices=["cad", "paper"], default="cad",
                   help="'cad' keeps full-color dark layers; 'paper' exports crisp black-on-white figure")
    p.add_argument("--hide-grid", action="store_true", help="Temporarily hide grid/axes during export")
    p.add_argument("--profile", help="Named Virtuoso bridge profile")
    a = p.parse_args(argv)

    c = vb.get_client(a.profile)
    out = vb.export_view_image(
        c, a.lib, a.cell, a.out,
        view=a.view, width=a.width, theme=a.theme, hide_grid=a.hide_grid,
    )
    print(f"IMAGE_EXPORTED: {out} ({out.stat().st_size} bytes, view={a.view}, theme={a.theme})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
