"""Write a PVT corner table into a Maestro view, or show the one it has (no window opens, read-back checked).

  1. Build the corner table (no bridge needed):
       python netlist_tool.py pvt17 --rail VDD=1.00,0.90,1.10 --include-tpl "include \\"<model file>\\" section={proc}" --out corners17.json
  2. Show what the Maestro view holds now (read-only):
       python maestro_corners.py --lib MY_LIB --tb-cell tb_dut --show
  3. Write the table (the test must exist: create_and_run_maestro.py or vb.setup_maestro first):
       python maestro_corners.py --lib MY_LIB --tb-cell tb_dut --test-name MAIN_TEST --matrix corners17.json

Every corner gets its temperature, its variable values and its own model files; the test-level model files are cleared
and the empty Nominal column is switched off, so each point simulates exactly one model set. Name the corners like the
`conditions` of spec.json. Corner names that already exist are rewritten; other corners stay as they are.
Nothing is written when an enabled corner outside the matrix has no model files of its own (it runs on the test-level
model files that would be cleared): choose --disable-others or --keep-test-models. The test-level model files that
were cleared are saved next to the matrix as <matrix>.before.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vb_helpers as vb  # noqa: E402


def show(info: dict) -> None:
    if not info["exists"]:
        print("No maestro view on this cell yet. Create the test first: create_and_run_maestro.py or vb.setup_maestro.")
        return
    print("tests:", ", ".join(info["tests"]) or "(none)")
    print("global variables:", ", ".join(f"{k}={v}" for k, v in info["variables"].items()) or "(none)")
    print(f"Nominal column: {'ON' if info['nominal_enabled'] else 'off'}")
    if not info["corners"]:
        print("corners: (none)  -> write them with --matrix corners17.json")
        return
    print(f"corners: {len(info['corners'])} ({sum(info['corner_enabled'].values())} enabled)")
    files: list[str] = []
    for name, cvars in info["corners"].items():
        models = info["corner_models"].get(name, [])
        for f, _ in models:
            if f not in files:
                files.append(f)
        sections = ",".join(f"{s or '-'}@F{files.index(f) + 1}" for f, s in models)
        state = "on " if info["corner_enabled"].get(name) else "off"
        print(f"  {state} {name:16s} " + " ".join(f"{k}={v}" for k, v in cvars.items()) + f"  | sections {sections or '(no model files)'}")
    for i, f in enumerate(files, 1):
        print(f"  F{i} = {f}")


def save_before(matrix: Path, a, out: dict) -> Path | None:
    """Record the test-level model files that were cleared. A record that exists is kept: it holds the original setup."""
    previous = out.get("previous_test_models")
    path = matrix.with_suffix(".before.json")
    if previous in (None, "", "nil") or path.exists():
        return None
    path.write_text(json.dumps({"lib": a.lib, "tb_cell": a.tb_cell, "test": a.test_name,
                                "test_model_files_before": previous, "other_corners": out.get("other_corners", [])},
                               indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Write or show the PVT corners of a Maestro view")
    ap.add_argument("--lib", required=True, help="library of the testbench cell")
    ap.add_argument("--tb-cell", required=True, help="testbench cell that holds the maestro view")
    ap.add_argument("--test-name", default=None, help="Maestro test name (needed with --matrix)")
    ap.add_argument("--matrix", default=None, help="corner JSON from `netlist_tool.py pvt17 --out`")
    ap.add_argument("--model-file", default=None, help='model file, when the matrix entries only name a "section"')
    ap.add_argument("--enable", default=None, help="comma-separated corner names to switch on (default: all corners of the matrix)")
    ap.add_argument("--disable-others", action="store_true", help="switch off corners that are not in the matrix")
    ap.add_argument("--keep-test-models", action="store_true", help="do not clear the model files of the test itself")
    ap.add_argument("--keep-nominal", action="store_true", help="leave the Nominal column enabled (needs --keep-test-models)")
    ap.add_argument("--show", action="store_true", help="only print the tests, variables and corners of the view")
    ap.add_argument("--profile", "-p", default=None, help="optional virtuoso-bridge profile name")
    a = ap.parse_args()

    client = vb.get_client(a.profile)
    if a.show or not a.matrix:
        show(vb.read_maestro_corners_and_vars(client, a.lib, a.tb_cell))
        return 0
    if not a.test_name:
        ap.error("--matrix needs --test-name (see the tests printed by --show)")
    corners = json.loads(Path(a.matrix).read_text(encoding="utf-8"))
    if len(corners) < 17:
        print(f"WARNING: {len(corners)} corners. Sign-off needs >= 17 (netlist_tool.py pvt17) unless the user set the corner list.")
    try:
        out = vb.setup_maestro_corners(
            client, a.lib, a.tb_cell, a.test_name, corners,
            model_file=a.model_file,
            enabled=[n.strip() for n in a.enable.split(",") if n.strip()] if a.enable else None,
            disable_nominal=not a.keep_nominal,
            clear_test_models=False if a.keep_test_models else None,
            disable_others=a.disable_others,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1
    print(f"Wrote {len(out['corners'])} corners ({len(out['enabled'])} enabled); read-back matches.")
    if out["test_models_cleared"]:
        print(f"Model files of the test were cleared (they were: {out['previous_test_models']}); every corner now carries its own.")
        saved = save_before(Path(a.matrix), a, out)
        if saved:
            print(f"The cleared test-level model files are recorded in {saved} (to go back: add them again in the test's Model Libraries).")
    if out["other_corners"]:
        print("Corners that were already there and were left as they are: " + ", ".join(out["other_corners"]))
    show(vb.read_maestro_corners_and_vars(client, a.lib, a.tb_cell))
    return 0


if __name__ == "__main__":
    sys.exit(main())
