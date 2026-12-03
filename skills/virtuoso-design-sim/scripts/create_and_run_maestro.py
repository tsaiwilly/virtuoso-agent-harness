"""Create/update a Maestro view for a testbench cell, configure dc/ac/tran + outputs, run & read results.

Handles compatibility with the tested release (see SKILL.md):
  - Setup in background mode (maeOpenSetup -> maeCreateTest -> maeSetAnalysis -> maeAddOutput -> maeSaveSetup -> maeCloseSession)
  - Optional run in GUI mode (open_gui_session -> save_setup -> run_and_wait)
  - Safe result readback via maeOpenResults + maeGetOutputValue (without ?session on inner calls)
    and optional Detail CSV export via maeExportOutputView (without ?testName).

Usage:
  python create_and_run_maestro.py --lib MY_LIB --tb-cell tb_dut --test-name MAIN_TEST ^
      --dc-op --ac-start 10k --ac-stop 100M --tran-stop 3u ^
      --net-output VIN:/VIN --net-output VOUT:/VOUT ^
      --expr-output "DC_VOUT:VDC(\"/VOUT\")" --run
"""

from __future__ import annotations

import argparse
import sys
import uuid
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
    return text.replace("\\", "\\\\").replace('"', '\\"')


def main() -> int:
    parser = argparse.ArgumentParser(description="Create Maestro view, configure dc/ac/tran, and optionally run")
    parser.add_argument("--lib", required=True, help="Target library name")
    parser.add_argument("--tb-cell", required=True, help="Testbench cell name (must have schematic view)")
    parser.add_argument("--test-name", default="MAIN_TEST", help="Maestro test name")
    parser.add_argument("--dc-op", action="store_true", help="Enable DC operating point")
    parser.add_argument("--dc-sweep-dev", default=None, help="Optional DC sweep source hierarchy path (e.g. /V_IN)")
    parser.add_argument("--dc-sweep-param", default="dc", help="DC sweep parameter (default: dc)")
    parser.add_argument("--dc-start", default="0", help="DC sweep start")
    parser.add_argument("--dc-stop", default="1.0", help="DC sweep stop")
    parser.add_argument("--dc-step", default="0.1", help="DC sweep step")
    parser.add_argument("--ac-start", default=None, help="Enable AC with start freq (e.g. 10k)")
    parser.add_argument("--ac-stop", default="100M", help="AC stop freq (default: 100M)")
    parser.add_argument("--ac-dec", default="20", help="AC points per decade (default: 20)")
    parser.add_argument("--tran-stop", default=None, help="Enable Transient with stop time (e.g. 3u)")
    parser.add_argument("--tran-errpreset", default="moderate", help="Tran errpreset: liberal|moderate|conservative")
    parser.add_argument("--net-output", action="append", default=[], help="Net waveform output NAME:/NET (repeatable)")
    parser.add_argument("--expr-output", action="append", default=[], help="Scalar expression output NAME:EXPR (repeatable)")
    parser.add_argument("--run", action="store_true", help="Run simulation in GUI mode and read back results")
    parser.add_argument("--csv-out", default=None, help="Optional local path to save Detail results CSV")
    parser.add_argument("--keep-open", action="store_true", help="Keep Maestro GUI window open after --run")
    parser.add_argument("--force-shared-gui", action="store_true", help="Allow open_gui_session even if another Maestro session is open")
    parser.add_argument("--timeout", type=int, default=300, help="Simulation timeout in seconds (default: 300)")
    parser.add_argument("--profile", "-p", default=None, help="Optional virtuoso-bridge profile name")
    args = parser.parse_args()

    _ensure_importable()
    from virtuoso_bridge import VirtuosoClient

    client = VirtuosoClient.from_env(profile=args.profile) if args.profile else VirtuosoClient.from_env()

    analyses_skill = []
    if args.dc_op or args.dc_sweep_dev:
        dc_opts = ['("saveOppoint" t)']
        if args.dc_sweep_dev:
            dc_opts.extend([
                f'("dev" "{args.dc_sweep_dev}")',
                f'("param" "{args.dc_sweep_param}")',
                f'("start" "{args.dc_start}")',
                f'("stop" "{args.dc_stop}")',
                '("incrType" "Linear")',
                '("stepTypeLin" "Step Size")',
                f'("step" "{args.dc_step}")',
            ])
        analyses_skill.append(
            f'maeSetAnalysis("{args.test_name}" "dc" ?enable t ?options `({" ".join(dc_opts)}) ?session sess)'
        )

    if args.ac_start:
        analyses_skill.append(
            f'maeSetAnalysis("{args.test_name}" "ac" ?enable t ?options '
            f'`(("start" "{args.ac_start}") ("stop" "{args.ac_stop}") '
            f'("incrType" "Logarithmic") ("stepTypeLog" "Points Per Decade") ("dec" "{args.ac_dec}")) ?session sess)'
        )

    if args.tran_stop:
        analyses_skill.append(
            f'maeSetAnalysis("{args.test_name}" "tran" ?enable t ?options '
            f'`(("stop" "{args.tran_stop}") ("errpreset" "{args.tran_errpreset}")) ?session sess)'
        )

    outputs_skill = []
    for item in args.net_output:
        if ":" not in item:
            parser.error(f"--net-output must be NAME:/NET, got: {item}")
        oname, sig = item.split(":", 1)
        outputs_skill.append(
            f'maeAddOutput("{_skill_escape(oname)}" "{args.test_name}" ?outputType "net" ?signalName "{_skill_escape(sig)}" ?session sess)'
        )
    for item in args.expr_output:
        if ":" not in item:
            parser.error(f"--expr-output must be NAME:EXPR, got: {item}")
        oname, expr = item.split(":", 1)
        outputs_skill.append(
            f'maeAddOutput("{_skill_escape(oname)}" "{args.test_name}" ?outputType "point" ?expr "{_skill_escape(expr)}" ?session sess)'
        )

    setup_skill = f'''
let((sess)
  sess = maeOpenSetup("{args.lib}" "{args.tb_cell}" "maestro" ?mode "a")
  unless(sess error("maeOpenSetup failed"))
  unless(member("{args.test_name}" maeGetSetup(?session sess))
    maeCreateTest("{args.test_name}" ?lib "{args.lib}" ?cell "{args.tb_cell}" ?view "schematic" ?simulator "spectre" ?session sess)
  )
  {" ".join(analyses_skill)}
  {" ".join(outputs_skill)}
  maeSaveSetup(?lib "{args.lib}" ?cell "{args.tb_cell}" ?view "maestro" ?session sess)
  maeCloseSession(?session sess)
  t
)
'''
    r = client.execute_skill(setup_skill, timeout=60)
    if r.errors:
        print("MAESTRO_SETUP_ERRORS:", r.errors, file=sys.stderr)
        return 1
    print(f"MAESTRO_SAVED: {args.lib}/{args.tb_cell}/maestro (test={args.test_name})")

    if not args.run:
        return 0

    states = client.maestro.list_session_states()
    other_open = [s for s in states if (s.lib, s.cell) != (args.lib, args.tb_cell)]
    if other_open and not args.force_shared_gui:
        print(
            f"ABORT: Unrelated Maestro session(s) already open: {other_open}. "
            "Pass --force-shared-gui only if safe to replace/close them.",
            file=sys.stderr,
        )
        return 2

    session = client.maestro.open_gui_session(args.lib, args.tb_cell, timeout=60)
    client.maestro.save_setup(args.lib, args.tb_cell, session=session)
    history, status = client.maestro.run_and_wait(session=session, timeout=args.timeout)
    history = history.strip('"')
    print(f"MAESTRO_RUN: status={status} history={history}")

    # scalar readback that is safe on the tested release (no ?session on maeGetResultOutputs / maeGetOutputValue)
    vals = client.execute_skill(f'''
let((outs)
  maeOpenResults(?session "{session}" ?history "{history}")
  outs = maeGetResultOutputs(?testName "{args.test_name}")
  mapcar(lambda((o) list(o maeGetOutputValue(o "{args.test_name}"))) outs)
)
''').output
    print("SCALAR_OUTPUTS:", vals)

    if args.csv_out:
        remote_csv = f"/tmp/vb_mae_{uuid.uuid4().hex}.csv"
        client.execute_skill(
            f'maeExportOutputView(?session "{session}" ?historyName "{history}" ?view "Detail" ?fileName "{remote_csv}")'
        )
        Path(args.csv_out).parent.mkdir(parents=True, exist_ok=True)
        client.download_file(remote_csv, args.csv_out)
        client.execute_skill(f'deleteFile("{remote_csv}")')
        print(f"CSV_SAVED: {args.csv_out}")

    if not args.keep_open:
        client.maestro.close_gui_session(session, save=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
