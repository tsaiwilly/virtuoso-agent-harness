"""Create or update a Virtuoso Verilog-A cell + shadow DB + symbol without modal popups.

Order checked on the tested release (see SKILL.md) and later:
  1. Write master.tag + veriloga.va into <libPath>/<cell>/veriloga/ and ddUpdateLibList()
  2. Syntax-check and parse ports with VerAParseModule()
  3. Create symbol FIRST via schPinListToSymbol() so _teExtractLCVInfo never triggers _schDBox
  4. Extract shadow DB (netlist.oa, data.dm, CDF) via _teDMOpenCellView / _teExtractLCVInfo / _teDMCloseCellView(info->fileObj nil)

Usage:
  python create_veriloga_dut.py --lib MY_LIB --cell my_block --va-file path/to/my_block.va
"""

from __future__ import annotations

import argparse
import json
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


def _skill_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Create/update Verilog-A DUT + shadow DB + symbol (0 popups)")
    parser.add_argument("--lib", required=True, help="Target Virtuoso library")
    parser.add_argument("--cell", required=True, help="Target DUT cell name (must match module name or parse cleanly)")
    parser.add_argument("--va-file", required=True, help="Local path to Verilog-A (.va) source file")
    parser.add_argument("--overwrite", action="store_true", help="Allow updating an existing cellview")
    parser.add_argument("--profile", "-p", default=None, help="Optional virtuoso-bridge profile name")
    args = parser.parse_args()

    va_path = Path(args.va_file)
    if not va_path.is_file():
        print(f"ERROR: Verilog-A file not found: {va_path}", file=sys.stderr)
        return 1
    va_code = va_path.read_text(encoding="utf-8")

    _ensure_importable()
    from virtuoso_bridge import VirtuosoClient

    client = VirtuosoClient.from_env(profile=args.profile) if args.profile else VirtuosoClient.from_env()

    lib_exists = client.execute_skill(f'ddGetObj("{args.lib}")~>readPath').output
    if not lib_exists or lib_exists == "nil":
        print(f"ERROR: Library '{args.lib}' not found in Virtuoso.", file=sys.stderr)
        return 1

    if not args.overwrite:
        existing = client.execute_skill(f'ddGetObj("{args.lib}" "{args.cell}" "veriloga")').output
        if existing and existing != "nil":
            print(
                f"ERROR: {args.lib}/{args.cell}/veriloga already exists. Pass --overwrite to replace.",
                file=sys.stderr,
            )
            return 1

    va_escaped = _skill_escape(va_code)
    err_log = f"/tmp/va_err_{args.cell}.txt"
    skill = f'''
let((libPath cellDir viewDir fp1 fp2 vaFile dpl pinList symOk info ext closed)
  libPath = ddGetObj("{args.lib}")~>readPath
  unless(libPath error("Library not found"))
  cellDir = strcat(libPath "/{args.cell}")
  viewDir = strcat(cellDir "/veriloga")
  unless(isDir(cellDir) createDir(cellDir))
  unless(isDir(viewDir) createDir(viewDir))

  fp1 = outfile(strcat(viewDir "/master.tag") "w")
  fprintf(fp1 "-- Master.tag File, Rev:1.0\\nveriloga.va\\n")
  close(fp1)

  fp2 = outfile(strcat(viewDir "/veriloga.va") "w")
  fprintf(fp2 "%s" "{va_escaped}")
  close(fp2)
  ddUpdateLibList()

  vaFile = ddGetObj("{args.lib}" "{args.cell}" "veriloga" "veriloga.va")~>readPath
  dpl = VerAParseModule(vaFile "{args.cell}" "{err_log}")
  unless(dpl->status
    error(strcat("VerAParseModule failed — see " "{err_log}"))
  )

  ; Create symbol FIRST so _teExtractLCVInfo never triggers modal _schDBox
  pinList = list(nil 'ports mapcar(lambda((p) list(nil 'name p->name 'direction p->direction)) dpl->pinList))
  symOk = schPinListToSymbol("{args.lib}" "{args.cell}" "symbol" pinList)

  info = _teDMOpenCellView("{args.lib}" "{args.cell}" "veriloga" "text.veriloga" "a")
  ext = _teExtractLCVInfo(info)
  closed = _teDMCloseCellView(info->fileObj nil)
  list(symOk ext closed ddGetObj("{args.lib}" "{args.cell}" "veriloga")~>files~>name)
)
'''
    res = client.execute_skill(skill, timeout=45)
    if res.errors:
        print("SKILL_ERRORS:", res.errors, file=sys.stderr)
        return 1

    print("CREATE_OK:", res.output)
    ports = client.symbol.read_ports(args.lib, args.cell)
    print("SYMBOL_PORTS:", json.dumps(ports["terms"], ensure_ascii=False))
    cdf = client.execute_skill(
        f'let((cdf) cdf=cdfGetBaseCellCDF(ddGetObj("{args.lib}" "{args.cell}")) '
        f'when(cdf mapcar(lambda((p) list(p~>name p~>defValue)) cdf~>parameters)))'
    ).output
    print("CDF_PARAMS:", cdf)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
