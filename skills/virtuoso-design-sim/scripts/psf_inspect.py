"""Inspect any Spectre .raw PSF directory and summarize or extract signals as JSON.

Handles complex-valued DC/Tran PSF vectors (.real), complex AC vectors (mag/dB/phase),
and backslash-escaped bus keys (e.g. DOUT\\<0\\>) automatically.

Usage:
  python psf_inspect.py --raw-dir ./sim_out/tb.raw
  python psf_inspect.py --raw-dir ./sim_out/tb.raw --file ac.ac --signal VOUT
  python psf_inspect.py --raw-dir ./sim_out/tb.raw --file tran.tran.tran --signal VOUT
  python psf_inspect.py --raw-dir ./sim_out/tb.raw --file tran.tran.tran --signal VOUT --csv-out vout.csv
  python psf_inspect.py --raw-dir ./sim_out/tb.raw --file stb.stb --signal loopGain --csv-out loop.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vb_helpers as vb  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Spectre .raw PSF files and summarize signals")
    parser.add_argument("--raw-dir", required=True, help="Path to local Spectre .raw directory")
    parser.add_argument("--file", default=None, help="Specific PSF file inside --raw-dir (e.g. dcOp.dc, ac.ac, tran.tran.tran)")
    parser.add_argument("--signal", action="append", default=[], help="Signal/key to summarize or extract (repeatable)")
    parser.add_argument("--dump-values", action="store_true", help="Include full sample arrays in JSON output")
    parser.add_argument("--include-info", action="store_true", help="Also scan *.info files during inventory")
    parser.add_argument("--csv-out", default=None,
                        help="Write ONE --signal as CSV for the analysis tools: tran -> time,v ; ac -> freq,mag_db,phase_deg")
    parser.add_argument("--json-out", default=None,
                        help="Write UTF-8 JSON directly to a file (avoids Windows PowerShell UTF-16 '>' redirection)")
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    if not raw_dir.is_dir():
        print(f"ERROR: .raw directory not found: {raw_dir}", file=sys.stderr)
        return 1

    if not args.file:
        inv = vb.inspect_psf_raw(raw_dir, include_info=args.include_info)
        print(json.dumps(inv, indent=2, ensure_ascii=False))
        return 0

    vb.ensure_bridge_importable()
    from virtuoso_bridge.spectre.psf import read_psf_ascii, result_file

    psf_path = result_file(raw_dir, args.file)
    data = vb.read_psf_sweep_collision(psf_path)
    note = ""
    if data is not None:
        sweep = next(iter(data))
        note = (f"the swept variable and a saved signal are both named {sweep.split(':', 1)[1]}: the sweep values are "
                f"under \"{sweep}\"; the signal keeps its name")
    else:
        data = read_psf_ascii(psf_path)

    if args.csv_out:
        if len(args.signal) != 1:
            print("ERROR: --csv-out needs exactly one --signal", file=sys.stderr)
            return 1
        try:
            dest = vb.write_series_csv(data, args.signal[0], args.csv_out, psf_path.name)
        except (KeyError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"CSV_SAVED: {dest}" + (f"  (NOTE: {note})" if note else ""))
        return 0

    keys = args.signal if args.signal else list(data.keys())
    is_ac = "freq" in data and args.file.endswith(".ac")
    out: dict[str, object] = {"file": psf_path.name, "signals": {}}
    if note:
        out["note"] = note

    for k in keys:
        if k not in data:
            out["signals"][k] = {"error": "key not found"}  # type: ignore[index]
            continue
        val = data[k]
        if isinstance(val, list):
            if is_ac and k != "freq" and any(isinstance(x, complex) for x in val):
                mags, dbs, phases = vb.ac_mag_phase([complex(x) for x in val])
                info: dict[str, object] = {
                    "len": len(val),
                    "mag_min": min(mags),
                    "mag_max": max(mags),
                    "db_min": min(dbs),
                    "db_max": max(dbs),
                }
                if args.dump_values:
                    info["mag"] = mags
                    info["db20"] = dbs
                    info["phase_deg"] = phases
            else:
                reals = vb.to_real_list(val)
                info = {
                    "len": len(reals),
                    "min": min(reals) if reals else None,
                    "max": max(reals) if reals else None,
                    "first": reals[0] if reals else None,
                    "last": reals[-1] if reals else None,
                }
                if args.dump_values:
                    info["values"] = reals
            out["signals"][k] = info  # type: ignore[index]
        else:
            out["signals"][k] = val.real if isinstance(val, complex) else val  # type: ignore[index]

    txt = json.dumps(out, indent=2, ensure_ascii=False)
    if args.json_out:
        Path(args.json_out).write_text(txt + "\n", encoding="utf-8")
        print(f"JSON_SAVED: {args.json_out}")
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
