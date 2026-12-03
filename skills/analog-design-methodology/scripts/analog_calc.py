#!/usr/bin/env python3
"""Analog design calculator. Standard library only; runs with any Python 3.8+.

Use this instead of doing arithmetic in your head. Every subcommand prints the
inputs it used, the formula name and the result, so the output can be pasted
into design_state.md as evidence.

Subcommands (run `python analog_calc.py <cmd> -h` for options):
  gmid      gm/ID <-> inversion coefficient (EKV) and W from ID (no LUT needed)
  lut       look up a PDK gm/ID table (CSV) and size a device from it
  ota5t     first-pass sizing of a 5-transistor OTA
  miller    first-pass sizing of a two-stage Miller OTA
  fc        first-pass sizing of a folded-cascode OTA from the PDK tables (bias voltages, headroom, gain, folding pole)
  ldo       LDO with a PMOS pass device: pass size, gate range for the EA, loop gain / UGF / PM at light and heavy load
  pm        phase margin / gain margin from exported loop-gain data (CSV)
  noise     integrate a noise density (CSV, V/sqrt(Hz)) to RMS
  ktc       kT/C sampling noise, or capacitor for a noise target
  pelgrom   offset sigma from area, or area for an offset target
  tc        box-method temperature coefficient from CSV or numbers
  jitter    SSB phase noise (CSV, dBc/Hz) to RMS jitter
  step      slew rate, rise time, overshoot, settling time from a transient CSV
  clock     frequency, duty cycle, edge times and period spread of a clock or oscillator waveform
  dac       current-DAC unit sizing from matching: sigma, W*L, DNL, monotonicity, differential range
  dnl       DNL / INL / monotonicity of any code sweep (DAC, PI phase vs code, gain steps)
  sh        track-and-hold budget: settling tau, switch R, kT/C, jitter, ENOB
  nodal     exact small-signal nodal (G+sC)v=b AC solver: miller2, nmc, rnmc, tia (GBW, PM, GM, peaking, damping)
  dcpath    multi-stack headroom, low-VDD slack, cascode stage-interface window & VGS systematic-offset check
  vco       LC VCO and Ring VCO calculator: tank Rp, startup gm, swing regime, phase noise L(df), bank overlap
  sar       SAR / Nyquist ADC budget: kT/C + comparator noise, CDAC unit cap matching, ref settling, aperture jitter
  rfc       Recycling Folded Cascode & Monticelli Class-AB OTA: K-boosted Gm/SR, mirror doublet bound, noise
  fia       Dynamic amplifiers: Floating Inverter Amplifier (FIA) & Ringamp (dead-zone V_DZ stability, noise, energy FoM)
  ccia      Chopper / Capacitive Instrumentation Amp (CCIA / Neural AFE): Z_in, ripple, RRL gain, NEF / PEF
  lna       RF LNA: inductively-degenerated cascode (50-Ohm Ls/Lg match, NF, gate Rg) & noise-canceling CG-CS
  ftlimit   PDK fT/fmax speed-power frontier: peak fT*(gm/ID), g3=0 HD3 null, self-loading wall & peaking/sub-rate multipliers
  feedback  bilateral asymptotic-gain model (A_inf, L, rho, Blackman Zin/Zout) & reverse noise budgeting
  adcdiag   4-param sine fit, Polar static-vs-dynamic harmonic diagnosis & foreground SAR/Pipeline bit calibration
  dsm       Schreier Delta-Sigma NTF synthesizer (OBG Lee limit, opt zeros, SQNR, CIFF) & CT-DSM ELD + jitter budget
  rf        Wideband .s2p Rollett K & Edwards-Sinsky mu>1 stability audit, Cripps PA load-pull & transformer matching
  buckcomp  DC-DC Buck/Boost Type-III (voltage-mode) & Type-II + slope-comp (current-mode) compensator synthesis
  parcap    Physics-based pre-layout node parasitic C-to-ground estimator for LVS-clean (lvsIgnore=t) schematic caps
  fom       figures of merit: ota, walden, schreier, pll, vco
  enob      ENOB from SINAD
"""
from __future__ import annotations

import argparse
import bisect
import cmath
import csv
import math
import re
import sys

K_B = 1.380649e-23
Q_E = 1.602176634e-19

# ---------------------------------------------------------------- helpers

SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3,
      "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


_NUM = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-zµ]*)\s*$")


def num(text: str) -> float:
    """Parse '10p'->1e-11, '2.5MHz'->2.5e6, '1meg'->1e6, '1e-12', '40', '1.2V'->1.2."""
    m = _NUM.match(str(text))
    if not m:
        raise argparse.ArgumentTypeError(f"cannot parse number: {text!r}")
    base, suffix = float(m.group(1)), m.group(2)
    if suffix.lower().startswith("meg"):
        return base * 1e6
    if suffix and suffix[0] in SI:
        return base * SI[suffix[0]]
    return base


def eng(x: float, unit: str = "") -> str:
    if x == 0 or not math.isfinite(x):
        return f"{x} {unit}".strip()
    exp = int(math.floor(math.log10(abs(x)) / 3) * 3)
    exp = max(-15, min(12, exp))
    prefix = {-15: "f", -12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}[exp]
    return f"{x / 10 ** exp:.4g} {prefix}{unit}".strip()


def ut(temp_c: float) -> float:
    return K_B * (temp_c + 273.15) / Q_E


def read_csv(path: str) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.reader(fh) if r and not r[0].lstrip().startswith("#")]
    if not rows:
        sys.exit(f"ERROR: {path} is empty")
    header = [h.strip() for h in rows[0]]
    return header, rows[1:]


def column(header: list[str], rows: list[list[str]], *names: str) -> list[float] | None:
    low = [h.lower() for h in header]
    for n in names:
        if n.lower() in low:
            j = low.index(n.lower())
            return [float(r[j]) for r in rows]
    return None


def line(label: str, value: str) -> None:
    print(f"  {label:<28} {value}")


# ---------------------------------------------------------------- gm/ID (EKV)

def gmid_to_ic(gm_id: float, n: float, temp_c: float) -> float:
    g = gm_id * n * ut(temp_c)  # normalized gm*n*UT/ID, in (0, 1]
    if not 0 < g < 1:
        raise ValueError(f"gm/ID={gm_id} exceeds weak-inversion limit 1/(n*UT)={1 / (n * ut(temp_c)):.1f} V^-1")
    return (1 - g) / g ** 2


def ic_to_gmid(ic: float, n: float, temp_c: float) -> float:
    return 2 / (1 + math.sqrt(1 + 4 * ic)) / (n * ut(temp_c))


def region(ic: float) -> str:
    if ic < 0.1:
        return "weak inversion (IC<0.1)"
    if ic <= 10:
        return "moderate inversion (0.1<=IC<=10)"
    return "strong inversion (IC>10)"


def cmd_gmid(a):
    print("gm/ID <-> inversion coefficient, EKV interpolation  gm*n*UT/ID = 2/(1+sqrt(1+4*IC))")
    line("n, T", f"{a.n}, {a.temp} C (UT={ut(a.temp) * 1e3:.2f} mV)")
    line("max gm/ID (weak inv.)", f"{1 / (a.n * ut(a.temp)):.1f} V^-1")
    if a.gm_id is not None:
        ic = gmid_to_ic(a.gm_id, a.n, a.temp)
    elif a.ic is not None:
        ic = a.ic
    else:
        sys.exit("give --gm-id or --ic")
    gm_id = ic_to_gmid(ic, a.n, a.temp)
    line("gm/ID", f"{gm_id:.2f} V^-1")
    line("IC", f"{ic:.3g}  -> {region(ic)}")
    if a.ispec_sq:
        line("Ispec per square", eng(a.ispec_sq, "A"))
        if a.id is not None and a.l is not None:
            w = a.id * a.l / (a.ispec_sq * ic)
            line("ID, L", f"{eng(a.id, 'A')}, {eng(a.l, 'm')}")
            line("W = ID*L/(Ispec_sq*IC)", eng(w, "m"))
            line("gm = ID*gm/ID", eng(a.id * gm_id, "S"))
    print("NOTE: EKV estimate ignores velocity saturation; label PROVISIONAL and confirm OP in simulation.")


# ---------------------------------------------------------------- LUT

def load_lut(path: str):
    header, rows = read_csv(path)
    low = [h.lower() for h in header]
    for req in ("l", "gm_id", "id_w"):
        if req not in low:
            sys.exit(f"ERROR: LUT {path} needs columns L, gm_id, id_w (+ optional gm_gds, ft, vgs, vdsat, cgg_w). Got {header}")
    data: dict[float, list[dict[str, float]]] = {}
    for r in rows:
        rec = {low[j]: float(r[j]) for j in range(len(low)) if r[j].strip() != ""}
        data.setdefault(rec["l"], []).append(rec)
    for lval in data:
        data[lval].sort(key=lambda d: d["gm_id"])
    return data


def _resolve_lut_l(data: dict[float, list[dict[str, float]]], l: float) -> float:
    """Match L directly, or auto-convert SI meters (e.g. 180n = 1.8e-7) when the LUT stores L in microns (0.18)."""
    match = [lv for lv in data if math.isclose(lv, l, rel_tol=1e-5)]
    if match:
        return match[0]
    if 0 < l < 1e-4:
        match_um = [lv for lv in data if math.isclose(lv, l * 1e6, rel_tol=1e-5)]
        if match_um:
            return match_um[0]
    sys.exit(f"ERROR: L={l} not in LUT. Available L: {sorted(data)}. Do not extrapolate; pick a listed L.")


def lut_query(data, l: float, gm_id: float) -> dict[str, float]:
    l_key = _resolve_lut_l(data, l)
    pts = data[l_key]
    xs = [p["gm_id"] for p in pts]
    if not xs[0] <= gm_id <= xs[-1]:
        sys.exit(f"ERROR: gm/ID={gm_id} outside table range [{xs[0]}, {xs[-1]}] for L={l}.")
    k = bisect.bisect_left(xs, gm_id)
    if k == 0:
        return dict(pts[0])
    p0, p1 = pts[k - 1], pts[k]
    t = (gm_id - p0["gm_id"]) / (p1["gm_id"] - p0["gm_id"]) if p1["gm_id"] != p0["gm_id"] else 0
    return {key: p0[key] + t * (p1[key] - p0[key]) for key in p0 if key in p1}


def cmd_lut(a):
    data = load_lut(a.table)
    dvt_vsb = 0.0
    if getattr(a, "vsb", 0.0):
        phi2 = 0.75
        dvt_vsb = a.gamma_body * (math.sqrt(phi2 + abs(a.vsb)) - math.sqrt(phi2))
    l_key = _resolve_lut_l(data, a.l)
    if a.vgs is not None:                                   # reverse lookup: which gm/ID has this |VGS| (bias diodes)
        vgs_eff = a.vgs - dvt_vsb
        pts = sorted((p for p in data[l_key] if "vgs" in p), key=lambda p: p["vgs"])
        if not pts:
            sys.exit(f"ERROR: L={l_key} has no vgs column in LUT. Available L: {sorted(data)}")
        if not pts[0]["vgs"] <= vgs_eff <= pts[-1]["vgs"]:
            sys.exit(f"ERROR: effective |VGS|={vgs_eff:.3f} (after dVT_VSB={dvt_vsb:.3f}V) outside [{pts[0]['vgs']:.3f}, {pts[-1]['vgs']:.3f}] for L={a.l}.")
        k = bisect.bisect_left([p["vgs"] for p in pts], vgs_eff)
        p0, p1 = pts[max(k - 1, 0)], pts[k]
        t = (vgs_eff - p0["vgs"]) / (p1["vgs"] - p0["vgs"]) if p1["vgs"] != p0["vgs"] else 0
        a.gm_id = p0["gm_id"] + t * (p1["gm_id"] - p0["gm_id"])
        if dvt_vsb > 0:
            print(f"|VGS| = {a.vgs:g} V (VSB={a.vsb:g} V, dVT={dvt_vsb*1e3:.1f} mV) at L = {a.l:g} -> gm/ID = {a.gm_id:.2f}")
        else:
            print(f"|VGS| = {a.vgs:g} V at L = {a.l:g} -> gm/ID = {a.gm_id:.2f}")
    if a.gm_id is None:
        sys.exit("ERROR: give --gm-id or --vgs")
    rec = lut_query(data, a.l, a.gm_id)
    print(f"LUT lookup {a.table}  (linear interpolation in gm/ID at fixed L)")
    for key, val in rec.items():
        line(key, f"{val:.4g}")
    if dvt_vsb > 0 and "vgs" in rec:
        line("vgs_with_vsb", f"{rec['vgs'] + dvt_vsb:.4g} V  (|VSB|={abs(a.vsb):g} V adds +{dvt_vsb*1e3:.1f} mV body effect)")
    if a.gm is not None:
        i_d = a.gm / a.gm_id
        w = i_d / rec["id_w"]
        line("ID = gm/(gm/ID)", eng(i_d, "A"))
        line("W = ID/(ID/W)", f"{w:.4g} (same length unit as the table's ID/W denominator)")
        if "gm_gds" in rec:
            line("intrinsic gain gm/gds", f"{rec['gm_gds']:.1f} ({20 * math.log10(rec['gm_gds']):.1f} dB)")
    if a.id is not None:
        line("W = ID/(ID/W)", f"{a.id / rec['id_w']:.4g} for ID = {eng(a.id, 'A')}  (gm = {eng(a.gm_id * a.id, 'S')})")


# ---------------------------------------------------------------- topology sizing

def width(i_d, ic, l, ispec):
    return i_d * l / (ispec * ic) if ispec else None


def cmd_ota5t(a):
    print("5T OTA first-pass sizing. Single dominant pole at output: GBW = gm1/(2*pi*CL)")
    gm1 = 2 * math.pi * a.gbw * a.cl * a.gbw_margin
    i_side = gm1 / a.gmid_in
    itail = 2 * i_side
    line("GBW target x margin", f"{eng(a.gbw, 'Hz')} x {a.gbw_margin}")
    line("gm1 = 2*pi*GBW*CL", eng(gm1, "S"))
    line("ID per side = gm1/(gm/ID)in", eng(i_side, "A"))
    line("Itail", eng(itail, "A"))
    line("SR = Itail/CL", f"{itail / a.cl / 1e6:.3g} V/us")
    if a.vdd:
        line("P (tail only)", eng(a.vdd * itail, "W"))
    gin, gld = a.gmid_in, a.gmid_load
    if a.gmgds_in and a.gmgds_load:
        a0 = gin / (gin / a.gmgds_in + gld / a.gmgds_load)
        line("A0 = gm1/(gds2+gds4)", f"{a0:.1f} V/V = {20 * math.log10(a0):.1f} dB")
    elif not (a.lut_in and a.lut_load):
        print("  (give --lut-in and --lut-load, or --gmgds-in and --gmgds-load, to estimate A0)")
    if a.ispec_n and a.l_in:
        ic = gmid_to_ic(gin, a.n, a.temp)
        line("input pair W (EKV)", f"{eng(width(i_side, ic, a.l_in, a.ispec_n), 'm')}  (IC={ic:.2g})")
    if a.ispec_p and a.l_load:
        ic = gmid_to_ic(gld, a.n, a.temp)
        line("load mirror W (EKV)", f"{eng(width(i_side, ic, a.l_load, a.ispec_p), 'm')}  (IC={ic:.2g})")
    if a.ft_load:
        fp = a.ft_load / 2
        line("mirror pole ~ fT_load/2", f"{eng(fp, 'Hz')}  = {fp / a.gbw:.1f} x GBW (want >= 3x)")
    if a.lut_in or a.lut_load or a.lut_tail:
        ota5t_from_lut(a, gm1, i_side, itail)
    print("Next: build the bench, read back OP (gm, gds, vdsat, region) and compare with these numbers.")


def real_range(lo: float, hi: float, vdd: float, input_type: str) -> str:
    """A range computed from the tail-side rail, printed as real node voltages (PMOS input: mirrored about VDD)."""
    if input_type == "p":
        lo, hi = vdd - hi, vdd - lo
    return f"{lo:.3f} .. {hi:.3f} V" + ("" if lo < hi else "  -> EMPTY")


def gain_at(rec: dict[str, float], vds: float) -> tuple[float, str]:
    """Intrinsic gain gm/gds of a LUT row at the device's own |VDS|, and a note on how it was obtained.

    A table built by gmid_lut.py has `gm_gds` at `vds` plus `gm_gds@<|VDS|>` columns at lower drain voltages.
    gds/gm is interpolated linearly between neighbouring drain voltages; outside them the nearest value is used."""
    hi = rec.get("gm_gds")
    if hi is None:
        return float("nan"), "no gm_gds column"
    pts = sorted((float(k.split("@", 1)[1]), v) for k, v in rec.items() if k.startswith("gm_gds@") and v > 0)
    if "vds" not in rec or not pts:
        return hi, "table |VDS| only"
    pts.append((rec["vds"], hi))
    if vds >= pts[-1][0]:
        return hi, ""
    if vds <= pts[0][0]:
        return pts[0][1], "below the table's lowest |VDS|: lower in reality" if vds < pts[0][0] - 0.02 else ""
    k = bisect.bisect_right([p[0] for p in pts], vds)
    (v0, g0), (v1, g1) = pts[k - 1], pts[k]
    t = (vds - v0) / (v1 - v0)
    return 1 / ((1 - t) / g0 + t / g1), ""

def lut_point(spec: str, gm_id: float) -> dict[str, float]:
    """spec = '<table.csv>:<L as in the table>'."""
    path, sep, l = spec.rpartition(":")
    if not sep or not path:
        sys.exit(f"ERROR: write the table as <file.csv>:<L>, e.g. nmos_lut.csv:0.18 (got {spec!r})")
    rec = lut_query(load_lut(path), num(l), gm_id)
    rec.setdefault("vdsat", 2 / gm_id)  # headroom estimate when the table has no vdsat column
    return rec


def ota5t_from_lut(a, gm1, i_side, itail):
    """Device table, A0, mirror pole and headroom of the 5T OTA from the PDK tables."""
    if not (a.lut_in and a.lut_load):
        sys.exit("ERROR: give both --lut-in and --lut-load (and --lut-tail for the headroom check).")
    m1, m3 = lut_point(a.lut_in, a.gmid_in), lut_point(a.lut_load, a.gmid_load)
    m5 = lut_point(a.lut_tail, a.gmid_tail) if a.lut_tail else None
    print("From the LUT (W in the table's width unit; currents: M1..M4 = ID per side, M5 = Itail):")
    print("  device        gm/ID   L       ID          W        gm/gds  |VGS|   Vdsat   fT")
    for name, rec, gid, cur in (("M1/M2 input", m1, a.gmid_in, i_side), ("M3/M4 load", m3, a.gmid_load, i_side),
                                ("M5 tail", m5, a.gmid_tail, itail)):
        if rec is None:
            continue
        print(f"  {name:<13} {gid:<7g} {rec['l']:<7g} {eng(cur, 'A'):<11} {cur / rec['id_w']:<8.3g} "
              f"{rec.get('gm_gds', float('nan')):<7.1f} {rec.get('vgs', float('nan')):<7.3f} {rec['vdsat']:<7.3f} "
              f"{eng(rec['ft'], 'Hz') if 'ft' in rec else '-'}")
    if "gm_gds" in m1 and "gm_gds" in m3:
        a0 = a.gmid_in / (a.gmid_in / m1["gm_gds"] + a.gmid_load / m3["gm_gds"])
        line("A0 from the LUT", f"{a0:.1f} V/V = {20 * math.log10(a0):.1f} dB  (gds at the table's |VDS|)")
    if "ft" in m3:
        fp = m3["ft"] / 2
        line("mirror pole ~ fT_load/2", f"{eng(fp, 'Hz')}  = {fp / a.gbw:.1f} x GBW (want >= 3x)")
    if not (a.vdd and a.vcm is not None and m5 and "vgs" in m1 and "vgs" in m3):
        print("  (give --vdd, --vcm and --lut-tail, with tables that have a vgs column, for the headroom check)")
        return
    vcm = a.vcm if a.input_type == "n" else a.vdd - a.vcm  # measured from the tail-side rail
    m = 0.05
    v_tail = vcm - m1["vgs"]
    v_mirror = a.vdd - m3["vgs"]
    cm_min = m1["vgs"] + m5["vdsat"] + m
    cm_max = v_mirror + m1["vgs"] - m1["vdsat"] - m
    out_min, out_max = v_tail + m1["vdsat"] + m, a.vdd - m3["vdsat"] - m
    rail = "ground" if a.input_type == "n" else "VDD (PMOS input: each headroom is that device's |VDS|)"
    print(f"Headroom at VCM = {a.vcm:g} V, VDD = {a.vdd:g} V, 50 mV margin; tail-side rail = {rail}:")
    checks = [("M5 tail: VDS5 = VCM - VGS1", v_tail, m5["vdsat"] + m),
              ("M1: VDS1 = (VDD - VGS3) - Vtail", v_mirror - v_tail, m1["vdsat"] + m),
              ("M4 with the output at VCM (buffer)", a.vdd - vcm, m3["vdsat"] + m)]
    short = 0
    for label, have, need in checks:
        ok = have >= need
        short += not ok
        print(f"  {'ok   ' if ok else 'SHORT'} {label:<36} {have * 1e3:7.0f} mV, needs {need * 1e3:.0f} mV "
              f"({(have - need) * 1e3:+.0f} mV)")
    line("input CM range (all saturated)", real_range(cm_min, cm_max, a.vdd, a.input_type))
    line("output range", real_range(out_min, out_max, a.vdd, a.input_type))
    if "gm_gds" in m1 and "gm_gds" in m3:
        (g2, n2), (g4, n4) = gain_at(m1, vcm - v_tail), gain_at(m3, a.vdd - vcm)      # buffer: the output sits at VCM
        a0 = a.gmid_in / (a.gmid_in / g2 + a.gmid_load / g4)
        notes = "; ".join(sorted({n for n in (n2, n4) if n}))
        line("A0 at the devices' own |VDS|", f"{a0:.1f} V/V = {20 * math.log10(a0):.1f} dB  (M2 gm/gds {g2:.0f} at "
             f"{(vcm - v_tail) * 1e3:.0f} mV, M4 {g4:.0f} at {(a.vdd - vcm) * 1e3:.0f} mV)" + (f"  [{notes}]" if notes else ""))
    if short or cm_min >= cm_max:
        print("  Headroom is short: raise gm/ID (lower VGS and Vdsat) of the SHORT device or of the device that "
              "sets its node, move VCM, or use the other input type. Do not simulate this sizing.")
    elif cm_max - cm_min < 0.1:
        print(f"  NOTE: the input CM window is only {(cm_max - cm_min) * 1e3:.0f} mV wide at this VDD and corner. "
              "Repeat this check with the minimum VDD; the slow corner and the body effect of the input pair "
              "(about 0.15..0.3 x Vtail more VGS) usually close such a window. Consider the other input type.")
    if abs((v_mirror - v_tail) - (vcm - v_tail)) > 0.15:
        print(f"  NOTE: in a unity-gain buffer VDS1 = {(v_mirror - v_tail) * 1e3:.0f} mV and VDS2 = {(vcm - v_tail) * 1e3:.0f} mV "
              "differ: expect a systematic offset of about (difference in mirror VDS)/A0.")


def cmd_miller(a):
    print("Two-stage Miller OTA first-pass sizing (standard hand rules).")
    print("  Rules: Cc = cc_ratio*CL; GBW = gm1/(2*pi*Cc); gm6 >= 10*gm1 (RHP zero >= 10*GBW and p2 >= 2.2*GBW)")
    cc = a.cc_ratio * a.cl
    gm1 = 2 * math.pi * a.gbw * cc * a.gbw_margin
    gm6_min = max(10 * gm1, 2.2 * 2 * math.pi * a.gbw * a.gbw_margin * a.cl)
    i1_gbw = gm1 / a.gmid_in
    i5_sr = a.sr * cc if a.sr else 0.0
    i5 = max(2 * i1_gbw, i5_sr)
    i1 = i5 / 2
    gm1_eff = i1 * a.gmid_in
    i6_gm = gm6_min / a.gmid_2nd
    i6_sr = a.sr * a.cl + i5 if a.sr else 0.0  # during slew Cc carries I5; the output sink must also discharge CL
    i6 = max(i6_gm, i6_sr)
    line("Cc", eng(cc, "F"))
    line("gm1 needed", eng(gm1, "S"))
    line("I5 tail = max(2*gm1/(gm/ID), SR*Cc)", f"{eng(i5, 'A')}  (GBW needs {eng(2 * i1_gbw, 'A')}, SR needs {eng(i5_sr, 'A')})")
    line("gm1 actual at that I5", eng(gm1_eff, "S"))
    line("gm6 min", eng(gm6_min, "S"))
    line("I6 = max(gm6/(gm/ID)2, SR*CL+I5)", f"{eng(i6, 'A')}  (gm needs {eng(i6_gm, 'A')}, SR needs {eng(i6_sr, 'A')})")
    gm6 = i6 * a.gmid_2nd
    line("gm6 actual", eng(gm6, "S"))
    line("Rz to cancel zero = 1/gm6", eng(1 / gm6, "Ohm"))
    fu = gm1_eff / (2 * math.pi * cc)
    p2 = gm6 / (2 * math.pi * a.cl)
    z = gm6 / (2 * math.pi * cc)
    pm_noz = 90 - math.degrees(math.atan(fu / p2))
    pm_z = pm_noz - math.degrees(math.atan(fu / z))
    line("predicted GBW", eng(fu, "Hz"))
    line("p2 = gm6/(2*pi*CL)", f"{eng(p2, 'Hz')} = {p2 / fu:.2f} x GBW")
    f_cross = p2 * math.sqrt((-1 + math.sqrt(1 + 4 * (fu / p2) ** 2)) / 2)
    line("unity-gain frequency with p2", f"{eng(f_cross, 'Hz')}  (what stb reports; GBW = gm1/(2*pi*Cc) is the asymptote)")
    line("PM est. (RHP zero kept)", f"{pm_z:.1f} deg")
    line("PM est. (Rz = 1/gm6)", f"{pm_noz:.1f} deg  (ignores mirror pole and parasitic Cgs6)")
    if a.vdd:
        line("P = VDD*(I5+I6) (no bias branch)", eng(a.vdd * (i5 + i6), "W"))
    if a.gmgds_in and a.gmgds_load and a.gmgds_2nd and a.gmgds_2nd_load:
        a1 = a.gmid_in / (a.gmid_in / a.gmgds_in + a.gmid_load / a.gmgds_load)
        a2 = a.gmid_2nd / (a.gmid_2nd / a.gmgds_2nd + a.gmid_2nd_load / a.gmgds_2nd_load)
        line("A0 = A1*A2", f"{a1:.1f} x {a2:.1f} = {20 * math.log10(a1 * a2):.1f} dB")
    print("Mirror-balance rule: (W/L)6/(W/L)4 = 2*I6/I5 keeps the first-stage output at the right DC level (zero systematic offset).")
    if a.lut_in or a.lut_load or a.lut_2nd or a.lut_tail:
        miller_from_lut(a, cc, i5, i6, gm1_eff, gm6, fu)


def miller_from_lut(a, cc, i5, i6, gm1, gm6, fu):
    """Device table, A0, parasitic-aware PM and headroom of the two-stage Miller op-amp from the PDK tables."""
    if not (a.lut_in and a.lut_load and a.lut_2nd and a.lut_tail):
        sys.exit("ERROR: give --lut-in, --lut-load, --lut-2nd and --lut-tail (tail M5 and output sink M7 share one table).")
    m1, m3 = lut_point(a.lut_in, a.gmid_in), lut_point(a.lut_load, a.gmid_load)
    m6, m5 = lut_point(a.lut_2nd, a.gmid_2nd), lut_point(a.lut_tail, a.gmid_tail)
    m7 = lut_point(a.lut_tail, a.gmid_2nd_load)
    i1 = i5 / 2
    print("From the LUT (W in the table's width unit):")
    print("  device        gm/ID   L       ID          W        gm/gds  |VGS|   Vdsat   fT")
    rows = (("M1/M2 input", m1, a.gmid_in, i1), ("M3/M4 load", m3, a.gmid_load, i1), ("M5 tail", m5, a.gmid_tail, i5),
            ("M6 2nd stage", m6, a.gmid_2nd, i6), ("M7 sink", m7, a.gmid_2nd_load, i6))
    for name, rec, gid, cur in rows:
        print(f"  {name:<13} {gid:<7g} {rec['l']:<7g} {eng(cur, 'A'):<11} {cur / rec['id_w']:<8.3g} "
              f"{rec.get('gm_gds', float('nan')):<7.1f} {rec.get('vgs', float('nan')):<7.3f} {rec['vdsat']:<7.3f} "
              f"{eng(rec['ft'], 'Hz') if 'ft' in rec else '-'}")
    w4, w6 = i1 / m3["id_w"], i6 / m6["id_w"]
    ratio = 2 * i6 / i5
    if abs(m6["l"] - m3["l"]) > 1e-12 or abs(a.gmid_2nd - a.gmid_load) > 1e-9:
        dv = (m6.get("vgs", 0) - m3.get("vgs", 0)) * 1e3
        print(f"  UNBALANCED: M6 (gm/ID {a.gmid_2nd:g}, L {m6['l']:g}) and M3/M4 (gm/ID {a.gmid_load:g}, L {m3['l']:g}) differ: "
              f"node 1 rests at VDD - |VGS3| but M6 wants |VGS6| ({dv:+.0f} mV apart).\n"
              "  The loop removes the difference with an input offset of about that voltage / A1 and M4 leaves its "
              "matched bias. Use the same L and gm/ID for M6 as for M3/M4.")
    else:
        print(f"  Balance: M6 = {ratio:.3g} x M4 (same L, same finger width; W6/W4 = 2*I6/I5). Use an integer number of "
              f"unit fingers: {max(1, round(ratio))} x.")
    if abs(a.gmid_2nd_load - a.gmid_tail) > 1e-9:
        print("  NOTE: M7 and M5 mirror the same reference: give them the same L and gm/ID (ratio I6/I5 by finger count).")
    else:
        print(f"  Mirror: M7 = {i6 / i5:.3g} x M5 (same L, same finger width).")
    if all("gm_gds" in r for r in (m1, m3, m6, m7)):
        a1 = a.gmid_in / (a.gmid_in / m1["gm_gds"] + a.gmid_load / m3["gm_gds"])
        a2 = a.gmid_2nd / (a.gmid_2nd / m6["gm_gds"] + a.gmid_2nd_load / m7["gm_gds"])
        line("A0 from the LUT", f"{a1:.1f} x {a2:.1f} = {20 * math.log10(a1 * a2):.1f} dB  (gds at the table's |VDS|: "
                                "an upper bound; see the value at the devices' own |VDS| below)")
    pm = 90.0
    if "cgg_w" in m6:
        c1 = m6["cgg_w"] * w6                       # node 1 is loaded mainly by the gate of M6
        p2 = gm6 * cc / (2 * math.pi * (c1 * a.cl + cc * (c1 + a.cl)))
        line("Cgg6 (load of node 1)", f"{eng(c1, 'F')} = {c1 / cc:.2f} x Cc  (keep <= 0.5)")
        line("p2 with Cgg6", f"{eng(p2, 'Hz')} = {p2 / fu:.2f} x GBW")
        pm -= math.degrees(math.atan(fu / p2))
    else:
        pm -= math.degrees(math.atan(fu / (gm6 / (2 * math.pi * a.cl))))
    if "ft" in m3:
        fp = m3["ft"] / 2
        pm += -math.degrees(math.atan(fu / fp)) + math.degrees(math.atan(fu / (2 * fp)))
        line("mirror pole ~ fT_load/2", f"{eng(fp, 'Hz')} = {fp / fu:.1f} x GBW")
    z = gm6 / (2 * math.pi * cc)
    line("PM est. with these parasitics", f"{pm:.1f} deg with Rz = 1/gm6; {pm - math.degrees(math.atan(fu / z)):.1f} deg without Rz")
    if not (a.vdd and a.vcm is not None and all("vgs" in r for r in (m1, m3, m6))):
        print("  (give --vdd and --vcm, with tables that have a vgs column, for the headroom check)")
        return
    vcm = a.vcm if a.input_type == "n" else a.vdd - a.vcm        # measured from the tail-side rail
    m = 0.05
    v_tail = vcm - m1["vgs"]
    v1 = a.vdd - m3["vgs"]                                       # node 1 (and the mirror node) when balanced
    rail = "ground" if a.input_type == "n" else "VDD (PMOS input: each headroom is that device's |VDS|)"
    print(f"Headroom at VCM = {a.vcm:g} V, VDD = {a.vdd:g} V, 50 mV margin; tail-side rail = {rail}:")
    # output DC level, measured from the tail-side rail; a unity-gain buffer has it at VCM
    vo = vcm if a.vout is None else (a.vout if a.input_type == "n" else a.vdd - a.vout)
    where = "VCM (buffer)" if a.vout is None else f"{a.vout:g} V"
    checks = [("M5 tail: VDS5 = VCM - VGS1", v_tail, m5["vdsat"] + m),
              ("M1/M2: VDS = (VDD - VGS3) - Vtail", v1 - v_tail, m1["vdsat"] + m),
              (f"M6 with the output at {where}", a.vdd - vo, m6["vdsat"] + m),
              (f"M7 with the output at {where}", vo, m7["vdsat"] + m)]
    short = 0
    for label, have, need in checks:
        ok = have >= need
        short += not ok
        print(f"  {'ok   ' if ok else 'SHORT'} {label:<36} {have * 1e3:7.0f} mV, needs {need * 1e3:.0f} mV "
              f"({(have - need) * 1e3:+.0f} mV)")
    if all("gm_gds" in r for r in (m1, m3, m6, m7)):
        vds = {"M2": v1 - v_tail, "M4": m3["vgs"], "M6": a.vdd - vo, "M7": vo}
        g = {name: gain_at(rec, vds[name]) for name, rec in (("M2", m1), ("M4", m3), ("M6", m6), ("M7", m7))}
        a1 = a.gmid_in / (a.gmid_in / g["M2"][0] + a.gmid_load / g["M4"][0])
        a2 = a.gmid_2nd / (a.gmid_2nd / g["M6"][0] + a.gmid_2nd_load / g["M7"][0])
        notes = "; ".join(sorted({n for _, n in g.values() if n}))
        line("A0 at the devices' own |VDS|", f"{a1:.1f} x {a2:.1f} = {20 * math.log10(a1 * a2):.1f} dB  ("
             + ", ".join(f"{name} gm/gds {g[name][0]:.0f} at {vds[name] * 1e3:.0f} mV" for name in g) + ")"
             + (f"  [{notes}]" if notes else ""))
    cm_min = m1["vgs"] + m5["vdsat"] + m
    cm_max = v1 + m1["vgs"] - m1["vdsat"] - m
    line("input CM range (all saturated)", real_range(cm_min, cm_max, a.vdd, a.input_type))
    line("output range", real_range(m7["vdsat"] + m, a.vdd - m6["vdsat"] - m, a.vdd, a.input_type))
    if short or cm_min >= cm_max:
        print("  Headroom is short: raise gm/ID (lower VGS and Vdsat) of the SHORT device or of the device that "
              "sets its node, move VCM, or use the other input type. Do not simulate this sizing.")
    elif cm_max - cm_min < 0.1:
        print(f"  NOTE: the input CM window is only {(cm_max - cm_min) * 1e3:.0f} mV wide at this VDD and corner. "
              "Repeat this check with the minimum VDD; the slow corner and the body effect of the input pair "
              "(about 0.15..0.3 x Vtail more VGS) usually close such a window. Consider the other input type.")


def cmd_fc(a):
    """Folded-cascode OTA (single-ended output, low-voltage cascode mirror) from two PDK tables."""
    print("Folded-cascode OTA first-pass sizing from the LUT. Roles (card naming): M1/M2 input, M0 tail, M3/M4 folding-side")
    print("  current sources, M5/M6 folding cascodes, M7/M8 mirror cascodes, M9/M10 mirror (low-voltage cascode mirror).")
    same, other = (a.lut_n, a.lut_p) if a.input_type == "n" else (a.lut_p, a.lut_n)   # same type as the input pair / opposite
    gm1 = 2 * math.pi * a.gbw * a.gbw_margin * a.cl
    i1 = gm1 / a.gmid_in
    i0, icas = 2 * i1, a.icas_ratio * i1
    i3 = i1 + icas
    dev = {
        "M1/M2 input": (lut_point(f"{same}:{a.l_in}", a.gmid_in), a.gmid_in, i1),
        "M0 tail": (lut_point(f"{same}:{a.l_tail}", a.gmid_tail), a.gmid_tail, i0),
        "M3/M4 source": (lut_point(f"{other}:{a.l_src}", a.gmid_src), a.gmid_src, i3),
        "M5/M6 cascode": (lut_point(f"{other}:{a.l_cas}", a.gmid_cas), a.gmid_cas, icas),
        "M7/M8 cascode": (lut_point(f"{same}:{a.l_mcas}", a.gmid_mcas), a.gmid_mcas, icas),
        "M9/M10 mirror": (lut_point(f"{same}:{a.l_mir}", a.gmid_mir), a.gmid_mir, icas),
    }
    line("gm1 = 2*pi*GBW*CL (x margin)", f"{eng(gm1, 'S')}  (margin {a.gbw_margin})")
    line("ID1, I0 tail, Icas, ID3", f"{eng(i1, 'A')}, {eng(i0, 'A')}, {eng(icas, 'A')}, {eng(i3, 'A')}")
    line("supply current = 2*ID3", f"{eng(2 * i3, 'A')}" + (f"  ({eng(a.vdd * 2 * i3, 'W')}, bias branches not included)" if a.vdd else ""))
    line("SR = min(I0, ID3)/CL", f"{min(i0, i3) / a.cl / 1e6:.3g} V/us")
    print("  device         gm/ID   L       ID          W        |VGS|   Vdsat   gm         Cgg")
    for name, (rec, gid, cur) in dev.items():
        w = cur / rec["id_w"]
        print(f"  {name:<14} {gid:<7g} {rec['l']:<7g} {eng(cur, 'A'):<11} {w:<8.3g} {rec.get('vgs', float('nan')):<7.3f} "
              f"{rec['vdsat']:<7.3f} {eng(gid * cur, 'S'):<10} {eng(rec['cgg_w'] * w, 'F') if 'cgg_w' in rec else '-'}")
    m1, m0, m3, m5, m7, m9 = (dev[k][0] for k in dev)
    if not (a.vdd and all("vgs" in r for r in (m1, m5, m7, m9))):
        print("  (give --vdd and tables with a vgs column for bias voltages, headroom, gain and the folding pole)")
        return
    m = 0.05
    vds3, vds9 = m3["vdsat"] + a.src_margin, m9["vdsat"] + a.src_margin
    v_fold = a.vdd - vds3                           # folding node, measured from the tail-side rail
    v_nx = m9["vgs"]                                # mirror diode node (low-voltage cascode mirror), from the tail-side rail
    out_lo, out_hi = vds9 + m7["vdsat"] + m, v_fold - m5["vdsat"] - m
    vout = a.vout if a.vout is not None else (out_lo + out_hi) / 2
    vcm = None if a.vcm is None else (a.vcm if a.input_type == "n" else a.vdd - a.vcm)
    if a.input_type == "p":
        vout = a.vdd - vout if a.vout is not None else vout
    rail = "ground" if a.input_type == "n" else "VDD"
    other_rail = "VDD" if a.input_type == "n" else "ground"
    print(f"Bias voltages (source devices get Vdsat + {a.src_margin * 1e3:.0f} mV):")
    line("folding cascode gate (M5/M6)", f"{vds3 + m5['vgs']:.3f} V from {other_rail}")
    line("mirror cascode gate (M7/M8)", f"{vds9 + m7['vgs']:.3f} V from {rail}")
    line("folding nodes", f"{vds3:.3f} V from {other_rail}")
    print(f"Headroom at VDD = {a.vdd:g} V, 50 mV margin (each line is that device's |VDS|):")
    checks = [("M7 on the diode side: |VGS9| - VDS9", v_nx - vds9, m7["vdsat"] + m),
              ("M5 on the diode side", v_fold - v_nx, m5["vdsat"] + m),
              ("M6 with the output at Vout", v_fold - vout, m5["vdsat"] + m),
              ("M8 with the output at Vout", vout - vds9, m7["vdsat"] + m)]
    if vcm is not None:
        v_tail = vcm - m1["vgs"]
        checks += [("M0 tail: VCM - VGS1", v_tail, m0["vdsat"] + m), ("M1/M2: folding node - Vtail", v_fold - v_tail, m1["vdsat"] + m)]
    short = 0
    for label, have, need in checks:
        ok = have >= need
        short += not ok
        print(f"  {'ok   ' if ok else 'SHORT'} {label:<36} {have * 1e3:7.0f} mV, needs {need * 1e3:.0f} mV ({(have - need) * 1e3:+.0f} mV)")
    line("output range", real_range(out_lo, out_hi, a.vdd, a.input_type))
    cm_lo, cm_hi = m1["vgs"] + m0["vdsat"] + m, v_fold + m1["vgs"] - m1["vdsat"] - m
    line("input CM range (all saturated)", real_range(cm_lo, cm_hi, a.vdd, a.input_type) + "  (may pass the rail)")
    if max(out_lo, cm_lo) >= min(out_hi, cm_hi):
        print("  NOTE: the input CM range and the output range do not overlap: a unity-gain buffer cannot work. Use the\n"
              "  amplifier with different input and output common modes (bench: a DC source in the feedback wire).")
    if short or out_lo >= out_hi:
        print("  Headroom is short: raise gm/ID of the SHORT device, lower --src-margin, or use fewer stacked devices "
              "(two-stage). Do not simulate this sizing.")
    if all("gm_gds" in r for r in (m1, m3, m5, m7, m9)):
        vds1 = v_fold - (vcm - m1["vgs"]) if vcm is not None else a.vdd / 2
        g1, g3, g9 = gain_at(m1, vds1)[0], gain_at(m3, vds3)[0], gain_at(m9, vds9)[0]
        g5, g7 = gain_at(m5, v_fold - vout)[0], gain_at(m7, vout - vds9)[0]
        gds1, gds3, gds9 = gm1 / g1, a.gmid_src * i3 / g3, a.gmid_mir * icas / g9
        r_fold, r_mir = g5 / (gds1 + gds3), g7 / gds9
        a0 = gm1 * r_fold * r_mir / (r_fold + r_mir)
        line("A0 at the devices' own |VDS|", f"{a0:.0f} V/V = {20 * math.log10(a0):.1f} dB  (folding side {eng(r_fold, 'Ohm')}, "
             f"mirror side {eng(r_mir, 'Ohm')}; output at {vout if a.input_type == 'n' else a.vdd - vout:.3f} V)")
        lim = "folding side: lengthen M3/M4 or M1/M2, or give M6 more |VDS|" if r_fold < r_mir else "mirror side: lengthen M9/M10"
        line("gain is limited by", lim)
    gm3, gm5, gm9 = a.gmid_src * i3, a.gmid_cas * icas, a.gmid_mir * icas
    if all("cgg_w" in r for r in (m1, m3, m5, m9)):
        w = {k: dev[k][2] / dev[k][0]["id_w"] for k in dev}
        c_fold = m5["cgg_w"] * w["M5/M6 cascode"] + a.cj_ratio * (m1["cgg_w"] * w["M1/M2 input"] + m3["cgg_w"] * w["M3/M4 source"])
        fp2 = gm5 / (2 * math.pi * c_fold)
        fu = gm1 / (2 * math.pi * a.cl)
        fpm = gm9 / (2 * math.pi * 2 * m9["cgg_w"] * w["M9/M10 mirror"])
        pm = 90 - math.degrees(math.atan(fu / fp2)) - math.degrees(math.atan(fu / fpm)) + math.degrees(math.atan(fu / (2 * fpm)))
        line("C_fold (estimate)", f"{eng(c_fold, 'F')} = Cgg5 + {a.cj_ratio:g} x (Cgg1 + Cgg3)  (drain capacitance is a guess: verify)")
        line("folding pole fp2", f"{eng(fp2, 'Hz')} = {fp2 / fu:.1f} x GBW (want >= 3)")
        line("mirror pole", f"{eng(fpm, 'Hz')} = {fpm / fu:.1f} x GBW")
        line("PM estimate", f"{pm:.0f} deg at GBW {eng(fu, 'Hz')}")
    kt4 = 4 * K_B * (a.temp + 273.15)
    vn2 = 2 * kt4 * (2 / 3) / gm1 * (1 + gm3 / gm1 + gm9 / gm1)
    line("thermal input noise", f"{math.sqrt(vn2) * 1e9:.3g} nV/sqrt(Hz)  (x(1 + gm3/gm1 + gm9/gm1) = x{1 + gm3 / gm1 + gm9 / gm1:.2f}; "
                                "flicker not included)")
    print("Next: build the bench, read back OP (currents, vds - vdsat of M3, M5, M7, M9) and compare with these numbers.")


def lut_by_idw(spec: str, id_w: float) -> dict[str, float]:
    """Row of a table at a given current density ID/W (a fixed-size device at another current). spec = <file.csv>:<L>."""
    path, sep, l = spec.rpartition(":")
    if not sep or not path:
        sys.exit(f"ERROR: write the table as <file.csv>:<L> (got {spec!r})")
    data = load_lut(path)
    match = [lv for lv in data if math.isclose(lv, num(l), rel_tol=1e-6)]
    if not match:
        sys.exit(f"ERROR: L={l} not in LUT. Available L: {sorted(data)}")
    pts = sorted(data[match[0]], key=lambda r: r["id_w"])
    if id_w <= pts[0]["id_w"]:
        return dict(pts[0], _clamped=1.0)                  # below the table: deep weak inversion, gm/ID saturates
    if id_w >= pts[-1]["id_w"]:
        sys.exit(f"ERROR: ID/W = {id_w:.3g} is above the table range for L={l} (max {pts[-1]['id_w']:.3g}).")
    k = bisect.bisect_left([r["id_w"] for r in pts], id_w)
    p0, p1 = pts[k - 1], pts[k]
    t = math.log(id_w / p0["id_w"]) / math.log(p1["id_w"] / p0["id_w"])
    return {key: p0[key] + t * (p1[key] - p0[key]) for key in p0 if key in p1}


def cmd_ldo(a):
    """LDO with a PMOS pass device and output capacitor: pass size, gate range, loop at light and heavy load."""
    print("LDO first-pass check (PMOS pass device, output capacitor with ESR; current-defined load unless --rload).")
    mx = lut_point(a.lut_pass, a.gmid_pass)
    w = a.il_max / mx["id_w"]
    mn = lut_by_idw(a.lut_pass, a.il_min / w)
    a_ea = 10 ** (a.a_ea_db / 20)
    ro_ea = a_ea / a.gm_ea
    line("pass device W at IL,max", f"{w:.4g} (table width unit), gm/ID {a.gmid_pass:g}, |VGS| {mx.get('vgs', float('nan')):.3f} V, "
                                    f"Vdsat {mx['vdsat']:.3f} V")
    line("pass device at IL,min", f"gm/ID {mn['gm_id']:.1f}, |VGS| {mn.get('vgs', float('nan')):.3f} V"
         + ("  (below the table: leakage region, add a bleed current)" if "_clamped" in mn else ""))
    vin_lo = a.vin_min if a.vin_min else a.vin
    if "vgs" in mx and "vgs" in mn:
        line("gate range the EA must drive", f"{vin_lo - mx['vgs']:.3f} V (VIN,min {vin_lo:g}, IL,max) .. "
                                              f"{a.vin - mn['vgs']:.3f} V (VIN {a.vin:g}, IL,min)")
        line("load regulation, whole range", f"{(mx['vgs'] - mn['vgs']) / (a.beta * a_ea) * 1e3:.3g} mV = "
                                             "(|VGS|max - |VGS|min)/(beta*A_EA)")
    vds_lo = vin_lo - a.vout
    line("pass |VDS| at VIN,min", f"{vds_lo * 1e3:.0f} mV vs Vdsat {mx['vdsat'] * 1e3:.0f} mV "
         + ("-> saturated" if vds_lo >= mx["vdsat"] + 0.05 else "-> at or inside dropout: loop gain and PSRR collapse here"))
    print(f"  EA: {a.a_ea_db:g} dB, gm {eng(a.gm_ea, 'S')} -> Ro {eng(ro_ea, 'Ohm')}. Its input CM range must contain "
          f"{a.beta * a.vout:.3f} V and its output range the gate range above, both at VIN,min: run the OTA calculator "
          "with --vdd <VIN,min> --vcm <that voltage>.")
    z = 1 / (2 * math.pi * a.esr * a.cout) if a.esr else None
    print("  load      gm_P       Rout       T(0)     p_out      p_gate     UGF        PM")
    for name, rec, il in (("IL,max", mx, a.il_max), ("IL,min", mn, a.il_min)):
        gm_p = rec["gm_id"] * il
        ro = gain_at(rec, a.vin - a.vout)[0] / gm_p
        rout = ro * (a.vout / il) / (ro + a.vout / il) if a.rload else ro
        t0 = a.beta * a_ea * gm_p * rout
        c_gate = rec["cgg_w"] * w * (1 + a.cgd_ratio * (1 + gm_p * rout)) if "cgg_w" in rec else float("nan")
        p_out, p_gate = 1 / (2 * math.pi * rout * a.cout), 1 / (2 * math.pi * ro_ea * c_gate)
        lo, hi = p_out * 1e-3, max(p_out, p_gate, z or 0) * 1e4       # unity crossing of |T| by bisection (log scale)

        def mag(f):
            g = t0 / math.hypot(1, f / p_out) / math.hypot(1, f / p_gate)
            return g * math.hypot(1, f / z) if z else g

        for _ in range(200):
            mid = math.sqrt(lo * hi)
            lo, hi = (mid, hi) if mag(mid) > 1 else (lo, mid)
        fu = math.sqrt(lo * hi)
        pm = 180 - math.degrees(math.atan(fu / p_out)) - math.degrees(math.atan(fu / p_gate))
        pm += math.degrees(math.atan(fu / z)) if z else 0
        print(f"  {name:<9} {eng(gm_p, 'S'):<10} {eng(rout, 'Ohm'):<10} {20 * math.log10(t0):<5.1f} dB {eng(p_out, 'Hz'):<10} "
              f"{eng(p_gate, 'Hz'):<10} {eng(fu, 'Hz'):<10} {pm:.0f} deg")
    if z:
        line("ESR zero", eng(z, "Hz"))
    print("  p_gate uses Cgate = Cgg*(1 + cgd_ratio*(1 + gm_P*Rout)); the drain capacitance share is a guess: verify with stb at "
          "IL,min, a middle load and IL,max.")


# ---------------------------------------------------------------- stability

def unwrap(ph):
    out = [ph[0]]
    for p in ph[1:]:
        d = p - out[-1]
        d -= 360 * round(d / 360)
        out.append(out[-1] + d)
    return out


def interp_log(f0, f1, y0, y1, t):
    return 10 ** (math.log10(f0) + t * (math.log10(f1) - math.log10(f0)))


def margins(freq, mag_db, phase_deg):
    ph = unwrap(phase_deg)
    shift = 180 if abs(((ph[0] + 180) % 360) - 180) > 90 else 0  # DC phase near +-180 -> Spectre-style
    norm = [p - shift for p in ph]
    norm0 = norm[0]
    norm = [p - 360 * round(norm0 / 360) for p in norm]
    pms, gms = [], []
    for i in range(len(freq) - 1):
        m0, m1 = mag_db[i], mag_db[i + 1]
        if (m0 >= 0 > m1) or (m0 < 0 <= m1):
            t = m0 / (m0 - m1)
            fc = interp_log(freq[i], freq[i + 1], m0, m1, t)
            pc = norm[i] + t * (norm[i + 1] - norm[i])
            pms.append((fc, 180 + pc, "down" if m0 >= 0 else "up"))
        p0, p1 = norm[i] + 180, norm[i + 1] + 180
        for k in range(math.floor(min(p0, p1) / 360), math.floor(max(p0, p1) / 360) + 1):
            target = 360 * k
            if (p0 - target) * (p1 - target) < 0 or p1 == target:
                t = (p0 - target) / (p0 - p1)
                fc = interp_log(freq[i], freq[i + 1], p0, p1, t)
                mc = m0 + t * (m1 - m0)
                gms.append((fc, -mc))
    return shift, pms, gms


def cmd_pm(a):
    header, rows = read_csv(a.csv)
    f = column(header, rows, "freq", "f", "frequency")
    mag = column(header, rows, "mag_db", "db", "gain_db")
    ph = column(header, rows, "phase_deg", "phase", "ph")
    if mag is None or ph is None:
        re_ = column(header, rows, "re", "real")
        im_ = column(header, rows, "im", "imag")
        if re_ is None or im_ is None:
            sys.exit("CSV needs freq + (mag_db, phase_deg) or freq + (re, im)")
        mag = [20 * math.log10(math.hypot(x, y)) for x, y in zip(re_, im_)]
        ph = [math.degrees(math.atan2(y, x)) for x, y in zip(re_, im_)]
    if f is None:
        sys.exit("CSV needs a freq column")
    shift, pms, gms = margins(f, mag, ph)
    print(f"Loop-gain margins from {a.csv} ({len(f)} points, {eng(f[0], 'Hz')} .. {eng(f[-1], 'Hz')})")
    line("DC gain", f"{mag[0]:.1f} dB")
    line("phase convention", "DC phase ~180 deg (Spectre stb style), PM = phase at crossing" if shift else "DC phase ~0 deg, PM = 180 + phase at crossing")
    if not pms:
        print("  NO unity-gain crossing in data -> phase margin NOT ESTABLISHED. Extend the sweep.")
    for fc, pm, d in pms:
        line(f"unity crossing ({d})", f"f = {eng(fc, 'Hz')}, PM = {pm:.1f} deg")
    if len(pms) > 1:
        print("  WARNING: multiple unity crossings -> a single PM number is not sufficient; inspect the full Bode/Nyquist plot.")
    for fc, gm in gms:
        line("phase -180 crossing", f"f = {eng(fc, 'Hz')}, GM = {gm:.1f} dB")
    if not gms:
        print("  no -180 deg phase crossing in data -> gain margin not established in this band")
    if pms:
        worst = min(p for _, p, _ in pms)
        verdict = "PASS" if worst >= a.pm_min else "FAIL"
        line(f"worst PM vs min {a.pm_min}", f"{worst:.1f} deg -> {verdict}")


# ---------------------------------------------------------------- noise / sampling / mismatch

def trapz(x, y):
    return sum((x[i + 1] - x[i]) * (y[i] + y[i + 1]) / 2 for i in range(len(x) - 1))


def cmd_noise(a):
    header, rows = read_csv(a.csv)
    f = column(header, rows, "freq", "f")
    v = column(header, rows, "vn", "v_per_rthz", "noise", "out")
    if f is None or v is None:
        sys.exit("CSV needs columns freq and vn (V/sqrt(Hz))")
    f1 = a.f1 if a.f1 is not None else f[0]
    f2 = a.f2 if a.f2 is not None else f[-1]
    pts = [(x, y * y) for x, y in zip(f, v) if f1 <= x <= f2]
    if len(pts) < 2:
        sys.exit("fewer than 2 points inside the band")
    total = trapz([p[0] for p in pts], [p[1] for p in pts])
    rms = math.sqrt(total)
    print("Integrated noise: RMS = sqrt( integral of vn^2 df )  (density squared FIRST)")
    line("band", f"{eng(pts[0][0], 'Hz')} .. {eng(pts[-1][0], 'Hz')} ({len(pts)} pts)")
    line("RMS", eng(rms, "V"))
    if a.gain:
        line("input-referred RMS (/gain)", eng(rms / a.gain, "V"))


def cmd_ktc(a):
    kt = K_B * (a.temp + 273.15)
    print("Sampling noise: vn_rms = sqrt(k*T/C)  (single-ended; differential sampling on 2 caps: sqrt(2kT/C))")
    if a.c:
        line("C", eng(a.c, "F"))
        line("vn_rms", eng(math.sqrt(kt / a.c), "V"))
    if a.vn:
        line("target vn_rms", eng(a.vn, "V"))
        line("C min = kT/vn^2", eng(kt / a.vn ** 2, "F"))
    if a.bits and a.vfs:
        lsb = a.vfs / 2 ** a.bits
        qn = lsb / math.sqrt(12)
        line("LSB, quant. noise", f"{eng(lsb, 'V')}, {eng(qn, 'V')} rms")
        line("C for kT/C = quant. noise", eng(kt / qn ** 2, "F"))


def cmd_pelgrom(a):
    print("Pelgrom: sigma(dVT) = AVT/sqrt(W*L)  (AVT in mV*um, W,L in um; pair difference)")
    if a.w and a.l:
        s = a.avt / math.sqrt(a.w * a.l)
        line("W*L", f"{a.w * a.l:.4g} um^2")
        line("sigma(dVT)", f"{s:.3g} mV  (3 sigma = {3 * s:.3g} mV)")
    if a.sigma_mv:
        wl = (a.avt / a.sigma_mv) ** 2
        line("target sigma", f"{a.sigma_mv} mV")
        line("W*L needed", f"{wl:.4g} um^2")
        if a.l:
            line("W at given L", f"{wl / a.l:.4g} um")
    print("NOTE: input-referred offset also includes load-mirror mismatch scaled by gm_load/gm_in; check with MC (classic spectre).")


def cmd_tc(a):
    if a.csv:
        header, rows = read_csv(a.csv)
        t = column(header, rows, "temp", "t", "temperature")
        v = column(header, rows, "vref", "v", "value")
        vmax, vmin, tmin, tmax = max(v), min(v), min(t), max(t)
        vnom = a.vnom if a.vnom else v[min(range(len(t)), key=lambda i: abs(t[i] - 27))]
    else:
        vmax, vmin, tmin, tmax, vnom = a.vmax, a.vmin, a.tmin, a.tmax, a.vnom
    tc = 1e6 * (vmax - vmin) / (vnom * (tmax - tmin))
    print("Box-method TC = 1e6*(Vmax-Vmin)/(Vnom*(Tmax-Tmin))  [ppm/C]")
    line("Vmax, Vmin, Vnom", f"{vmax:.6g}, {vmin:.6g}, {vnom:.6g} V")
    line("Tmin..Tmax", f"{tmin}..{tmax} C")
    line("TC", f"{tc:.2f} ppm/C   (spread {eng(vmax - vmin, 'V')})")


def cmd_jitter(a):
    header, rows = read_csv(a.csv)
    f = column(header, rows, "freq", "f", "offset")
    l = column(header, rows, "l_dbc", "pn", "dbc", "phase_noise")
    pts = [(x, 10 ** (y / 10)) for x, y in zip(f, l) if (a.f1 is None or x >= a.f1) and (a.f2 is None or x <= a.f2)]
    area = trapz([p[0] for p in pts], [p[1] for p in pts])
    sigma = math.sqrt(2 * area) / (2 * math.pi * a.fc)
    print("RMS jitter = sqrt(2*integral 10^(L/10) df)/(2*pi*fc), L = SSB dBc/Hz, spurs excluded")
    line("band", f"{eng(pts[0][0], 'Hz')} .. {eng(pts[-1][0], 'Hz')}")
    line("carrier", eng(a.fc, "Hz"))
    line("RMS jitter", eng(sigma, "s"))


def cmd_fom(a):
    if a.kind == "ota":
        fom = (a.gbw / 1e6) * (a.cl / 1e-12) / (a.p / 1e-3)
        print("OTA small-signal FoM = GBW[MHz]*CL[pF]/P[mW]  (higher is better)")
        line("FoM_S", f"{fom:.4g} MHz*pF/mW")
        if a.sr:
            line("FoM_L = SR[V/us]*CL[pF]/P[mW]", f"{(a.sr / 1e6) * (a.cl / 1e-12) / (a.p / 1e-3):.4g}")
    elif a.kind == "walden":
        fom = a.p / (2 ** a.enob * a.fs)
        print("Walden FoM = P/(2^ENOB*fs)  (lower is better)")
        line("FoM_W", eng(fom, "J/conv-step"))
    elif a.kind == "schreier":
        fom = a.sndr + 10 * math.log10(a.bw / a.p)
        print("Schreier FoM = SNDR + 10*log10(BW/P)  (higher is better)")
        line("FoM_S", f"{fom:.1f} dB")
    elif a.kind == "vco":
        if not (a.pn is not None and a.f0 and a.offset):
            sys.exit("fom vco needs --pn <dBc/Hz> --f0 <Hz> --offset <Hz> --p <W>")
        fom = a.pn - 20 * math.log10(a.f0 / a.offset) + 10 * math.log10(a.p / 1e-3)
        print("VCO FoM = L(df) - 20*log10(f0/df) + 10*log10(P/1mW)  (more negative is better)")
        line("FoM", f"{fom:.1f} dBc/Hz   (typical: ring -150 .. -165, LC -180 .. -195; better than that -> the noise setup is wrong)")
    elif a.kind == "pll":
        fom = 10 * math.log10(a.jitter ** 2 * (a.p / 1e-3))
        print("PLL jitter-power FoM = 10*log10(sigma_t^2 [s^2] * P/1mW)  (lower is better)")
        line("FoM", f"{fom:.1f} dB")


def cmd_step(a):
    header, rows = read_csv(a.csv)
    t = column(header, rows, "time", "t")
    v = column(header, rows, "v", "vout", "value", "out")
    if t is None or v is None:
        sys.exit("CSV needs columns time and v")
    if a.t_end is not None:                      # one edge of a pulse: ignore everything after t_end
        keep = bisect.bisect_right(t, a.t_end)
        if keep < 3:
            sys.exit("--t-end is before the first samples of the record")
        t, v = t[:keep], v[:keep]
    t0 = a.t_step if a.t_step is not None else t[0]
    if not t[0] <= t0 < t[-1]:
        sys.exit(f"--t-step {t0:g} s is outside the record ({t[0]:g} .. {t[-1]:g} s)")
    k0 = max(0, bisect.bisect_left(t, t0) - 1)
    v_init = v[k0]
    tail = [x for tt, x in zip(t, v) if tt >= t[-1] - a.tail_frac * (t[-1] - t0)]
    v_fin = sum(tail) / len(tail)
    step = v_fin - v_init
    print("Step response metrics (from exported transient; time must cover full settling)")
    line("initial / final", f"{v_init:.6g} / {v_fin:.6g} V  (step {step:+.4g} V)")
    if abs(step) < 1e-12 or abs(step) < 0.02 * (max(v[k0:]) - min(v[k0:])):
        if max(v[k0:]) - min(v[k0:]) > 1e-9:
            sys.exit(f"  the output moves by {eng(max(v[k0:]) - min(v[k0:]), 'V')} but ends where it started: the record holds a\n"
                     "  pulse (both edges) -> measure one edge at a time with --t-step <edge time> --t-end <time before the next edge>")
        sys.exit("  no step detected -> check stimulus (bench INVALID?)")
    sgn = 1 if step > 0 else -1

    def first_cross(level):
        for i in range(k0, len(t) - 1):
            a0, a1 = sgn * (v[i] - level), sgn * (v[i + 1] - level)
            if a0 < 0 <= a1:
                return t[i] + (t[i + 1] - t[i]) * (-a0) / (a1 - a0)
        return None

    t10, t20, t80, t90 = (first_cross(v_init + f * step) for f in (0.1, 0.2, 0.8, 0.9))
    if t10 and t90:
        line("10-90% rise/fall time", eng(t90 - t10, "s"))
    slopes = [abs(v[i + 1] - v[i]) / (t[i + 1] - t[i]) for i in range(k0, len(t) - 1) if t[i + 1] > t[i]]
    peak_slope = max(slopes) if slopes else 0.0
    if t20 and t80:
        line("average slope (20-80%)", f"{abs(0.6 * step / (t80 - t20)) / 1e6:.4g} V/us")
    line("maximum slope", f"{peak_slope / 1e6:.4g} V/us")
    if a.gbw and peak_slope:
        # small-signal (linear) response of a unity-gain loop: the slope cannot exceed 2*pi*GBW*step
        lin = 2 * math.pi * a.gbw * abs(step)
        if peak_slope > 0.6 * lin:
            line("regime", f"linear settling: the small-signal limit 2*pi*GBW*step is {lin / 1e6:.4g} V/us. This is NOT "
                           "the slew rate; slewing needs a larger step")
        else:
            line("regime", f"slew-limited: the maximum slope is the slew rate (small-signal limit {lin / 1e6:.4g} V/us)")
    elif t10 and t90 and peak_slope and peak_slope * (t90 - t10) / abs(step) > 1.8:
        # a first-order exponential has peak slope * t_rise / step = 2.2; slewing always gives less
        line("regime", f"linear settling (time constant ~{eng((t90 - t10) / 2.2, 's')}): this is NOT the slew rate. "
                       "Slewing needs a larger step")
    elif peak_slope:
        line("regime", "not decided from one record: give --gbw <loop unity-gain frequency>, or repeat with twice the "
                       "step (slope doubles = linear settling, slope unchanged = slew rate)")
    peak = max(sgn * (x - v_fin) for x in v[k0:])
    line("overshoot", f"{100 * max(0.0, peak) / abs(step):.2f} %")
    band = a.band_abs if a.band_abs is not None else a.band * abs(step)
    drift = max(tail) - min(tail)
    if drift > band:
        line("settling time", f"NOT SETTLED: output still moves {eng(drift, 'V')} in the final "
             f"{100 * a.tail_frac:.0f}% of the record (band {eng(band, 'V')}) -> extend tran stop time")
        return
    last_out = None
    for i in range(k0, len(t)):
        if abs(v[i] - v_fin) > band:
            last_out = t[i]
    if last_out is None:
        line("settling time", f"< first sample (band {eng(band, 'V')})")
    elif last_out >= t[-1]:
        line("settling time", f"NOT SETTLED within record (band {eng(band, 'V')}) -> extend tran stop time")
    else:
        nxt = t[bisect.bisect_right(t, last_out)]
        line(f"settling time to +-{eng(band, 'V')}", eng(nxt - t0, "s") + "  (from t_step)")


def crossings(t, v, level, rising=True):
    out = []
    for i in range(len(t) - 1):
        a0, a1 = v[i] - level, v[i + 1] - level
        if (a0 < 0 <= a1) if rising else (a0 > 0 >= a1):
            out.append(t[i] + (t[i + 1] - t[i]) * (-a0) / (a1 - a0))
    return out


def cmd_clock(a):
    """Frequency, duty cycle, edge times and period spread of a clock / oscillator waveform (time,v CSV)."""
    header, rows = read_csv(a.csv)
    t = column(header, rows, "time", "t")
    v = column(header, rows, "v", "vout", "value", "out")
    if t is None or v is None:
        sys.exit("CSV needs columns time and v")
    if a.t_start is not None:
        keep = [i for i, x in enumerate(t) if x >= a.t_start]
        t, v = [t[i] for i in keep], [v[i] for i in keep]
    if len(t) < 10:
        sys.exit("fewer than 10 samples after --t-start")
    lo, hi = min(v), max(v)
    level = a.threshold if a.threshold is not None else (lo + hi) / 2
    rise, fall = crossings(t, v, level, True), crossings(t, v, level, False)
    print("Clock waveform metrics (crossings of the threshold; give --t-start to skip start-up)")
    line("low / high / threshold", f"{lo:.4g} / {hi:.4g} / {level:.4g} V  (swing {hi - lo:.4g} V)")
    if len(rise) < 3:
        sys.exit(f"  only {len(rise)} rising crossing(s): not a running clock in this record -> check start-up, threshold, stop time")
    periods = [b - c for c, b in zip(rise, rise[1:])]
    mean = sum(periods) / len(periods)
    line("frequency", f"{eng(1 / mean, 'Hz')}  (mean of {len(periods)} periods, {eng(mean, 's')})")
    if fall:
        highs = []
        for r0, r1 in zip(rise, rise[1:]):
            f = next((x for x in fall if r0 < x < r1), None)
            if f is not None:
                highs.append((f - r0) / (r1 - r0))
        if highs:
            duty = sum(highs) / len(highs)
            line("duty cycle", f"{100 * duty:.2f} %  (error {100 * (duty - 0.5):+.2f} % = {eng((duty - 0.5) * mean, 's')})")
    p20, p80 = lo + 0.2 * (hi - lo), lo + 0.8 * (hi - lo)
    r20, r80 = crossings(t, v, p20, True), crossings(t, v, p80, True)
    f80, f20 = crossings(t, v, p80, False), crossings(t, v, p20, False)
    tr = [b - c for c in r20 for b in [next((x for x in r80 if x > c), None)] if b is not None and b - c < mean]
    tf = [b - c for c in f80 for b in [next((x for x in f20 if x > c), None)] if b is not None and b - c < mean]
    if tr and tf:
        line("rise / fall time (20-80%)", f"{eng(sum(tr) / len(tr), 's')} / {eng(sum(tf) / len(tf), 's')}  "
             f"({100 * (sum(tr) / len(tr) + sum(tf) / len(tf)) / mean / 0.6:.0f} % of the period spent in full edges)")
    if len(periods) >= 8:
        half = len(periods) // 2
        drift = (sum(periods[half:]) / (len(periods) - half)) / (sum(periods[:half]) / half) - 1
        sd = math.sqrt(sum((x - mean) ** 2 for x in periods) / (len(periods) - 1))
        line("period spread", f"{eng(sd, 's')} rms, {eng(max(periods) - min(periods), 's')} pk-pk"
             + (f"  (period still drifting {100 * drift:+.2f} % first half -> second half: not settled, raise --t-start)"
                if abs(drift) > 2e-3 else "  (without transient noise this is numerical / deterministic, not random jitter)"))
    if a.vdd:
        line("swing vs supply", f"{100 * (hi - lo) / a.vdd:.0f} % of {a.vdd:g} V")


def cmd_dnl(a):
    header, rows = read_csv(a.csv)
    code = column(header, rows, "code", "n", "index")
    val = column(header, rows, "value", "v", "phase", "delay", "gain", "out")
    if code is None or val is None:
        sys.exit("CSV needs columns code and value")
    pts = sorted(zip(code, val))
    v = [p[1] for p in pts]
    n = len(v)
    if n < 3:
        sys.exit("need at least 3 codes")
    if a.wrap:  # unwrap values that wrap at a period (phase interpolator delay vs code)
        out = [v[0]]
        for x in v[1:]:
            d = x - out[-1]
            d -= a.wrap * round(d / a.wrap)
            if a.increasing and d < -a.wrap / 4:
                d += a.wrap
            out.append(out[-1] + d)
        v = out
    if a.lsb:
        lsb = a.lsb
    elif a.wrap and a.full_circle:
        lsb = a.wrap / n
    else:
        lsb = (v[-1] - v[0]) / (n - 1)
    steps = [v[i + 1] - v[i] for i in range(n - 1)]
    if a.wrap and a.full_circle:
        steps.append(v[0] + a.wrap * (1 if lsb > 0 else -1) - v[-1])
    dnl = [s_ / lsb - 1 for s_ in steps]
    inl = [(v[i] - v[0]) / lsb - i for i in range(n)]
    if a.wrap and a.full_circle:
        mean = sum(inl) / n
        inl = [x - mean for x in inl]
    kd = max(range(len(dnl)), key=lambda i: abs(dnl[i]))
    ki = max(range(n), key=lambda i: abs(inl[i]))
    print(f"Step uniformity of {a.csv}: {n} codes" + (f", values unwrapped at period {eng(a.wrap, a.unit)}" if a.wrap else ""))
    line("LSB (average step)", eng(lsb, a.unit) + ("  (period / codes)" if a.wrap and a.full_circle else "  (endpoint fit)"))
    line("step min / max", f"{eng(min(steps), a.unit)} / {eng(max(steps), a.unit)}  (ratio max/min {max(steps) / min(steps):.2f})" if min(steps) > 0 else f"{eng(min(steps), a.unit)} / {eng(max(steps), a.unit)}")
    line("max |DNL|", f"{abs(dnl[kd]):.3f} LSB at code {pts[kd][0]:g} -> next")
    line("max |INL|", f"{abs(inl[ki]):.3f} LSB = {eng(abs(inl[ki]) * abs(lsb), a.unit)} at code {pts[ki][0]:g}")
    mono = all(s_ * lsb > 0 for s_ in steps)
    line("monotonic", "yes" if mono else "NO: " + ", ".join(f"{pts[i][0]:g}" for i in range(len(steps)) if steps[i] * lsb <= 0)[:80])
    verdict = "PASS" if mono and abs(dnl[kd]) <= a.dnl_max and abs(inl[ki]) <= a.inl_max else "FAIL"
    line(f"vs limits DNL {a.dnl_max:g}, INL {a.inl_max:g} LSB", verdict)


def cmd_sh(a):
    if a.t_track is None:
        if not a.fs:
            sys.exit("give --fs (and --track-frac) or --t-track")
        t_track = a.track_frac / a.fs
    else:
        t_track = a.t_track
    kt = K_B * (a.temp + 273.15)
    n_tau = (a.bits + 1) * math.log(2)          # settle to 1/2 LSB
    tau = t_track / n_tau
    print("Track-and-hold budget (single sampling capacitor CS per side)")
    line("track time", eng(t_track, "s"))
    line(f"settling to 1/2 LSB at {a.bits:g} bit", f"{n_tau:.2f} time constants -> tau <= {eng(tau, 's')}")
    line("tracking bandwidth needed", eng(1 / (2 * math.pi * tau), "Hz"))
    if a.cs:
        line("CS", eng(a.cs, "F"))
        line("total R allowed (switch + source)", eng(tau / a.cs, "Ohm") + "  (design the switch for <= 60 % of this)")
        vn = math.sqrt(kt / a.cs) * (math.sqrt(2) if a.differential else 1)
        line("kT/C noise" + (" (differential, 2 caps)" if a.differential else ""), eng(vn, "V") + " rms")
        if a.vfs:
            snr_t = 20 * math.log10((a.vfs / (2 * math.sqrt(2))) / vn)
            lsb = a.vfs / 2 ** a.bits
            snr_q = 6.02 * a.bits + 1.76
            line("LSB / quantization SNR", f"{eng(lsb, 'V')} / {snr_q:.1f} dB")
            line("thermal SNR (full-scale sine)", f"{snr_t:.1f} dB")
            parts = [10 ** (-snr_t / 10), 10 ** (-snr_q / 10)]
            if a.fin and a.jitter:
                snr_j = -20 * math.log10(2 * math.pi * a.fin * a.jitter)
                line("jitter SNR = -20log(2pi*fin*sigma)", f"{snr_j:.1f} dB  (fin {eng(a.fin, 'Hz')}, sigma {eng(a.jitter, 's')})")
                parts.append(10 ** (-snr_j / 10))
            tot = -10 * math.log10(sum(parts))
            line("combined SNR / ENOB", f"{tot:.1f} dB / {(tot - 1.76) / 6.02:.2f} bit")
            if snr_t < snr_q:
                line("CS for kT/C = quantization noise", eng(a.cs * 10 ** ((snr_q - snr_t) / 10), "F"))
    if a.fin and a.jitter is None and a.bits:
        sj = 10 ** (-(6.02 * a.bits + 1.76) / 20) / (2 * math.pi * a.fin)
        line("jitter for jitter SNR = quantization SNR", eng(sj, "s") + " rms")


def cmd_dac(a):
    b, bt = int(a.bits), int(a.thermo)
    if not 0 <= bt <= b:
        sys.exit("--thermo must be between 0 and --bits")
    bb = b - bt
    sig_u = 2 * a.inl / (a.nsigma * math.sqrt(2 ** b))
    print("Current-steering DAC unit sizing from matching (random mismatch of the LSB unit current)")
    line("bits (thermometer MSB + binary LSB)", f"{b} = {bt} + {bb}")
    line(f"INL target ({a.nsigma:g} sigma)", f"{a.inl:g} LSB -> sigma(INL) ~ 0.5*sqrt(2^B)*sigma_u")
    line("required sigma_u = sigma(I)/I of one LSB unit", f"{100 * sig_u:.2f} %")
    worst = math.sqrt(2 ** (bb + 1) - 1) if bt else math.sqrt(2 ** bb - 1)
    dnl = worst * sig_u
    line("worst-code sigma(DNL)", f"{dnl:.3f} LSB  ({a.nsigma:g} sigma: {a.nsigma * dnl:.2f} LSB) at the " + ("thermometer step" if bt else "binary major carry"))
    mono = a.nsigma * dnl < 1
    line("monotonic at that confidence", "yes" if mono else "NO -> use more thermometer bits (SS-LMS and calibration loops need monotonic DACs)")
    if a.avt:
        # single device: sigma(VT) = AVT/sqrt(2*W*L); sigma(I)/I = (gm/ID)*sigma(VT)
        wl = (a.gmid * a.avt * 1e-3) ** 2 / (2 * sig_u ** 2)
        line("gm/ID, AVT", f"{a.gmid:g} 1/V, {a.avt:g} mV*um  (Vdsat ~ {2 / a.gmid:.2f} V)")
        line("W*L of one LSB unit source", f"{wl:.3g} um^2")
        line("total source area (2^B - 1 units)", f"{wl * (2 ** b - 1):.4g} um^2")
        if a.l:
            line("W of the LSB unit at given L", f"{wl / a.l:.3g} um")
    if a.ilsb and a.r:
        fs = (2 ** b - 1) * a.ilsb
        line("I_LSB, load R per side", f"{eng(a.ilsb, 'A')}, {eng(a.r, 'Ohm')}")
        if a.steered:
            line("differential LSB = 2*I_LSB*R", eng(2 * a.ilsb * a.r, "V") + "  (every unit steered to P or N)")
            line("differential range", "+-" + eng(fs * a.r, "V") + "  (bipolar, sign included)")
            line("common-mode drop (constant)", eng(fs * a.r / 2, "V") + "  -> does not move with code")
        else:
            line("differential LSB = I_LSB*R", eng(a.ilsb * a.r, "V") + "  (magnitude DAC + sign switch)")
            line("differential range", "+-" + eng(fs * a.r, "V"))
            line("common-mode drop", "0 .. " + eng(fs * a.r / 2, "V") + "  -> MOVES with code (check the slicer/CM budget)")
        line("static current", eng(fs, "A"))


def cmd_enob(a):
    print("ENOB = (SINAD - 1.76)/6.02  (full-scale sine convention)")
    line("ENOB", f"{(a.sinad - 1.76) / 6.02:.2f} bits")


# ---------------------------------------------------------------- Nodal small-signal AC solver

def _solve_cpx(mat: list[list[complex]], rhs: list[complex]) -> list[complex]:
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-36:
            raise ValueError("singular small-signal nodal matrix (check conductances)")
        a[col], a[piv] = a[piv], a[col]
        inv = 1.0 / a[col][col]
        for r in range(col + 1, n):
            f = a[r][col] * inv
            if f:
                for c in range(col, n + 1):
                    a[r][c] -= f * a[col][c]
    x = [0j] * n
    for r in range(n - 1, -1, -1):
        s = a[r][n] - sum(a[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / a[r][r]
    return x


class _SmallSignalNet:
    def __init__(self):
        self.n = 0
        self.g: list[tuple[int, int, float]] = []
        self.c: list[tuple[int, int, float]] = []
        self.b: dict[int, float] = {}

    def node(self) -> int:
        self.n += 1
        return self.n - 1

    def _stamp(self, store, i, j, val: float):
        if not val:
            return
        store.append((i, i, val))
        if j is not None:
            store.extend(((j, j, val), (i, j, -val), (j, i, -val)))

    def cond(self, i, j, g: float):
        self._stamp(self.g, i, j, g)

    def cap(self, i, j, c: float):
        self._stamp(self.c, i, j, c)

    def vccs(self, out_node: int, ctrl_node: int, gm: float):
        # Controlled current gm*v[ctrl] drawn OUT of out_node to ground
        self.g.append((out_node, ctrl_node, gm))

    def rc_branch(self, i: int, j: int, c: float, r: float):
        if c <= 0:
            return
        if r <= 0:
            self.cap(i, j, c)
        else:
            mid = self.node()
            self.cap(i, mid, c)
            self.cond(mid, j, 1.0 / r)

    def eval_at(self, w: float, out_node: int) -> complex:
        mat = [[0j] * self.n for _ in range(self.n)]
        for i, j, g in self.g:
            mat[i][j] += g
        jw = 1j * w
        for i, j, c in self.c:
            mat[i][j] += jw * c
        rhs = [complex(self.b.get(i, 0.0), 0.0) for i in range(self.n)]
        return _solve_cpx(mat, rhs)[out_node]


def _unwrap_deg(vals_rad: list[float]) -> list[float]:
    out = [math.degrees(vals_rad[0])]
    shift = 0.0
    for prev, cur in zip(vals_rad, vals_rad[1:]):
        d = cur - prev
        while d + shift > math.pi:
            shift -= 2 * math.pi
        while d + shift < -math.pi:
            shift += 2 * math.pi
        out.append(math.degrees(cur + shift))
    return out


def _peak_to_zeta(peak_db: float) -> float:
    if peak_db <= 0.01:
        return 0.707
    mp = 10 ** (peak_db / 20.0)
    # Exact 2nd-order resonance relation Mp = 1 / (2*zeta*sqrt(1 - zeta^2)) for zeta < 0.707
    disc = max(0.0, 1.0 - 1.0 / (mp * mp))
    return math.sqrt(max(0.0, 0.5 * (1.0 - math.sqrt(disc))))


def cmd_nodal(a):
    net = _SmallSignalNet()
    gfloor = 1e-12
    if a.mode in ("miller2", "nmc", "rnmc"):
        g1 = max(a.g1, gfloor)
        g2 = max(a.g2, gfloor)
        n1 = net.node()
        net.b[n1] = a.gm1                     # +gm1*Vin injected into stage-1 node -> v1 > 0
        net.cond(n1, None, g1)
        net.cap(n1, None, a.c1)
        if a.mode == "miller2":
            n2 = net.node()
            # Inverting 2nd stage: v2 = -(gm2/g2)*v1 when Vin goes into - terminal; for loop gain T(s),
            # stage1 (-gm1) * stage2 (-gm2) gives +A0. Stamp -gm2*v1 drawn out (= +gm2*v1 injected) on n2:
            net.b[n1] = -a.gm1                # stage 1 inverting: v1 = -(gm1/g1)*Vin
            net.vccs(n2, n1, a.gm2)           # stage 2 inverting: gm2*v1 drawn out -> v2 = -(gm2/g2)*v1 = +A0*Vin
            net.cond(n2, None, g2)
            net.cap(n2, None, a.c2)
            out = n2
            if a.gm_buf:
                out = net.node()
                net.cond(out, None, a.gm_buf + a.g_buf)
                net.vccs(out, n2, -a.gm_buf)
                net.cap(n2, out, a.cgs_buf)
            net.cap(out, None, a.cl)
            net.rc_branch(n1, out, a.cc, a.rz)
            print("Nodal AC open-loop solver (G + s*C)*v = b: Two-Stage Miller OTA")
            f_est = a.gm1 / (2 * math.pi * a.cc)
        elif a.mode == "nmc":
            g3 = max(a.g3, gfloor)
            net.b[n1] = -a.gm1                # stage 1 inverting (-)
            n2 = net.node()
            net.vccs(n2, n1, -a.gm2)          # stage 2 non-inverting (+)
            net.cond(n2, None, g2)
            net.cap(n2, None, a.c2)
            n3 = net.node()
            net.vccs(n3, n2, a.gm3)           # stage 3 inverting (-): overall (-)*(+)*(-) = +A0
            net.cond(n3, None, g3)
            net.cap(n3, None, a.c3)
            out = n3
            if a.gm_buf:
                out = net.node()
                net.cond(out, None, a.gm_buf + a.g_buf)
                net.vccs(out, n3, -a.gm_buf)
                net.cap(n3, out, a.cgs_buf)
            net.cap(out, None, a.cl)
            net.rc_branch(n1, out, a.cc, a.rz)
            net.rc_branch(n2, out, a.cc2, a.rz2)
            print("Nodal AC open-loop solver (G + s*C)*v = b: 3-Stage Nested Miller (NMC)")
            f_est = a.gm1 / (2 * math.pi * a.cc)
        else:  # rnmc
            g3 = max(a.g3, gfloor)
            net.b[n1] = -a.gm1                # stage 1 inverting (-)
            n2 = net.node()
            net.vccs(n2, n1, a.gm2)           # stage 2 inverting (-): v2 positive
            net.cond(n2, None, g2)
            net.cap(n2, None, a.c2)
            n3 = net.node()
            net.vccs(n3, n2, -a.gm3)          # stage 3 non-inverting (+): overall +A0
            net.cond(n3, None, g3)
            net.cap(n3, None, a.c3)
            out = n3
            if a.gm_buf:
                out = net.node()
                net.cond(out, None, a.gm_buf + a.g_buf)
                net.vccs(out, n3, -a.gm_buf)
                net.cap(n3, out, a.cgs_buf)
            net.cap(out, None, a.cl)
            net.rc_branch(n1, out, a.cc, a.rz)
            net.rc_branch(n1, n2, a.cc2, a.rz2)
            print("Nodal AC open-loop solver (G + s*C)*v = b: 3-Stage Reversed Nested Miller (RNMC)")
            f_est = a.gm1 / (2 * math.pi * a.cc)
            lim = a.gm2 * (1.0 + a.cl / a.cc)
            line("RNMC LHP pole-pair limit", f"gm3 < gm2*(1+CL/Cc1) = {eng(lim, 'S')}  (given gm3={eng(a.gm3, 'S')}: "
                 + ("OK" if a.gm3 < lim else "RHP RISK -> raise gm2 or Cc1, or cap gm3") + ")")

        fmin, fmax, npts = 1.0, max(f_est * 1e4, 1e12), 600
        freqs = [fmin * (fmax / fmin) ** (k / (npts - 1)) for k in range(npts)]
        resp = [net.eval_at(2 * math.pi * f, out) for f in freqs]
        mags_db = [20 * math.log10(max(abs(h), 1e-30)) for h in resp]
        ph_deg = _unwrap_deg([cmath.phase(h) for h in resp])
        a0_db = mags_db[0]
        # Find ALL 0-dB crossings (catches resonant re-crossings above UGF!)
        ugfs, pms = [], []
        for i in range(npts - 1):
            m0, m1 = mags_db[i], mags_db[i + 1]
            if (m0 >= 0 > m1) or (m0 <= 0 < m1):
                frac = -m0 / (m1 - m0) if m1 != m0 else 0.0
                fc = freqs[i] * (freqs[i + 1] / freqs[i]) ** frac
                pc = ph_deg[i] + frac * (ph_deg[i + 1] - ph_deg[i])
                ugfs.append(fc)
                pms.append(180.0 + pc)
        # Gain margin at -180 deg crossing
        gm_db, f_180 = None, None
        for i in range(npts - 1):
            p0, p1 = ph_deg[i], ph_deg[i + 1]
            if p0 > -180.0 >= p1:
                frac = (-180.0 - p0) / (p1 - p0)
                f_180 = freqs[i] * (freqs[i + 1] / freqs[i]) ** frac
                gm_db = -(mags_db[i] + frac * (mags_db[i + 1] - mags_db[i]))
                break
        # Closed-loop unity-feedback peaking |T/(1+T)| normalized to low-freq T0/(1+T0)
        cl0 = abs(resp[0] / (1.0 + resp[0]))
        cl_peak_db = max(20 * math.log10(max(abs(h / (1.0 + h)), 1e-30) / max(cl0, 1e-30)) for h in resp)
        zeta_eff = _peak_to_zeta(cl_peak_db)
        line("DC gain A0", f"{a0_db:.2f} dB")
        line("hand-calc gm1/(2*pi*Cc)", eng(f_est, "Hz"))
        if ugfs:
            ugf0, pm_worst = ugfs[0], min(pms)
            err_pct = 100.0 * (ugf0 - f_est) / f_est
            line("nodal UGF (first 0-dB)", f"{eng(ugf0, 'Hz')}  ({err_pct:+.1f}% vs hand-calc)"
                 + (f"  [WARNING: {len(ugfs)} 0-dB crossings!]" if len(ugfs) > 1 else ""))
            line("nodal PM (worst crossing)", f"{pm_worst:.1f} deg")
        else:
            line("nodal UGF / PM", "never crosses 0 dB")
        if gm_db is not None:
            line("gain margin (@ -180 deg)", f"{gm_db:.1f} dB at {eng(f_180, 'Hz')}")
        line("closed-loop peaking (beta=1)", f"{cl_peak_db:.2f} dB  (effective pole-pair damping zeta ~ {zeta_eff:.2f}; target >= 0.70)")
        if cl_peak_db > 1.5:
            print("  NOTE: closed-loop peaking > 1.5 dB indicates under-damped non-dominant pole pair -> raise gm2/gm6, add Rz, or raise Cc.")
    else:  # TIA: input node 0 (Iin=1A, Cin), Rf||Cf to output node 1, op-amp A(s)=A0/(1+s/wp) with Rout and CL
        if not (a.cin and a.rf and a.gbw):
            sys.exit("nodal tia needs --cin, --rf and --gbw (op-amp GBW in Hz)")
        a0 = 10 ** (a.a0_db / 20.0)
        wp = 2 * math.pi * a.gbw / a0
        rout = max(a.rout, 1.0)
        cf_opt = math.sqrt(a.cin / (math.pi * a.rf * a.gbw))
        cf = a.cf if a.cf is not None else cf_opt
        # Nodes: 0 = summing input Vin-, 1 = internal op-amp speed state vx = A(s)*(-Vin-), 2 = Vout
        n_in, n_x, n_out = net.node(), net.node(), net.node()
        net.b[n_in] = 1.0                     # 1 A test photocurrent into input node
        net.cap(n_in, None, a.cin)
        net.cond(n_in, n_out, 1.0 / a.rf)
        net.cap(n_in, n_out, cf)
        # Op-amp state: (1 + s/wp)*vx + a0*v_in = 0 -> g_x*vx + c_x*s*vx + a0*v_in = 0
        net.cond(n_x, None, 1.0)
        net.cap(n_x, None, 1.0 / wp)
        net.vccs(n_x, n_in, a0)
        # Output stage: (v_out - vx)/rout + ... = 0 -> g_out*(v_out) - g_out*vx
        net.cond(n_out, None, 1.0 / rout)
        net.vccs(n_out, n_x, -1.0 / rout)
        if a.cl:
            net.cap(n_out, None, a.cl)
        f_3db_est = math.sqrt(a.gbw / (2 * math.pi * a.rf * a.cin))
        fmin, fmax, npts = 10.0, max(a.gbw * 20, f_3db_est * 50), 500
        freqs = [fmin * (fmax / fmin) ** (k / (npts - 1)) for k in range(npts)]
        zt = [abs(net.eval_at(2 * math.pi * f, n_out)) for f in freqs]
        zt0 = zt[0]
        peak_db = 20 * math.log10(max(zt) / zt0)
        f3db = None
        target = zt0 / math.sqrt(2)
        for i in range(npts - 1):
            if zt[i] >= target > zt[i + 1]:
                frac = (zt[i] - target) / (zt[i] - zt[i + 1])
                f3db = freqs[i] * (freqs[i + 1] / freqs[i]) ** frac
                break
        print("Nodal AC solver: Transimpedance Amplifier (TIA) with input capacitance Cin and feedback Rf || Cf")
        line("Cin, Rf, op-amp GBW", f"{eng(a.cin, 'F')}, {eng(a.rf, 'Ohm')}, {eng(a.gbw, 'Hz')} (A0={a.a0_db:g} dB)")
        line("Butterworth Cf (zeta=0.707)", eng(cf_opt, "F"))
        line("Cf used", eng(cf, "F"))
        line("DC transimpedance ZT(0)", f"{eng(zt0, 'Ohm')} ({20 * math.log10(zt0):.1f} dBOhm)")
        if f3db:
            line("-3 dB bandwidth", eng(f3db, "Hz"))
        line("frequency-response peaking", f"{peak_db:.2f} dB  (effective zeta ~ {_peak_to_zeta(peak_db):.2f})")
        if a.vn_oa:
            # 4kT/Rf = (vn_oa * 2*pi*fn * (Cin + Cf))^2 -> fn where op-amp voltage noise * w*C overtakes Rf thermal noise
            ir_th = math.sqrt(4 * K_B * 300.15 / a.rf)
            fn_c = ir_th / (2 * math.pi * a.vn_oa * (a.cin + cf))
            line("Rf thermal noise density", f"{eng(ir_th, 'A')}/sqrt(Hz)")
            line("vn*w*(Cin+Cf) takeover freq", eng(fn_c, "Hz") + "  (above this, lower Cin or raise input gm)")


# ---------------------------------------------------------------- DC path / stage-interface window

def cmd_dcpath(a):
    print("Quiescent DC stack headroom & inter-stage interface audit")
    supplies = [("nominal", a.vdd)] + ([("vdd_min", a.vdd_min)] if a.vdd_min is not None else [])
    if a.stack:
        items = []
        for part in a.stack.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                nm, val = part.split(":", 1)
                items.append((nm.strip(), num(val)))
            else:
                items.append((f"dev{len(items)+1}", num(part)))
        min_each = [v + a.margin for _, v in items]
        need = sum(min_each) + a.swing
        line("stack devices (Vdsat+margin)", ", ".join(f"{nm}:{eng(v, 'V')}+{eng(a.margin, 'V')}" for nm, v in items))
        line("required swing", eng(a.swing, "V"))
        for tag, vdd in supplies:
            avail = vdd - a.vss
            slack = avail - need
            status = "OK" if slack >= 0 else "SHORT (CRUSHED STACK -> raise gm/ID or change topology)"
            line(f"headroom slack [{tag} {vdd:g}V]", f"{eng(slack, 'V')}  -> {status}")
    if a.n_floor is not None and a.p_ceil is not None and a.v_pin is not None:
        # Inter-stage DC feasibility (inter-stage DC feasibility rule)
        for tag, vdd in supplies:
            lo = a.vss + a.n_floor + a.margin
            hi = vdd - a.p_ceil - a.margin
            ok = lo <= a.v_pin <= hi
            line(f"stage-1 cascode window [{tag}]", f"[{lo:.3f}, {hi:.3f}] V  vs stage-2 pin {a.v_pin:.3f} V -> "
                 + ("OK" if ok else "OUTSIDE WINDOW (cascode enters triode!)" if hi >= lo else "EMPTY WINDOW"))
    if a.vgs_mirror is not None and a.vgs_stage2 is not None:
        dv = a.vgs_stage2 - a.vgs_mirror
        line("mirror vs stage-2 VGS mismatch", f"{eng(dv, 'V')}  -> "
             + ("balanced (<15 mV)" if abs(dv) <= 0.015 else "SYSTEMATIC OFFSET RISK: match J_D (gm/ID and L) of stage-2 input to mirror load"))


# ---------------------------------------------------------------- VCO (LC & Ring)

def cmd_vco(a):
    kt = K_B * (a.temp + 273.15)
    if a.mode == "lc":
        if not (a.l and (a.f0 or a.c)):
            sys.exit("vco lc needs --l and either --f0 or --c")
        if a.f0 and not a.c:
            c_tot = 1.0 / ((2 * math.pi * a.f0) ** 2 * a.l)
            f0 = a.f0
        else:
            c_tot = a.c
            f0 = 1.0 / (2 * math.pi * math.sqrt(a.l * c_tot))
        w0 = 2 * math.pi * f0
        qt = 1.0 / (1.0 / a.ql + (1.0 / a.qc if a.qc else 0.0))
        rp = w0 * a.l * qt                                   # differential parallel tank resistance
        # Differential cross-coupled pair: one pair of device gm gives -gm/2 across tank; CMOS complementary gives -(gm_n+gm_p)/2
        pair_factor = 1.0 if a.topology == "cmos" else 0.5   # g_neg / gm_single_device (assuming gm_n ~= gm_p in CMOS)
        gm_min = a.startup / (pair_factor * rp)
        ncores = max(1, int(a.cores))
        cmode = getattr(a, "class_mode", "b")
        mode_tag = {"b": "", "c": ", class-C", "f3": ", class-F (3*f0 DM peak)",
                    "f23": ", class-F (3*f0 DM peak + 2*f0 CM resonance)", "series": ", series-resonant tank"}[cmode]
        core_tag = f", {ncores}-core coupled" if ncores > 1 else ""
        print(f"LC VCO calculator ({a.topology.upper()} cross-coupled, differential tank{mode_tag}{core_tag})")
        line("f0, L, C_total (per core)", f"{eng(f0, 'Hz')}, {eng(a.l, 'H')}, {eng(c_tot, 'F')}")
        line("Q_L, Q_C -> Q_tank", f"{a.ql:g}, {a.qc if a.qc else 'inf'} -> {qt:.2f}")
        line("tank Rp,diff = w0*L*Q_tank", eng(rp, "Ohm"))
        line(f"min per-device gm (startup {a.startup:g}x)", eng(gm_min, "S"))
        if cmode == "c":
            vgb = 0.58 * (a.vdd or 1.0)
            line("Class-C gate bias & guard", f"V_gate,dc ~ {vgb:.2f} V (keep FETs out of triode!) + MANDATORY startup Class-B->C bias loop!")
        elif cmode in ("f3", "f23"):
            harm = "Z_DM(3*f0) pseudo-square + Z_CM(2*f0) flicker null" if cmode == "f23" else "Z_DM(3*f0) pseudo-square (zeta3~0.18)"
            line("harmonic tank shaping", f"{harm}  (flattens ISF & prevents triode Q loading)")
        elif cmode == "series":
            rs = w0 * a.l / max(qt, 1e-6)
            v_int = qt * (2.0 / math.pi) * (a.vdd or 1.0)
            line("series-resonance rs, V_int", f"r_s = {eng(rs, 'Ohm')} (need switch R_on << r_s!), internal LC swing ~ {v_int:.2f} Vpk (watch oxide!)")
        if ncores > 1:
            line(f"multi-core ({ncores}x coupled)", f"{-10 * math.log10(ncores):.1f} dB PN improvement at {ncores}x power (add mode-rejection R between undesired modes!)")
        if a.ibias:
            # In CMOS reuse, full I_tail flows through both NMOS and PMOS; in NMOS-only, each side gets I_tail/2 at balance
            id_dev = a.ibias / 2.0
            gm_est = id_dev * a.gmid
            g_neg = pair_factor * gm_est
            loop_gain = g_neg * rp
            alpha_i = {"b": 1.0, "c": 1.41, "f3": 1.08, "f23": 1.12, "series": 1.0}[cmode]
            cur_mult = (4.0 / math.pi if a.topology == "cmos" else 2.0 / math.pi) * alpha_i
            v_id = cur_mult * a.ibias * rp
            if cmode == "c" and a.vdd:
                v_lim = 0.72 * a.vdd if a.topology == "cmos" else 1.1 * a.vdd
            elif cmode == "series" and a.vdd:
                v_lim = qt * (2.0 / math.pi) * a.vdd
            else:
                v_lim = (a.vdd if a.topology == "cmos" else 1.6 * a.vdd) if a.vdd else v_id
            v_diff_pk = min(v_id, v_lim)
            regime = "current-limited" if v_id <= v_lim else "VOLTAGE-LIMITED (excess I_bias wastes power & compresses Q)"
            line("I_bias (per core), gm", f"{eng(a.ibias, 'A')}, {eng(gm_est, 'S')} (at gm/ID={a.gmid:g})")
            line("small-signal startup gain", f"{loop_gain:.2f}x  ({'OK' if loop_gain >= a.startup else 'FAILS STARTUP'})")
            line("peak diff swing V_tank,pk", f"{eng(v_diff_pk, 'V')}  [{regime}]")
            if a.offset:
                isf_scale = {"b": 1.0, "c": 0.44, "f3": 0.48, "f23": 0.42, "series": 0.35}[cmode]
                # f23: the 2*f0 CM resonance lowers the 1/f^3 corner; the divider is a model assumption (--cm-corner-div)
                cm_div = max(a.cm_corner_div, 1.0)
                fc_eff = (a.f_corner / cm_div) if (cmode == "f23" and a.f_corner) else a.f_corner
                f_factor = 1.0 + isf_scale * a.gamma * (1.0 if a.topology == "nmos" else 1.5)
                flick = (1.0 + fc_eff / a.offset) if fc_eff else 1.0
                # Leeson SSB L(df) = 10*log10( (2*kT*F / (N_cores * P_sig)) * (f0/(2*Q*df))^2 * (1 + fc_eff/df) )
                psig = max(v_diff_pk ** 2 / (2.0 * rp), 1e-18) * ncores
                l_lin = (2.0 * kt * f_factor / psig) * (f0 / (2.0 * qt * a.offset)) ** 2 * flick
                l_dbc = 10 * math.log10(l_lin)
                fc_note = f", eff 1/f^3={eng(fc_eff, 'Hz')}" if fc_eff else ""
                if fc_eff and cmode == "f23":
                    fc_note += f" = --f-corner / {cm_div:g}, assumed for the 2*f0 CM resonance"
                line(f"Leeson L({eng(a.offset, 'Hz')})", f"{l_dbc:.1f} dBc/Hz  (F={f_factor:.2f}{fc_note})")
                if a.vdd:
                    p_mw = a.ibias * ncores * a.vdd * 1e3
                    fom = l_dbc - 20 * math.log10(f0 / a.offset) + 10 * math.log10(p_mw)
                    line("predicted VCO FoM", f"{fom:.1f} dBc/Hz at P_tot={p_mw:.3g} mW")
                    if a.f_range and a.f_range > 0:
                        fomt = fom - 20 * math.log10(a.f_range / 0.10)
                        line("tuning FoM_T (FTR-norm)", f"{fomt:.1f} dBc/Hz  (FTR={100*a.f_range:.1f}%, normalised to a 10% tuning range; confirm the PN with pss/pnoise)")
                    if getattr(a, "area_mm2", None):
                        foma = fom + 10 * math.log10(a.area_mm2)
                        line("area FoM_A (1-mm2-norm)", f"{foma:.1f} dBc/Hz  (area={a.area_mm2:g} mm^2)")
        if a.bank_bits and a.f_range:
            # Total freq ratio r = fmax/fmin -> Cmax/Cmin = r^2; 2^B bands need continuous varactor span >= step * overlap
            nb = 2 ** int(a.bank_bits)
            df_tot = f0 * a.f_range
            f_step = df_tot / max(nb - 1, 1)
            vspan = a.vdd * 0.6 if a.vdd else 0.6
            kvco_min = (f_step * a.overlap) / vspan
            line(f"{int(a.bank_bits)}-bit bank ({nb} bands)", f"band step ~{eng(f_step, 'Hz')} -> need |Kvco|*V_ctrl_usable >= {eng(f_step * a.overlap, 'Hz')} "
                 f"(|Kvco| >= {eng(kvco_min, 'Hz/V')} for {a.overlap:g}x overlap)")
    else:  # ring VCO
        if not (a.stages and a.ibias and a.cl and a.vswing):
            sys.exit("vco ring needs --stages, --ibias, --cl and --vswing")
        td = a.cl * a.vswing / a.ibias
        f0 = 1.0 / (2.0 * a.stages * td)
        print(f"Ring VCO calculator ({int(a.stages)} stages)")
        line("per-stage delay td = CL*Vsw/I", eng(td, "s"))
        line("oscillation frequency f0", eng(f0, "Hz"))
        if a.offset:
            # Hajimiri-Abidi minimum ring-oscillator thermal phase noise bound (differential/CMOS approx)
            p_dc = a.stages * a.ibias * (a.vdd if a.vdd else a.vswing)
            l_lin = (8.0 / (3.0 * 0.9)) * (kt / max(p_dc, 1e-18)) * ((a.vdd or a.vswing) / a.vswing) * (f0 / a.offset) ** 2
            l_dbc = 10 * math.log10(l_lin)
            line(f"thermal phase-noise floor L({eng(a.offset, 'Hz')})", f"{l_dbc:.1f} dBc/Hz  (power {eng(p_dc, 'W')})")
            fom = l_dbc - 20 * math.log10(f0 / a.offset) + 10 * math.log10(p_dc * 1e3)
            line("ring thermal FoM limit", f"{fom:.1f} dBc/Hz  (practical ring with 1/f + bias noise is 5-12 dB higher)")


# ---------------------------------------------------------------- SAR / Nyquist ADC budget

def cmd_sar(a):
    kt = K_B * (a.temp + 273.15)
    b = a.bits
    lsb = a.vfs / (2 ** b)
    vq2 = (lsb ** 2) / 12.0
    # Target SNR loss from thermal+comp noise: allow (10^(loss_db/10) - 1) * vq2 total extra noise power
    extra_v2 = vq2 * (10 ** (a.snr_loss_db / 10.0) - 1.0)
    v_ktc2 = 0.5 * extra_v2                    # split non-quantization noise 50% kT/C, 50% comparator+ref
    v_cmp_rms = math.sqrt(0.5 * extra_v2)
    diff_mult = 2.0 if a.differential else 1.0
    c_side_min = diff_mult * kt / max(v_ktc2, 1e-30)
    cu_ktc = c_side_min / (2 ** b)
    # Binary CDAC matching: worst-case major-carry sigma(DNL) = sqrt(2^B - 1) * sigma(Cu)/Cu (or sqrt(2^(B-Bt+1)-1) segmented)
    b_bin = max(1, int(round(b)) - int(a.thermo_bits))
    sig_cu_rel = a.dnl_lsb / (a.nsigma * math.sqrt(max(2 ** b_bin - 1, 1)))
    t_conv = (1.0 - a.track_frac) / a.fs
    t_bit = t_conv / (b + a.redundancy_cycles + 1)     # +1 for comparator/logic overhead per cycle
    n_tau = (b + 1) * math.log(2.0)
    tau_ref = 0.5 * t_bit / n_tau                      # half bit cycle for DAC/ref settling, half for comparator+SAR logic
    fin = a.fin if a.fin else 0.5 * a.fs
    tj_max = math.sqrt(0.25 * vq2) / (2 * math.pi * fin * (a.vfs / (2 * math.sqrt(2))))
    print(f"SAR / Nyquist ADC budget ({b:g}-bit, fs={eng(a.fs, 'Hz')}, Vfs={a.vfs:g} V {'diff' if a.differential else 'SE'})")
    line("LSB / quantization rms", f"{eng(lsb, 'V')} / {eng(math.sqrt(vq2), 'V')} rms (ideal SNR {6.02 * b + 1.76:.1f} dB)")
    line(f"allowed noise budget ({a.snr_loss_db:g} dB loss)", f"kT/C <= {eng(math.sqrt(v_ktc2), 'V')} rms, comparator+ref <= {eng(v_cmp_rms, 'V')} rms")
    line("min C_total per side (kT/C)", f"{eng(c_side_min, 'F')}  -> binary C_unit >= {eng(cu_ktc, 'F')}")
    line(f"max unit-cap mismatch ({a.nsigma:g} sigma DNL<{a.dnl_lsb:g})", f"sigma(Cu)/Cu <= {100 * sig_cu_rel:.3f}%  (binary bits={b_bin}, thermo MSBs={int(a.thermo_bits)})")
    if a.kc_mismatch:
        # sigma(dC/C) = kc / sqrt(C_fF) for pair -> single unit sigma = kc / sqrt(2 * Cu_fF)
        cu_match_ff = (a.kc_mismatch / sig_cu_rel) ** 2 / 2.0
        cu_use = max(cu_ktc, cu_match_ff * 1e-15)
        line("min C_unit from matching", f"{cu_match_ff:.3g} fF -> dominant C_unit = {eng(cu_use, 'F')} ({'matching-limited' if cu_match_ff * 1e-15 > cu_ktc else 'kT/C-limited'})")
    line("bit-decision cycle t_bit", f"{eng(t_bit, 's')}  (ref/DAC settling tau <= {eng(tau_ref, 's')})")
    line(f"aperture jitter @ fin={eng(fin, 'Hz')}", f"<= {eng(tj_max, 's')} rms")
    if a.power:
        enob_est = b - a.snr_loss_db / 6.02
        line("estimated Walden / Schreier FoM", f"{eng(a.power / (2 ** enob_est * a.fs), 'J/step')} / "
             f"{(6.02 * enob_est + 1.76) + 10 * math.log10((0.5 * a.fs) / a.power):.1f} dB")


# ---------------------------------------------------------------- Recycling Folded Cascode & Monticelli Class-AB

def cmd_rfc(a):
    kt = K_B * (a.temp + 273.15)
    k = a.k
    # Recycling folded cascode: tail = 2*Ib -> split into 4 input halves M1a,M1b,M2a,M2b carrying Ib/2 each.
    # Recycling mirrors M3b:M3a and M4b:M4a have ratio 1:K; cascode branches carry (K-1)*Ib/2 each so total core Idd = 2*Ib*(1 + (K-1)/2) = Ib*(K+1).
    # Note: at K=3, total core current = 4*Ib (identical to conventional FC with 2*Ib tail + 2*Ib folding branches!).
    gm_eff_need = 2 * math.pi * a.gbw * a.gbw_margin * a.cl
    gm1a = gm_eff_need / (1.0 + k)
    ib_half = gm1a / a.gmid_in                 # current in each of M1a, M1b, M2a, M2b (= Ib/2)
    ib_unit = 2.0 * ib_half                    # Ib; tail M0 carries 2*Ib = 4*ib_half
    i_tail = 4.0 * ib_half
    i_cas_side = (k - 1.0) * ib_half
    i_core_tot = 2.0 * ib_half * (1.0 + k)     # = 4*ib_half*(1+K)/2; at K=3, I_core = 8*ib_half = 4*Ib
    sr_rfc = (2.0 * k * ib_unit) / a.cl        # symmetrical slewing with CMFB: 2*K*Ib / CL, K times a conventional FC (2*Ib/CL)
    sr_fc_same_i = i_core_tot / (2.0 * a.cl)   # conventional FC at equal total current I_core (half in tail, half in cascode)
    gm3b = ib_half * a.gmid_mir
    cgs3b = gm3b / (2 * math.pi * a.ft_mir)
    fp_mir = gm3b / (2 * math.pi * (1.0 + k) * cgs3b)  # = ft_mir / (1 + K)
    fz_mir = (1.0 + k) * fp_mir
    k_max_pm = math.sqrt(max(1.0, a.ft_mir / (3.0 * a.gbw * a.gbw_margin))) - 1.0
    # Input-referred thermal noise PSD factor: (gm1a + gm2b*K^2 + gm3b*K^2 + gm3a + gm9) / (gm1a*(1+K)^2) * 2
    gm3a = k * gm3b
    gm9 = i_cas_side * a.gmid_load
    nf_rfc = 2.0 * (gm1a * (1.0 + k * k) + gm3a * (1.0 + k) + gm9) / ((1.0 + k) ** 2 * gm1a)
    vn_psd = math.sqrt(4.0 * kt * a.gamma * nf_rfc / gm1a)
    print(f"Recycling Folded Cascode calculator  (recycling ratio K={k:g})")
    line("design GBW (with margin)", f"{eng(a.gbw * a.gbw_margin, 'Hz')} on CL={eng(a.cl, 'F')}")
    line("effective Gm = (1+K)*gm1a", f"{eng(gm_eff_need, 'S')}  (per split-input quarter gm1a = {eng(gm1a, 'S')})")
    line("branch currents", f"M1a/b,M2a/b={eng(ib_half, 'A')} each; tail M0={eng(i_tail, 'A')}; cascode branch={eng(i_cas_side, 'A')}/side")
    line("total RFC core current", f"{eng(i_core_tot, 'A')}  (2x Gm boost at equal power vs conventional FC for K=3!)")
    line("slew rate SR_RFC", f"{sr_rfc / 1e6:.4g} V/us  ({sr_rfc / max(sr_fc_same_i, 1e-30):.2f}x vs equal-power FC {sr_fc_same_i / 1e6:.4g} V/us)")
    line("recycling mirror pole / zero", f"fp_mir = {eng(fp_mir, 'Hz')}, fz_mir = {eng(fz_mir, 'Hz')}  (at mirror fT={eng(a.ft_mir, 'Hz')})")
    line("stability check (fp_mir >= 3*UGF)", ("OK" if fp_mir >= 3.0 * a.gbw * a.gbw_margin else f"PHASE MARGIN RISK -> lower K <= {k_max_pm:.2f} or raise mirror fT (shorter L_mir / lower gm/ID_mir)"))
    line("input thermal noise density", f"{eng(vn_psd, 'V')}/sqrt(Hz)  (excess factor {nf_rfc:.2f})")
    print("  CRITICAL LAYOUT/SCHEMATIC RULE: add cascode matching devices M11/M12 over diode refs M3b/M4b so VDS(M3b)==VDS(M3a), eliminating systematic offset; input split pair M1a/b,M2a/b MUST match tail polarity!")
    if a.iq_ab:
        print(f"  Monticelli Class-AB output stage: quiescent I_Q={eng(a.iq_ab, 'A')} set by translinear loop VGS_P + VGS_N = VGS_meshP + VGS_meshN; size floating mesh gm_mesh >= gm_load_cascode and verify I_min >= 0.15*I_Q at peak swing.")


# ---------------------------------------------------------------- Floating Inverter Amplifier (FIA) & Ringamp

def cmd_fia(a):
    kt = K_B * (a.temp + 273.15)
    if a.mode == "fia":
        if not (a.cres and a.cx):
            sys.exit("fia --mode fia needs --cres and --cx")
        av = (a.cres / a.cx) * a.dvs * a.gmid_eff
        vn_rms = math.sqrt(2.0 * a.n_sub * kt / (a.cres * a.dvs * a.gmid_eff))
        e_comp = 2.0 * a.cres * a.dvs * a.vdd
        fom_fia = e_comp * (vn_rms ** 2)               # J * V^2 -> convert to pJ * uV^2 (= 1e24 * J * V^2) or nJ * uV^2
        fom_sa = 4.0 * a.n_sub * kt * (a.vdd ** 2 / max(a.vth, 0.2)) * (1.0 / 15.0)
        boost = fom_sa / max(fom_fia, 1e-36)
        print("Floating Inverter Amplifier (FIA) dynamic pre-amp / integrator")
        line("C_res, C_x, delta_Vs", f"{eng(a.cres, 'F')}, {eng(a.cx, 'F')}, {eng(a.dvs, 'V')}")
        line("effective CMOS Gm/ID", f"{a.gmid_eff:g} 1/V  (2x current reuse + dynamic source degeneration -> ~35..50 1/V)")
        line("integration voltage gain Av", f"{av:.2f} V/V ({20 * math.log10(max(av, 1e-12)):.1f} dB)  [constant V_ocm without CMFB!]")
        line("input-referred rms noise", eng(vn_rms, "V"))
        line("energy per comparison", f"{eng(e_comp, 'J')}  (power @ fs={eng(a.fs, 'Hz')}: {eng(e_comp * a.fs, 'W')})")
        line("comparator FoM = E * sigma_n^2", f"{fom_fia * 1e21:.3g} nJ*uV^2  (~{boost:.1f}x better energy-noise efficiency than classic StrongARM)")
    else:  # ringamp
        if not (a.cl and a.iramp and a.td and a.a1 and a.a2):
            sys.exit("fia --mode ringamp needs --cl, --iramp, --td, --a1, --a2")
        v_err_max = a.vdz / (2.0 * a.a1)
        dv_ov = a.td * a.iramp / a.cl
        lhs = a.beta * dv_ov
        rhs = (1.0 / (2.0 * a.a1)) * ((a.vdd / a.a2) + 2.0 * a.vdz)   # progressive overdrive decay bound: V_in_pp <= ((VDD/A2) - VDZ)/A1, with overshoot
        # td * Iramp * beta / Cout <= (1 / (2*|A1|)) * ((VDD/|A2|) + VDZ_window); progressive reduction needs
        # |A2|*(|A1|*dVin - VDZ/2) < VDD/2, so VDZ must be large enough for both MCN and MCP to de-saturate
        vdz_min = max(0.02, 2.0 * a.a1 * lhs - a.vdd / a.a2)
        print("Ring Amplifier dead-zone stabilization & accuracy budget")
        line("stage gains |A1|, |A2|, beta", f"{a.a1:g} V/V, {a.a2:g} V/V, beta={a.beta:g}")
        line("embedded dead-zone V_DZ", f"{eng(a.vdz, 'V')} -> max static input error +-V_DZ/(2*|A1|) = +-{eng(v_err_max, 'V')}")
        line("initial ramp slew rate", f"{(a.iramp / a.cl) / 1e6:.4g} V/us  (overshoot td*Iramp/CL = {eng(dv_ov, 'V')})")
        line("min V_DZ for dead-zone lock", f"{eng(vdz_min, 'V')}  (given V_DZ={eng(a.vdz, 'V')}: "
             + ("STABLE LOCK" if a.vdz >= vdz_min else "OSCILLATION RISK -> widen V_DZ, reduce Iramp, or shorten comparator delay td!") + ")")


# ---------------------------------------------------------------- Chopper / Capacitive IA (CCIA & Neural AFE)

def cmd_ccia(a):
    kt = K_B * (a.temp + 273.15)
    ut_v = kt / Q_E
    gain = a.cin / a.cfb
    gain_db = 20 * math.log10(gain)
    cap_factor = (a.cin + a.cfb + a.cp) / a.cin
    vni_density = cap_factor * a.vn_gm1
    vni_rms = vni_density * math.sqrt((math.pi / 2.0) * a.bw)
    zin_chop = (1.0 / (2.0 * a.fchop * a.cin)) if a.fchop > 0 else math.inf
    v_rip_open = (a.vos * a.gm1 / (2.0 * a.fchop * a.cm)) if (a.fchop > 0 and a.cm > 0) else 0.0
    lg_rrl_need = (v_rip_open / a.ripple_max) if (a.ripple_max and v_rip_open > a.ripple_max) else 1.0
    f_hp = 1.0 / (2 * math.pi * a.rpseudo * a.cfb) if a.rpseudo else 0.0
    nef = vni_rms * math.sqrt(2.0 * a.itot / (math.pi * ut_v * 4.0 * kt * a.bw)) if (a.itot and a.bw) else None
    print("Capacitively-Coupled / Chopper Instrumentation Amplifier (CCIA / Neural AFE) calculator")
    line("midband gain Cin / Cfb", f"{gain:.2f} V/V ({gain_db:.1f} dB)  [Cin={eng(a.cin, 'F')}, Cfb={eng(a.cfb, 'F')}, Cp={eng(a.cp, 'F')}]")
    line("parasitic noise multiplier", f"{cap_factor:.3f}x  -> input noise {eng(vni_density, 'V')}/sqrt(Hz), integrated ({eng(a.bw, 'Hz')}): {eng(vni_rms, 'V')} rms")
    if a.fchop > 0:
        line("switched-cap Zin = 1/(2*fch*Cin)", f"{eng(zin_chop, 'Ohm')} at f_chop={eng(a.fchop, 'Hz')}")
        line("positive-FB CIBL cap C_boost", f"ideal {eng(a.cin / (gain - 1.0), 'F')}; safe <= 0.90x = {eng(0.90 * a.cin / max(gain - 1.0, 1.0), 'F')} (~10x Zin boost without oscillation)")
        if v_rip_open > 0:
            line("unattenuated chopper ripple", f"{eng(v_rip_open, 'V')} pk  (for Vos1={eng(a.vos, 'V')}, Gm1={eng(a.gm1, 'S')}, Cm={eng(a.cm, 'F')})")
            if a.ripple_max:
                line(f"RRL DC loop gain for <={eng(a.ripple_max, 'V')}", f">= {lg_rrl_need:.1f}x ({20*math.log10(max(lg_rrl_need,1.0)):.1f} dB); keep f_UGF,RRL <= f_chop/4")
    if f_hp > 0:
        line("high-pass corner 1/(2*pi*Rp*Cfb)", eng(f_hp, "Hz"))
    if nef is not None:
        pef = (nef ** 2) * a.vdd
        line("Noise / Power Efficiency Factor", f"NEF = {nef:.2f} (ideal diff pair ~2.0..2.9; good CCIA < 4.0), PEF = {pef:.2f} at VDD={a.vdd:g}V")


# ---------------------------------------------------------------- RF LNA (Inductive Degeneration & Noise-Canceling CG-CS)

def cmd_lna(a):
    w0 = 2 * math.pi * a.f0
    if a.mode == "ind-cs":
        if not (a.gm and a.cgs):
            sys.exit("lna --mode ind-cs needs --gm and --cgs")
        wt = a.gm / a.cgs
        ft = wt / (2 * math.pi)
        # Real(Zin) = Rg + (gm/Cgs)*Ls = Z0 -> Ls = (Z0 - Rg)*Cgs / gm
        ls = max(0.0, (a.z0 - a.rg) * a.cgs / a.gm)
        lg_plus_ls = 1.0 / ((w0 ** 2) * a.cgs)
        lg = max(0.0, lg_plus_ls - ls)
        qin = 1.0 / (2.0 * w0 * a.cgs * a.z0)
        gm_eff = qin * a.gm
        # Shaeffer-Lee + Rg NF approximation: F ~= 1 + Rg/Z0 + gamma * (w0 / wt) * (2*Qin_factor); near Q_opt ~ 1.5..2.5, F_min_drain ~= 1 + Rg/Z0 + 2.2*gamma*(f0/ft)
        f_lin = 1.0 + (a.rg / a.z0) + a.gamma * (w0 / wt) * (1.0 / max(qin, 0.2) + 2.0 * qin * ((w0 / wt) ** 2 + 0.12))
        # Shaeffer-Lee drain-noise term at resonance (alpha = 0.85, induced gate noise folded into the fit), plus Rg/Z0:
        q_l = 1.0 / (w0 * a.cgs * a.z0)
        f_sl = 1.0 + (a.rg / a.z0) + (a.gamma / 0.85) * (w0 / wt) * (0.55 * q_l + 1.1 / max(q_l, 0.2))
        nf_db = 10 * math.log10(f_sl)
        av_db = 20 * math.log10(gm_eff * a.rl) if a.rl else None
        print(f"Inductively-Degenerated Cascode CS LNA calculator (f0={eng(a.f0, 'Hz')}, Z0={a.z0:g} Ohm)")
        line("device gm, Cgs -> fT", f"{eng(a.gm, 'S')}, {eng(a.cgs, 'F')} -> fT = {eng(ft, 'Hz')}")
        line("source inductor Ls (50-Ohm Re)", f"{eng(ls, 'H')}  [Re(Zin) = Rg + (gm/Cgs)*Ls = {a.z0:g} Ohm]")
        line("series gate inductor Lg", f"{eng(lg, 'H')}  [resonates Cgs with Lg + Ls at f0]")
        line("input network Q_L / Gm,eff", f"Q_L = {q_l:.2f} (optimal NF near Q_L ~ 1.5..2.5), Gm,eff = {eng(gm_eff, 'S')}")
        line("predicted Noise Figure NF", f"{nf_db:.2f} dB  (gate Rg={a.rg:g} Ohm alone adds {10*math.log10(1 + a.rg/a.z0):.2f} dB -> use multi-finger narrow gates!)")
        if av_db is not None:
            line(f"voltage gain (RL={eng(a.rl, 'Ohm')})", f"{av_db:.1f} dB")
    else:  # wideband noise-canceling CG-CS / current-reuse inverter LNA
        gm_cg = 1.0 / a.z0
        rl_cg = a.rl if a.rl else 4.0 * a.z0
        # Exact noise-cancellation condition: CG drain noise creates V_x = -i_n * R_L,CG and V_in = +i_n * Z_0;
        # auxiliary inverting CS stage (-gm_CS * R_out) summed with follower/CG output cancels CG channel noise when gm_CS / (1/R_out...) -> exact voltage-summing ratio A_CS = 1 + R_L,CG / Z0!
        a_cs_cancel = 1.0 + rl_cg / a.z0
        nf_plain_cg = 10 * math.log10(1.0 + a.gamma)
        nf_nc_est = 10 * math.log10(1.0 + a.gamma * (a.z0 / rl_cg) + 0.35 * a.gamma / a_cs_cancel)
        print(f"Wideband Common-Gate / Noise-Canceling CG-CS LNA calculator (Z0={a.z0:g} Ohm)")
        line("input match gm_CG = 1/Z0", f"{eng(gm_cg, 'S')}  (CMOS current-reuse inverter: gm_N + gm_P = {eng(gm_cg, 'S')}, halves Idd!)")
        line("plain CG NF floor (no cancel)", f"{nf_plain_cg:.2f} dB  [F >= 1 + gamma]")
        line(f"noise-canceling CS gain (RL_CG={eng(rl_cg, 'Ohm')})", f"A_CS = 1 + RL_CG/Z0 = {a_cs_cancel:.2f} V/V -> cancels CG channel thermal & 1/f noise!")
        line("estimated noise-canceled NF", f"{nf_nc_est:.2f} dB  (simultaneous wideband S11<-15 dB + sub-2 dB NF + distortion cancellation!)")


# ---------------------------------------------------------------- Speed-Power Frontier, Feedback, ADC diagnostics, DSM, RF & BuckComp

def _solve_linear(mat: list[list[float]], rhs: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (pure stdlib)."""
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-30:
            a[piv][col] = 1e-30
        a[col], a[piv] = a[piv], a[col]
        div = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= div
        for r in range(n):
            if r != col and a[r][col] != 0.0:
                fac = a[r][col]
                for j in range(col, n + 1):
                    a[r][j] -= fac * a[col][j]
    return [a[i][n] for i in range(n)]


def cmd_ftlimit(a):
    """Push any PDK node to its physical fT/fmax clock & data-rate limit at optimal power."""
    ft_use = a.ft
    gmid_use = a.gmid
    print("Process Speed-Power Frontier & Self-Loading Limit Engine")
    if a.table and a.l is not None:
        data = load_lut(a.table)
        l_key = _resolve_lut_l(data, a.l)
        pts = [p for p in data[l_key] if "ft" in p]
        if not pts:
            sys.exit("ERROR: LUT has no 'ft' column")
        best_fom = max(pts, key=lambda p: p["ft"] * p["gm_id"])
        ft_max = max(p["ft"] for p in pts)
        knee_candidates = [p for p in pts if p["ft"] >= 0.85 * ft_max]
        knee_pt = max(knee_candidates, key=lambda p: p["gm_id"]) if knee_candidates else best_fom
        line("PDK LUT & channel length L", f"{a.table} @ L = {a.l:g} (peak fT = {eng(ft_max, 'Hz')})")
        line("max speed-efficiency fT*(gm/ID)", f"gm/ID = {best_fom['gm_id']:.2f} V^-1 -> fT = {eng(best_fom['ft'], 'Hz')}, "
             f"fT*gm/ID = {eng(best_fom['ft']*best_fom['gm_id'], 'Hz/V')}")
        line("85%-peak-fT speed knee", f"gm/ID = {knee_pt['gm_id']:.2f} V^-1 -> fT = {eng(knee_pt['ft'], 'Hz')} (going lower wastes 2-4x power!)")
        # Find g3 = d^2(gm)/dVgs^2 = 0 (maximum g2 = d(gm)/dVgs) inflection for minimum HD3 / peak IIP3!
        vpts = sorted([p for p in pts if "vgs" in p], key=lambda p: p["vgs"])
        if len(vpts) >= 5:
            best_g2, sweet = -1.0, None
            for i in range(1, len(vpts) - 1):
                dv = vpts[i + 1]["vgs"] - vpts[i - 1]["vgs"]
                if dv > 1e-6:
                    gm_hi = vpts[i + 1]["gm_id"] * vpts[i + 1]["id_w"]
                    gm_lo = vpts[i - 1]["gm_id"] * vpts[i - 1]["id_w"]
                    g2 = (gm_hi - gm_lo) / dv
                    if g2 > best_g2:
                        best_g2, sweet = g2, vpts[i]
            if sweet:
                line("g3=0 HD3-null linearity sweetspot", f"gm/ID = {sweet['gm_id']:.2f} V^-1 (|VGS|={sweet['vgs']:.3f} V, fT={eng(sweet['ft'], 'Hz')}) -> peak IIP3!")
        if not ft_use:
            rec = lut_query(data, a.l, gmid_use) if gmid_use else best_fom
            ft_use = rec["ft"]
            gmid_use = rec["gm_id"]

    if not (ft_use and gmid_use):
        sys.exit("ERROR: provide either (--table <lut.csv> --l <L>) or (--ft <Hz> --gmid <1/V>)")

    f_ceil = ft_use / max(a.cdd_ratio, 0.05)
    f_ring4_max = ft_use / (2.0 * 4.0 * (1.0 + a.cdd_ratio))
    line("operating gm/ID & fT", f"{gmid_use:.2f} V^-1, fT = {eng(ft_use, 'Hz')}")
    line("1-stage self-loading ceiling", f"f_ceil = fT / (Cdd/Cgg={a.cdd_ratio:g}) = {eng(f_ceil, 'Hz')}  (4-stg CMOS ring limit ~ {eng(f_ring4_max, 'Hz')})")

    if a.f_target and a.cl:
        r = a.f_target / f_ceil
        line("target BW / f_ceil ratio", f"r = {r:.3f}  ({'EXCEEDS 1-STAGE LIMIT!' if r >= 0.95 else 'SELF-LOADING WALL (>2x power penalty)!' if r >= 0.50 else 'healthy linear regime'})")
        if r < 0.95:
            gm_ideal = 2.0 * math.pi * a.f_target * a.cl
            gm_actual = gm_ideal / (1.0 - r)
            id_req = gm_actual / gmid_use
            p_req = id_req * a.vdd
            line("plain 1-stage gm / ID / Power", f"gm = {eng(gm_actual, 'S')}, ID = {eng(id_req, 'A')}, P = {eng(p_req, 'W')} "
                 f"(self-loading factor {1.0/(1.0-r):.2f}x vs ideal)")
        print("  --- Architectural Speed Multipliers to beat the RC / fT wall at lower power ---")
        for name, bw_mult in [
            ("Active-inductor / -C neutralization (inductorless)", 1.65),
            ("Shunt-peaking (m=0.414 max-flat .. 0.707 max-BW)", 1.80),
            ("Bridged symmetrical T-coil (k=0.33..0.50)", 2.83),
            ("Half-rate 2-way parallelism (halves required BW)", 2.00),
            ("Quarter-rate 4-way parallelism (4x lower per-way BW)", 4.00),
        ]:
            r_eff = (a.f_target / bw_mult) / f_ceil
            if r_eff < 0.92:
                ways = 2.0 if "Half-rate" in name else (4.0 if "Quarter-rate" in name else 1.0)
                gm_m = 2.0 * math.pi * (a.f_target / bw_mult) * a.cl / (1.0 - r_eff)
                p_m = ways * (gm_m / gmid_use) * a.vdd
                line(f"  {name}", f"feasible (r_eff={r_eff:.2f}) -> total P ~ {eng(p_m, 'W')}")
        if r < 0.95:
            r_load = 1.0 / (2.0 * math.pi * (a.f_target / 1.80) * a.cl)
            l_sh = 0.414 * (r_load ** 2) * a.cl
            line("  Shunt-peaking passive target", f"R_L ~ {eng(r_load, 'Ohm')}, L_peak ~ {eng(l_sh, 'H')} (zero extra DC power)")


def cmd_feedback(a):
    """Bilateral asymptotic-gain model (H = A_inf*(-L/(1-L)) + rho/(1-L)) & reverse noise budget."""
    kt = K_B * (a.temp + 273.15)
    print(f"Bilateral Asymptotic-Gain & Reverse Noise Calculator (mode={a.mode})")
    gm, ro, rf, cf, cin, cl = a.gm, a.ro, a.rf, a.cf, a.cin, a.cl
    rs = a.rs if a.rs else 1e12  # current-source / photodiode input default

    # Asymptotic DC quantities (referencing controlled transconductor gm):
    # When gm -> inf, v_in -> 0 => A_inf(0) = -rf (transimpedance [Ohm] for tia, or -rf/rs [V/V] for inv)
    is_inv = (a.mode == "inv")
    if is_inv and not a.rs:
        sys.exit("ERROR: --mode inv requires --rs (source/input resistor)")
    a_inf_dc = (-rf / rs) if is_inv else (-rf)
    unit_g = "V/V" if is_inv else "Ohm"

    # Loop gain L(0) (return ratio of gm) and direct feedthrough rho(0) (at gm = 0):
    # At gm = 0, input & output are passively bridged by rf:
    denom_p = rs + rf + ro
    l_dc = gm * (ro * rs / denom_p)
    rho_dc = (ro / denom_p) if is_inv else (ro * rs / denom_p)
    h_dc = a_inf_dc * (l_dc / (1.0 + l_dc)) + rho_dc / (1.0 + l_dc)

    # Blackman's bilateral closed-loop input & output impedances:
    zin_open = (rs * (rf + ro)) / denom_p if not is_inv else rs + (rf * ro) / (rf + ro)
    zin_cl = (rf + ro) / (1.0 + gm * ro) if not is_inv else rs + (rf + ro) / (1.0 + gm * ro)
    zout_cl = (ro * (rs + rf) / denom_p) / (1.0 + l_dc)
    fz_rhp = gm / (2.0 * math.pi * cf) if cf > 0 else math.inf

    # Exact 2x2 AC frequency sweep for -3 dB BW and peaking:
    def solve_h(freq: float) -> complex:
        s = 2j * math.pi * freq
        yf = (1.0 / rf) + s * cf
        y11 = (1.0 / rs) + s * cin + yf
        y12 = -yf
        y21 = gm - yf
        y22 = (1.0 / ro) + s * cl + yf
        det = y11 * y22 - y12 * y21
        # Input Norton current: 1/rs per Volt for inv, else 1 A test current for tia
        i1 = (1.0 / rs) if is_inv else 1.0
        return (-y21 * i1) / det

    h0_mag = abs(solve_h(1.0))
    bw3, pk_db = None, 0.0
    for k_pt in range(400):
        f = 10.0 ** (3.0 + 8.5 * k_pt / 399.0)
        hm = abs(solve_h(f))
        ratio_db = 20.0 * math.log10(max(hm, 1e-30) / max(h0_mag, 1e-30))
        pk_db = max(pk_db, ratio_db)
        if bw3 is None and ratio_db <= -3.0:
            bw3 = f

    line("asymptotic gain A_inf(0)", f"{eng(a_inf_dc, unit_g)}")
    line("return ratio (loop gain) L(0)", f"{l_dc:.2f} ({20*math.log10(max(l_dc,1e-12)):.1f} dB) -> servo L/(1+L) = {l_dc/(1+l_dc):.4f}")
    line("bilateral direct leak rho(0)", f"{eng(rho_dc, unit_g)}  (bilateral feedforward RHP zero f_z = gm/(2pi*Cf) = {eng(fz_rhp, 'Hz')})")
    line("exact closed-loop gain H(0)", f"{eng(h_dc, unit_g)}  (naive A/(1+Abeta) misses rho!)")
    line("Blackman Zin_cl(0) / Zout_cl(0)", f"{eng(zin_cl, 'Ohm')} (open {eng(zin_open, 'Ohm')}) / {eng(zout_cl, 'Ohm')}")
    if bw3:
        line("exact nodal -3 dB BW / peaking", f"{eng(bw3, 'Hz')} / peaking = {pk_db:+.2f} dB")

    if a.in_rms_max and a.bw:
        # Reverse noise budget: split total input-referred current noise variance i_n,tot^2 between R_F (share alpha) and FET channel gm (1-alpha)
        in2_tot = a.in_rms_max ** 2
        in2_rf_max = a.rf_noise_share * in2_tot
        rf_min = 4.0 * kt * a.bw / max(in2_rf_max, 1e-36)
        in2_fet_max = (1.0 - a.rf_noise_share) * in2_tot
        # FET input-referred current noise integrated over [0, BW] = 4*kT*gamma/gm * ((1/RF^2)*BW + (4*pi^2/3)*(cin+cf)^2 * BW^3)
        c_tot_in = cin + cf
        gm_min = 4.0 * kt * a.gamma * ((a.bw / (rf ** 2)) + (4.0 * (math.pi ** 2) / 3.0) * (c_tot_in ** 2) * (a.bw ** 3)) / max(in2_fet_max, 1e-36)
        print("  --- Reverse Noise Budget (solving required gm & R_F from target noise) ---")
        line("target input RMS current noise", f"<= {eng(a.in_rms_max, 'A')} rms over BW = {eng(a.bw, 'Hz')}")
        line(f"min R_F ({100*a.rf_noise_share:.0f}% budget share)", f"R_F >= {eng(rf_min, 'Ohm')}  ({'PASS' if rf >= rf_min else 'FAIL: raise R_F!'})")
        line(f"min core gm ({100*(1-a.rf_noise_share):.0f}% budget share)", f"gm >= {eng(gm_min, 'S')}  ({'PASS' if gm >= gm_min else 'FAIL: raise gm or lower Cin!'})")


def _fit_sine_4p(ts: list[float], ys: list[float], f_est: float | None = None) -> tuple[float, float, float, float, list[float]]:
    """IEEE-1241 4-parameter least-squares sine fit: y_hat = A*cos(wt) + B*sin(wt) + C."""
    n = len(ys)
    dt = (ts[-1] - ts[0]) / max(n - 1, 1)
    fs = 1.0 / max(dt, 1e-30)
    y_mean = sum(ys) / n
    yc = [y - y_mean for y in ys]

    if not f_est:
        # Coarse DFT grid search (256 bins up to Nyquist)
        n_grid = min(max(n // 2, 64), 512)
        best_p, best_k = -1.0, 1
        for k in range(1, n_grid):
            w = 2.0 * math.pi * (k * 0.5 * fs / n_grid)
            re_s = sum(yc[i] * math.cos(w * ts[i]) for i in range(n))
            im_s = sum(yc[i] * math.sin(w * ts[i]) for i in range(n))
            pw = re_s * re_s + im_s * im_s
            if pw > best_p:
                best_p, best_k = pw, k
        f_est = best_k * 0.5 * fs / n_grid

    def eval_w(f_try: float):
        w = 2.0 * math.pi * f_try
        cs = [math.cos(w * t) for t in ts]
        sn = [math.sin(w * t) for t in ts]
        m = [
            [sum(c * c for c in cs), sum(c * s for c, s in zip(cs, sn)), sum(cs)],
            [sum(c * s for c, s in zip(cs, sn)), sum(s * s for s in sn), sum(sn)],
            [sum(cs), sum(sn), float(n)],
        ]
        rhs = [sum(y * c for y, c in zip(ys, cs)), sum(y * s for y, s in zip(ys, sn)), sum(ys)]
        ca, cb, cc = _solve_linear(m, rhs)
        err = [ys[i] - (ca * cs[i] + cb * sn[i] + cc) for i in range(n)]
        sse = sum(e * e for e in err)
        return sse, ca, cb, cc, err

    df = max(fs / max(n, 4), f_est * 0.02)
    lo, hi = max(1e-3, f_est - df), min(0.499 * fs, f_est + df)
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    x1, x2 = hi - phi * (hi - lo), lo + phi * (hi - lo)
    f1, f2 = eval_w(x1)[0], eval_w(x2)[0]
    for _ in range(55):
        if f1 < f2:
            hi, x2, f2 = x2, x1, f1
            x1 = hi - phi * (hi - lo)
            f1 = eval_w(x1)[0]
        else:
            lo, x1, f1 = x1, x2, f2
            x2 = lo + phi * (hi - lo)
            f2 = eval_w(x2)[0]
    f_best = 0.5 * (lo + hi)
    _, ca, cb, cc, err = eval_w(f_best)
    return f_best, ca, cb, cc, err


def cmd_adcdiag(a):
    """IEEE-1241 4-param sine fit, Polar static/dynamic error decomposition & bit-weight calibration."""
    header, rows = read_csv(a.csv)
    if len(rows) < 16:
        sys.exit("ERROR: need at least 16 samples for ADC spectral/polar diagnostics")
    low = [h.lower() for h in header]
    ts = column(header, rows, "time", "t")
    if ts is None:
        fs = a.fs or 1.0
        ts = [i / fs for i in range(len(rows))]
    else:
        fs = a.fs or ((len(ts) - 1) / max(ts[-1] - ts[0], 1e-30))

    print(f"ADC Multi-Dimensional Diagnostic & Calibration Engine (N={len(rows)}, fs={eng(fs, 'Hz')})")
    if a.bit_cols:
        bcols = [c.strip().lower() for c in a.bit_cols.split(",") if c.strip()]
        idxs = [low.index(c) for c in bcols]
        m_bits = len(idxs)
        bits_mat = [[float(r[j]) for j in idxs] for r in rows]
        # Raw binary weights (MSB first)
        w_nom = [2.0 ** (m_bits - 1 - k) for k in range(m_bits)]
        ys_raw = [sum(w_nom[k] * b[k] for k in range(m_bits)) for b in bits_mat]
        f0, ca0, cb0, _, err0 = _fit_sine_4p(ts, ys_raw, a.fin)
        sig0_p = 0.5 * (ca0 * ca0 + cb0 * cb0)
        err0_p = sum(e * e for e in err0) / len(err0)
        sndr0 = 10.0 * math.log10(max(sig0_p, 1e-30) / max(err0_p, 1e-30))

        # Foreground Least-Squares Bit-Weight Calibration: fix MSB weight = w_nom[0], solve w_1..w_{M-1} + cos + sin + dc!
        w_rad = 2.0 * math.pi * f0
        p_dim = (m_bits - 1) + 3
        ata = [[0.0] * p_dim for _ in range(p_dim)]
        atb = [0.0] * p_dim
        for i, b in enumerate(bits_mat):
            # y_msb = -w_nom[0]*b[0] == sum_{k=1..M-1} w_k*b[k] - A*cos - B*sin - C
            vec = [b[k] for k in range(1, m_bits)] + [-math.cos(w_rad * ts[i]), -math.sin(w_rad * ts[i]), -1.0]
            target = -w_nom[0] * b[0]
            for r_i in range(p_dim):
                atb[r_i] += vec[r_i] * target
                for c_i in range(p_dim):
                    ata[r_i][c_i] += vec[r_i] * vec[c_i]
        sol = _solve_linear(ata, atb)
        w_cal = [w_nom[0]] + sol[:m_bits - 1]
        ys = [sum(w_cal[k] * b[k] for k in range(m_bits)) for b in bits_mat]
        line("uncalibrated SNDR / ENOB", f"{sndr0:.2f} dB / {(sndr0 - 1.76)/6.02:.2f} bits")
        line("calibrated bit weights", ", ".join(f"{w:.2f}" for w in w_cal))
    else:
        ys_col = column(header, rows, a.col, "v", "code", "out", "vout") if a.col else column(header, rows, "v", "code", "out", "vout", header[-1])
        if ys_col is None:
            sys.exit(f"ERROR: could not find value column in {header}")
        ys = ys_col

    f_fit, ca, cb, cc, err = _fit_sine_4p(ts, ys, a.fin)
    amp = math.hypot(ca, cb)
    phi0 = math.atan2(-cb, ca)  # y_sig = amp * cos(w*t + phi0)
    sig_pwr = 0.5 * amp * amp
    tot_err_pwr = sum(e * e for e in err) / len(err)
    sndr_db = 10.0 * math.log10(max(sig_pwr, 1e-30) / max(tot_err_pwr, 1e-30))
    enob = (sndr_db - 1.76) / 6.02

    # Polar Harmonic & Static-vs-Dynamic Decomposition (k = 2..7 aligned to fundamental phase theta_i = w*t_i + phi0!)
    w_fit = 2.0 * math.pi * f_fit
    n = len(ys)
    harm_p_tot = 0.0
    static_p = 0.0
    dynamic_p = 0.0
    max_spur_p = 1e-36
    h_notes = []
    for k in range(2, 8):
        # Project error onto cos(k*theta) [IN-PHASE = static memoryless nonlinearity!] and sin(k*theta) [QUADRATURE = dynamic settling/slewing/jitter!]
        c_k = (2.0 / n) * sum(err[i] * math.cos(k * (w_fit * ts[i] + phi0)) for i in range(n))
        s_k = (2.0 / n) * sum(err[i] * math.sin(k * (w_fit * ts[i] + phi0)) for i in range(n))
        pk = 0.5 * (c_k * c_k + s_k * s_k)
        harm_p_tot += pk
        static_p += 0.5 * c_k * c_k
        dynamic_p += 0.5 * s_k * s_k
        max_spur_p = max(max_spur_p, pk)
        if k <= 5:
            hd_dbc = 10.0 * math.log10(max(pk, 1e-36) / max(sig_pwr, 1e-30))
            ang_deg = math.degrees(math.atan2(s_k, c_k))
            h_notes.append(f"HD{k}={hd_dbc:.1f} dBc (polar {ang_deg:+.0f} deg)")

    noise_only_p = max(tot_err_pwr - harm_p_tot, 1e-36)
    snr_db = 10.0 * math.log10(max(sig_pwr, 1e-30) / noise_only_p)
    thd_db = 10.0 * math.log10(max(harm_p_tot, 1e-36) / max(sig_pwr, 1e-30))
    sfdr_db = 10.0 * math.log10(max(sig_pwr, 1e-30) / max_spur_p)

    line("4-param fitted fin / amplitude", f"{eng(f_fit, 'Hz')} / {amp:.5g} pk (DC = {cc:.5g})")
    line("SNDR (SINAD) / ENOB", f"{sndr_db:.2f} dB / {enob:.2f} bits")
    line("SNR / THD / SFDR", f"{snr_db:.2f} dB / {thd_db:.2f} dB / {sfdr_db:.2f} dBc")
    line("Polar harmonics (HD2..HD5)", ", ".join(h_notes))
    if harm_p_tot > 0.05 * tot_err_pwr:
        st_pct = 100.0 * static_p / max(harm_p_tot, 1e-36)
        dy_pct = 100.0 * dynamic_p / max(harm_p_tot, 1e-36)
        verdict = (
            "STATIC-DOMINATED (CDAC cap mismatch / static gm nonlinearity)" if st_pct >= 65 else
            "DYNAMIC-DOMINATED (T&H switch Ron, incomplete DAC/ref settling, or slewing!)" if dy_pct >= 55 else
            "MIXED static + dynamic nonlinearity"
        )
        line("Polar distortion split", f"Static (in-phase) = {st_pct:.1f}%, Dynamic (quadrature) = {dy_pct:.1f}% -> {verdict}")
    else:
        line("Error regime", "NOISE-DOMINATED (harmonics < 5% of total error -> limited by kT/C, comparator noise, or clock jitter)")


def cmd_dsm(a):
    """Schreier Delta-Sigma Modulator NTF synthesizer (OBG Lee limit, optimal Chebyshev zeros, CIFF & CT-DSM ELD/jitter)."""
    kt = K_B * (a.temp + 273.15)
    order = int(a.order)
    osr = float(a.osr)
    nlev = 2 ** int(a.bits)
    # Optimal in-band NTF zero placement gain (0, 3.5, 8, 13, 18 dB for orders 1..5)
    zero_gain_db = {1: 0.0, 2: 3.5, 3: 8.0, 4: 13.0, 5: 18.0}.get(order, 18.0) if a.opt_zeros else 0.0

    # Pure differentiator (1 - z^-1)^L has high-freq gain 2^L; clamping out-of-band gain ||NTF||_inf <= h_inf (Lee's rule ~1.5 for 1-bit)
    # places Butterworth NTF poles and scales NTF by ~ (h_inf / 2^L) when 2^L > h_inf (out-of-band gain penalty)
    # Integrate the Butterworth-clamped |NTF(e^jw)|^2 over [0, pi/OSR]:
    w_band = math.pi / osr
    # Optimal normalized zero frequencies in [0, 1] of passband (Chebyshev roots):
    opt_z_norm = {
        1: [],
        2: [1.0 / math.sqrt(3.0)],
        3: [0.0, math.sqrt(3.0 / 5.0)],
        4: [math.sqrt(3.0 / 7.0 - (2.0 / 7.0) * math.sqrt(6.0 / 5.0)), math.sqrt(3.0 / 7.0 + (2.0 / 7.0) * math.sqrt(6.0 / 5.0))],
        5: [0.0, 0.538469, 0.906180],
    }.get(order, []) if a.opt_zeros else []

    # Calibrate NTF pole radius r_p (0 <= r_p < 1) so max_{w in [0, pi]} |NTF(e^jw)| == a.h_inf!
    def build_zeros():
        zs = []
        if not opt_z_norm:
            zs = [1.0 + 0j] * order
        else:
            for zn in opt_z_norm:
                ang = zn * w_band
                if zn == 0.0:
                    zs.append(1.0 + 0j)
                else:
                    zs.append(cmath.rect(1.0, ang))
                    zs.append(cmath.rect(1.0, -ang))
            while len(zs) < order:
                zs.append(1.0 + 0j)
        return zs[:order]

    z_list = build_zeros()

    def ntf_mag2(w: float, r_pole: float) -> float:
        ejw = cmath.rect(1.0, w)
        num_c = 1.0 + 0j
        for zc in z_list:
            num_c *= (ejw - zc)
        # Real-axis / Butterworth-like damped pole cluster at r_pole stabilizing ||NTF||_inf = h_inf:
        den_c = (ejw - r_pole) ** order
        return (abs(num_c) / max(abs(den_c), 1e-30)) ** 2

    # Bisection on r_pole in [-0.95, 0.98] so |NTF(pi)| = ((2) / | -1 - r_pole |)^L == h_inf (when 2^L > h_inf):
    # At w = pi, |num| ~= 2^L and |den| = (1 + r_pole)^L -> 1 + r_pole = 2 / (h_inf^(1/L))!
    r_pole = max(-0.85, min(0.95, (2.0 / (a.h_inf ** (1.0 / order))) - 1.0)) if a.h_inf < (2.0 ** order) else 0.0

    # Integrate in-band NTF power (1/pi) * int_0^{pi/OSR} |NTF(e^jw)|^2 dw:
    n_int = 200
    dw = w_band / n_int
    ntf_ib_pwr = (1.0 / math.pi) * sum(ntf_mag2((i + 0.5) * dw, r_pole) * dw for i in range(n_int))

    # Max stable input amplitude MSA (fraction of full-scale +-Vref/2): ~0.70 for 1-bit h_inf=1.5, ~0.88 for multi-bit!
    msa = min(0.92, max(0.35, (1.05 - 0.23 * a.h_inf) if int(a.bits) == 1 else (0.95 - 0.06 * a.h_inf)))
    lsb = a.vfs / max(nlev - 1, 1) if int(a.bits) > 1 else a.vfs
    vq2 = (lsb ** 2) / 12.0
    vsig_pk = 0.5 * a.vfs * msa
    psig = 0.5 * (vsig_pk ** 2)
    pquant_ib = vq2 * ntf_ib_pwr
    sqnr_db = 10.0 * math.log10(psig / max(pquant_ib, 1e-36))

    fs = 2.0 * a.bw * osr
    print(f"Schreier Delta-Sigma Modulator Synthesizer (L={order}, OSR={osr:g}, {int(a.bits)}-bit quantizer, {'CT' if a.ct else 'DT-SC'})")
    line("sampling rate fs = 2*BW*OSR", f"{eng(fs, 'Hz')}  (signal BW = {eng(a.bw, 'Hz')})")
    line("Lee OBG ||NTF||_inf / MSA", f"{a.h_inf:g} (pole radius r_p={r_pole:.3f}) / MSA = {100*msa:.0f}% FS ({vsig_pk:.3g} V pk)")
    line("predicted in-band SQNR", f"{sqnr_db:.1f} dB -> {(sqnr_db - 1.76)/6.02:.2f} ENOB  ({'optimized Chebyshev zeros (+'+f'{zero_gain_db:.1f} dB)' if a.opt_zeros else 'all zeros at DC'})")

    # Thermal noise budget for target SNDR (default: thermal noise 6 dB below target or quantization):
    sndr_tgt = a.sndr_target if a.sndr_target else (sqnr_db - 3.0)
    p_th_max = max(psig / (10.0 ** (sndr_tgt / 10.0)) - pquant_ib, 0.25 * pquant_ib)
    if not a.ct:
        # DT-SC 1st integrator: 2 phases (sample + integrate) * 2kT/(Cs * OSR) diff -> P_n,ib ~= 4*kT / (Cs * OSR)
        cs_min = 4.0 * kt / (osr * max(p_th_max, 1e-36))
        line(f"min 1st-stage sampling Cs (SNDR={sndr_tgt:.1f}dB)", f"Cs >= {eng(cs_min, 'F')} per side (scales down by OSR={osr:g}!)")
    else:
        # CT-DSM 1st-stage input + DAC resistors: v_n,ib^2 = 8 * kT * R_in * BW (diff pair of R_in + matched R_dac)
        rin_max = p_th_max / (8.0 * kt * a.bw)
        line(f"max CT 1st-stage R_in (SNDR={sndr_tgt:.1f}dB)", f"R_in <= {eng(rin_max, 'Ohm')} (input C_int ~ 1/(2*pi*fs*R_in) = {eng(1.0/(2*math.pi*fs*max(rin_max,1.0)), 'F')})")
        k0_eld = a.eld_ui
        # NRZ CT-DSM clock jitter SNR: sigma_v,jit^2 = (sigma_dt * fs)^2 * (dv_dac^2 / OSR); for 1-bit NRZ ~ (vfs)^2 * (sigma_t * fs)^2 / (2 * OSR)
        if a.jitter:
            pj_nrz = ((a.vfs * a.jitter * fs) ** 2) / ((nlev - 1) ** 2 * 2.0 * osr)
            snr_jit_nrz = 10.0 * math.log10(psig / max(pj_nrz, 1e-36))
            line("CT-DSM ELD direct-path tap k0", f"k0 = tau_d / Ts = {k0_eld:.3f}  (sum directly at quantizer input to restore NTF!)")
            line(f"CT NRZ DAC jitter limit ({eng(a.jitter, 's')})", f"SNR_jitter(NRZ) = {snr_jit_nrz:.1f} dB  (RZ DAC is 6 dB more jitter-sensitive; FIR/multi-bit DAC improves by 20*log10(N_tap)!)")


def _parse_s2p(path: str) -> list[tuple[float, complex, complex, complex, complex]]:
    """Parse Touchstone .s2p (HZ/KHZ/MHZ/GHZ, DB/MA/RI)."""
    f_mult = 1.0e9
    fmt = "MA"
    pts = []
    nums: list[float] = []
    for raw in open(path, encoding="utf-8", errors="replace"):
        ln = raw.split("!", 1)[0].strip()
        if not ln:
            continue
        if ln.startswith("#"):
            toks = ln[1:].upper().split()
            for t in toks:
                if t in ("HZ", "KHZ", "MHZ", "GHZ"):
                    f_mult = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}[t]
                elif t in ("DB", "MA", "RI"):
                    fmt = t
            continue
        if ln.startswith("["):
            continue
        nums.extend(float(x) for x in ln.split())
    for i in range(0, (len(nums) // 9) * 9, 9):
        f = nums[i] * f_mult
        pairs = [(nums[i + 1 + 2 * k], nums[i + 2 + 2 * k]) for k in range(4)]
        cvals = []
        for a1, a2 in pairs:
            if fmt == "RI":
                cvals.append(complex(a1, a2))
            elif fmt == "DB":
                cvals.append(cmath.rect(10.0 ** (a1 / 20.0), math.radians(a2)))
            else:
                cvals.append(cmath.rect(a1, math.radians(a2)))
        pts.append((f, cvals[0], cvals[1], cvals[2], cvals[3]))  # f, S11, S21, S12, S22
    return pts


def cmd_rf(a):
    """Wideband 2-Port Rollett K & Edwards-Sinsky mu>1 stability audit + Cripps PA load-pull & transformer synthesis."""
    if a.s2p:
        pts = _parse_s2p(a.s2p)
        if not pts:
            sys.exit(f"ERROR: no 2-port S-parameter rows parsed from {a.s2p}")
        worst_mu, worst_f, worst_k = math.inf, 0.0, math.inf
        pk_s21, pk_f = -math.inf, 0.0
        best_s11, s11_f = math.inf, 0.0
        unstable_bands = 0
        for f, s11, s21, s12, s22 in pts:
            det = s11 * s22 - s12 * s21
            s12s21 = abs(s12 * s21)
            k_f = (1.0 - abs(s11) ** 2 - abs(s22) ** 2 + abs(det) ** 2) / max(2.0 * s12s21, 1e-30)
            mu_load = (1.0 - abs(s11) ** 2) / max(abs(s22 - det * s11.conjugate()) + s12s21, 1e-30)
            if mu_load < 1.0:
                unstable_bands += 1
            if mu_load < worst_mu:
                worst_mu, worst_f, worst_k = mu_load, f, k_f
            g_db = 20.0 * math.log10(max(abs(s21), 1e-30))
            if g_db > pk_s21:
                pk_s21, pk_f = g_db, f
            r_db = 20.0 * math.log10(max(abs(s11), 1e-30))
            if r_db < best_s11:
                best_s11, s11_f = r_db, f

        print(f"Wideband RF 2-Port Stability & Match Audit ({len(pts)} points: {eng(pts[0][0], 'Hz')} .. {eng(pts[-1][0], 'Hz')})")
        line("peak |S21| / min |S11|", f"{pk_s21:.2f} dB @ {eng(pk_f, 'Hz')} / {best_s11:.2f} dB @ {eng(s11_f, 'Hz')}")
        line("min Edwards-Sinsky mu_load", f"{worst_mu:.3f} (K={worst_k:.3f}) @ {eng(worst_f, 'Hz')}")
        line("unconditional stability verdict",
             "PASS (mu > 1.00 across entire band!)" if worst_mu > 1.0 else
             f"FAIL: POTENTIALLY UNSTABLE at {unstable_bands}/{len(pts)} points (worst @ {eng(worst_f, 'Hz')}) -> damp bias/cascode choke!")

    if a.pa:
        if not (a.vdd and a.pout_dbm and a.f0):
            sys.exit("ERROR: --pa requires --vdd, --pout-dbm, and --f0")
        p_watts = 10.0 ** ((a.pout_dbm - 30.0) / 10.0)
        v_sw = max(a.vdd - a.vknee, 0.05)
        # Cripps load-line R_opt = V_sw^2 / (2 * P_out) (single-ended; differential 2x V_sw -> 2 * V_sw^2 / P_out if diff)
        mult_diff = 2.0 if a.differential else 0.5
        r_opt = mult_diff * (v_sw ** 2) / p_watts
        i_pk = (2.0 * v_sw / r_opt) if not a.differential else (4.0 * v_sw / r_opt)
        eta_ideal = {"a": 50.0, "ab": 65.0, "e": 100.0, "f": 90.7}[a.class_mode]
        eta_prac = eta_ideal * (v_sw / a.vdd) * 0.82
        w0 = 2.0 * math.pi * a.f0
        print(f"Cripps RF Power Amplifier & Transformer Synthesis ({a.class_mode.upper()}, {'Diff' if a.differential else 'SE'}, f0={eng(a.f0, 'Hz')})")
        line("target P_sat / V_swing", f"{a.pout_dbm:g} dBm ({eng(p_watts, 'W')}) / V_dd - V_knee = {v_sw:.3g} V")
        line("Cripps optimal load R_opt", f"{r_opt:.2f} Ohm  (peak switch current I_max ~ {eng(i_pk, 'A')}, practical PAE ~ {eta_prac:.1f}%)")
        if r_opt < a.z0:
            q_m = math.sqrt(a.z0 / r_opt - 1.0)
            l_ser = q_m * r_opt / w0
            c_sh = q_m / (w0 * a.z0)
            line(f"L-match to {a.z0:g} Ohm (Q={q_m:.2f})", f"series L = {eng(l_ser, 'H')}, shunt C = {eng(c_sh, 'F')} (frac BW ~ {100/max(q_m,0.2):.0f}%)")
        # On-chip coupled transformer balun with finite k = a.k_xfmr (< 1!): effective impedance step ratio (k * n)^2 = R_opt / Z0
        k_c = a.k_xfmr
        l2 = a.z0 / (w0 * 1.5)
        l1 = l2 * (r_opt / a.z0) / (k_c ** 2)
        c_tune1 = 1.0 / ((w0 ** 2) * l1 * (1.0 - 0.5 * k_c ** 2))
        line(f"On-chip Balun (k={k_c:g})", f"L_pri = {eng(l1, 'H')}, L_sec = {eng(l2, 'H')}, C_pri_tune ~ {eng(c_tune1, 'F')}")


def cmd_buckcomp(a):
    """Synthesize Type-III (Voltage-Mode) or Type-II + Slope-Comp (Current-Mode) Buck DC-DC Compensator."""
    d = a.vout / a.vin
    f_lc = 1.0 / (2.0 * math.pi * math.sqrt(a.l * a.cout))
    f_esr = 1.0 / (2.0 * math.pi * max(a.esr, 1e-6) * a.cout)
    fc = a.fc if a.fc else 0.12 * a.fsw
    print(f"DC-DC Synchronous Buck Compensator Synthesizer ({a.mode.upper()}-mode, Vin={a.vin:g}V -> Vout={a.vout:g}V, D={d:.3f})")
    line("f_sw / target crossover f_c", f"{eng(a.fsw, 'Hz')} / {eng(fc, 'Hz')}  (f_LC = {eng(f_lc, 'Hz')}, f_ESR = {eng(f_esr, 'Hz')})")
    r1 = a.r1
    r_bot = r1 * a.vref / max(a.vout - a.vref, 1e-6)
    line("feedback divider R_top / R_bot", f"R1 (top) = {eng(r1, 'Ohm')}, R_bot = {eng(r_bot, 'Ohm')} (for Vref = {a.vref:g} V)")

    if a.mode == "voltage":
        # Type-III compensator for double LC pole: two zeros at 0.75*f_LC and f_LC; two poles at min(f_ESR, fsw/2) and fsw/2!
        fz1, fz2 = 0.75 * f_lc, 1.0 * f_lc
        fp1, fp2 = min(f_esr, 0.5 * a.fsw), 0.5 * a.fsw
        # Midband modulator gain |G_vd(fc)| ~= (Vin / Vramp) * (f_lc / fc)^2
        r2 = r1 * (a.vramp / a.vin) * ((fc / f_lc) ** 2) * (fp1 / max(fp1, fc))
        r2 = max(r2, 500.0)
        c1 = 1.0 / (2.0 * math.pi * fz1 * r2)
        c2 = 1.0 / (2.0 * math.pi * fp2 * r2)
        c3 = 1.0 / (2.0 * math.pi * fz2 * r1)
        r3 = 1.0 / max(2.0 * math.pi * fp1 * c3, 1e-12)
        line("Type-III feedback branch (R2+C1||C2)", f"R2 = {eng(r2, 'Ohm')}, C1 = {eng(c1, 'F')}, C2 = {eng(c2, 'F')}")
        line("Type-III input-lead branch (R3+C3 || R1)", f"R3 = {eng(r3, 'Ohm')}, C3 = {eng(c3, 'F')}")
        line("placed zeros / poles", f"fz1={eng(fz1, 'Hz')}, fz2={eng(fz2, 'Hz')} | fp1={eng(fp1, 'Hz')}, fp2={eng(fp2, 'Hz')}")
    else:
        # Peak current-mode Buck: inner loop turns L into current source; check D > 0.5 subharmonic oscillation & slope ramp Se!
        s_up = (a.vin - a.vout) / a.l
        s_dn = a.vout / a.l
        se_min = max(0.0, s_dn - 0.5 * s_up) if d >= 0.45 else 0.5 * s_dn
        # Type-II Gm-EA compensator on Cout: Gm_EA * R_c * (1/(2*pi*fc*Cout)) * (1/R_sense) * (Vref/Vout) = 1
        beta_fb = a.vref / a.vout
        rc = (2.0 * math.pi * fc * a.cout * a.rsense) / max(a.gm_ea * beta_fb, 1e-12)
        fz = fc / 3.8
        fp = min(f_esr, 0.5 * a.fsw)
        cc1 = 1.0 / (2.0 * math.pi * fz * rc)
        cc2 = 1.0 / (2.0 * math.pi * fp * rc)
        line("inductor slopes S_up / S_down", f"{s_up*1e-6:.3g} A/us / {s_dn*1e-6:.3g} A/us  ({'SUBHARMONIC RISK (D>=0.5): slope comp MANDATORY!' if d >= 0.5 else 'D < 0.5'})")
        line("min slope-compensation ramp Se", f">= {se_min*1e-6:.3g} A/us  (V_ramp_slope >= {se_min*a.rsense*1e-6:.3g} V/us for R_sense={eng(a.rsense, 'Ohm')})")
        line("Type-II Gm-EA comp (Rc + Cc1 || Cc2)", f"Rc = {eng(rc, 'Ohm')}, Cc1 = {eng(cc1, 'F')}, Cc2 = {eng(cc2, 'F')} (PM >= 60 deg)")


def _parcap_netlist_schedule(path: str, subckt_filter: str | None, proc: str) -> None:
    """Parse a Spectre netlist and output a physics-based per-node lvsIgnore=t C_par schedule for every signal/clk/ctrl net."""
    proc_db = {
        "legacy": (0.15e-15, 0.20e-15, 0.18e-15, "older planar Al/Cu (rough starting values)"),
        "planar": (0.22e-15, 0.25e-15, 0.20e-15, "planar Cu/low-k (rough starting values)"),
        "finfet": (0.32e-15, 0.30e-15, 0.22e-15, "FinFET (rough starting values)"),
    }
    c_strap_um, c_via, c_wire_um, p_desc = proc_db[proc]
    raw_txt = open(path, encoding="utf-8", errors="replace").read()
    # Join Spectre line continuations
    joined = re.sub(r"\\\r?\n\s*", " ", raw_txt)
    rail_re = re.compile(r"^(0|a?vdd\w*|d?vdd\w*|cvdd\w*|vsup\w*|a?vss\w*|d?vss\w*|a?gnd\w*|gnd!|sub\w*)$", re.I)

    blocks: list[tuple[str, list[str], list[str]]] = []
    cur_name, cur_ports, cur_lines = None, [], []
    for ln in joined.splitlines():
        s = ln.strip()
        if not s or s.startswith("//") or s.startswith("*"):
            continue
        m_sub = re.match(r"^(?:inline\s+)?subckt\s+(\S+)\s*(.*)$", s)
        if m_sub:
            cur_name = m_sub.group(1)
            cur_ports = m_sub.group(2).split()
            cur_lines = []
            continue
        if s.startswith("ends"):
            if cur_name:
                blocks.append((cur_name, cur_ports, cur_lines))
            cur_name = None
            continue
        if cur_name is not None:
            cur_lines.append(s)

    known_subckts = {nm for nm, _, _ in blocks}
    print(f"Full-Circuit Per-Node Pre-Layout Parasitic C Schedule ({p_desc})")
    print("Place an analogLib/cap (lvsIgnore=TRUE) from each signal/clk/data/ctrl node to VSS:\n")
    print(f"{'subckt':22s} | {'net':14s} | {'role':10s} | {'sum_W(um)':>9s} | {'pins':>4s} | {'L_est(um)':>9s} | {'C_par(fF)':>9s}")
    print("-" * 92)

    for bname, ports, blines in blocks:
        if subckt_filter and subckt_filter.lower() not in bname.lower():
            continue
        stats: dict[str, dict[str, float]] = {}
        port_set = set(ports)

        def _rec(n: str):
            return stats.setdefault(n, {"w_um": 0.0, "pins": 0.0, "sub_pins": 0.0, "res_um2": 0.0})

        for st in blines:
            m_inst = re.match(r"^(\S+)\s*\(([^)]*)\)\s*(\S+)\s*(.*)$", st)
            if not m_inst:
                continue
            iname, terms_s, master, rest = m_inst.groups()
            if iname.upper().startswith("CPAR"):
                continue  # ignore existing lvsIgnore caps so re-running is idempotent!
            tlist = terms_s.split()
            kv = dict(re.findall(r"(\w+)\s*=\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?[A-Za-z]*)", rest))
            if master in known_subckts:
                for tn in tlist:
                    if not rail_re.match(tn):
                        r = _rec(tn)
                        r["pins"] += 1.0
                        r["sub_pins"] += 1.0
            elif len(tlist) >= 4 and ("l" in kv and "w" in kv):
                try:
                    w_tot_um = num(kv["w"]) * float(kv.get("multi", kv.get("m", "1"))) * 1e6
                except Exception:
                    w_tot_um = 1.0
                for idx_t, tn in enumerate(tlist[:3]):  # D, G, S (skip B at idx 3)
                    if not rail_re.match(tn):
                        r = _rec(tn)
                        r["pins"] += 1.0
                        # Gate strap ~0.65x active drain/source finger-comb capacitance per micron
                        r["w_um"] += w_tot_um * (0.65 if idx_t == 1 else 1.0)
            elif len(tlist) >= 2 and ("r" in master.lower() or ("l" in kv and "w" in kv)):
                try:
                    area = (num(kv["w"]) * 1e6) * (num(kv["l"]) * 1e6) * float(kv.get("segments", "1"))
                except Exception:
                    area = 2.0
                for tn in tlist[:2]:
                    if not rail_re.match(tn):
                        r = _rec(tn)
                        r["pins"] += 1.0
                        r["res_um2"] += area
            else:
                for tn in tlist:
                    if not rail_re.match(tn):
                        _rec(tn)["pins"] += 1.0

        for nname in sorted(stats):
            st_n = stats[nname]
            nu = nname.upper()
            is_port = nname in port_set
            if st_n["sub_pins"] >= 1 and is_port:
                role, l_floor = "inter_port", 24.0
            elif st_n["sub_pins"] >= 2:
                role, l_floor = "inter_bus", 20.0 + 5.0 * st_n["sub_pins"]
            elif any(k in nu for k in ("CK", "CLK", "PH", "FREF", "FB", "OUT", "UP", "DN", "MOD", "RST")):
                role, l_floor = "clk_hs", 10.0
            elif is_port:
                role, l_floor = "ctrl_port", 8.0
            else:
                role, l_floor = "local_int", 4.5
            l_est = l_floor + 1.8 * st_n["pins"] + 0.55 * math.sqrt(max(st_n["w_um"], 0.5))
            c_f = (c_strap_um * st_n["w_um"]) + (c_via * st_n["pins"]) + (c_wire_um * l_est) + (0.045e-15 * st_n["res_um2"])
            print(f"{bname[:22]:22s} | {nname[:14]:14s} | {role:10s} | {st_n['w_um']:9.2f} | {int(st_n['pins']):4d} | {l_est:9.1f} | {c_f*1e15:9.2f}")


def cmd_parcap(a):
    """Estimate pre-layout interconnect, finger-strap & passive-substrate C_par to ground for lvsIgnore=t caps."""
    if getattr(a, "netlist", None):
        _parcap_netlist_schedule(a.netlist, a.subckt, a.process)
        return
    if a.w_sum is None:
        sys.exit("ERROR: provide either --netlist <input.scs> or --w-sum <width>")
    # Process-class BEOL & M0/M1/M2 finger-strap constants (rough starting values: replace with extraction data):
    # BSIM models already capture intrinsic Cgg & junction Cjd, so C_par models ONLY layout metal/via/strap/fringe delta!
    proc_db = {
        "legacy": (0.15e-15, 0.20e-15, 0.18e-15, "older planar Al/Cu (rough starting values)"),
        "planar": (0.22e-15, 0.25e-15, 0.20e-15, "planar Cu/low-k (rough starting values)"),
        "finfet": (0.32e-15, 0.30e-15, 0.22e-15, "FinFET (tall M0/M1 trench-contact sidewall; rough starting values)"),
    }
    c_strap_per_um, c_pin_via, c_wire_per_um, p_desc = proc_db[a.process]
    span_floor_um = {
        "local": 6.0,
        "diffpair": 12.0,
        "interstage": 22.0,
        "clock": 35.0,
        "topbus": 80.0,
    }[a.node_class]

    w_um = a.w_sum * 1e6
    # Estimate Manhattan wire length from device bounding perimeter + node-class span floor if not given explicitly
    l_wire_um = a.wire_um if a.wire_um is not None else (span_floor_um + 0.85 * math.sqrt(max(w_um, 1.0)) * a.n_terms)
    c_strap = c_strap_per_um * w_um + c_pin_via * a.n_terms
    c_wire = c_wire_per_um * l_wire_um
    c_pas = 0.025 * a.mom_c + 0.5 * (0.09e-15 * a.res_area_um2)
    c_tot = c_strap + c_wire + c_pas

    print(f"Pre-Layout Critical-Node Parasitic C Estimator ({p_desc}, class={a.node_class})")
    line("connected FET width & pins", f"sum(W) = {w_um:.2f} um across {a.n_terms} terminal(s)")
    line("1. M0/M1/M2 finger-strap + vias", f"{eng(c_strap, 'F')}  ({c_strap_per_um*1e15:.2f} fF/um * W + {c_pin_via*1e15:.2f} fF/pin)")
    line("2. Manhattan routing wire C_wire", f"{eng(c_wire, 'F')}  (L_est = {l_wire_um:.1f} um @ {c_wire_per_um*1e15:.2f} fF/um)")
    if c_pas > 0:
        line("3. Passive fringe/bottom-plate", f"{eng(c_pas, 'F')}  (2.5% of MOM={eng(a.mom_c,'F')} + R_area={a.res_area_um2:g} um^2)")
    line("TOTAL estimated C_par (to VSS)", f"{eng(c_tot, 'F')}  -> place analogLib/cap c=\"{c_tot*1e15:.2f}f\" with lvsIgnore=TRUE!")
    if a.r_node:
        fp = 1.0 / (2.0 * math.pi * a.r_node * max(c_tot, 1e-18))
        line("parasitic RC pole 1/(2pi*R*Cpar)", eng(fp, "Hz"))
    if a.gm_drive:
        fgbw = a.gm_drive / (2.0 * math.pi * max(c_tot, 1e-18))
        line("unloaded gm/(2pi*Cpar) limit", eng(fgbw, "Hz"))


# ---------------------------------------------------------------- CLI

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("gmid", help="gm/ID <-> IC (EKV), W from ID")
    s.add_argument("--gm-id", type=num)
    s.add_argument("--ic", type=num)
    s.add_argument("--n", type=num, default=1.3, help="slope factor (1.2-1.5, default 1.3)")
    s.add_argument("--temp", type=num, default=27)
    s.add_argument("--ispec-sq", type=num, help="specific current per square W/L=1 [A]; see gmid_cheatsheet.md")
    s.add_argument("--id", type=num)
    s.add_argument("--l", type=num)
    s.set_defaults(fn=cmd_gmid)

    s = sub.add_parser("lut", help="look up a gm/ID CSV table")
    s.add_argument("--table", required=True)
    s.add_argument("--l", type=num, required=True, help="L exactly as in the table")
    s.add_argument("--gm-id", type=num, help="gm/ID to look up")
    s.add_argument("--vgs", type=num, help="look up by |VGS| instead (bias diode that must produce a given voltage)")
    s.add_argument("--vsb", type=num, default=0.0, help="source-to-bulk voltage |VSB| [V] for body-effect dVT shift")
    s.add_argument("--gamma-body", type=num, default=0.35, help="body-effect coefficient gamma [V^0.5] (default 0.35)")
    s.add_argument("--gm", type=num, help="required gm -> prints ID and W")
    s.add_argument("--id", type=num, help="drain current -> prints W")
    s.set_defaults(fn=cmd_lut)

    s = sub.add_parser("clock", help="frequency, duty cycle, edge times, period spread of a clock waveform (time,v CSV)")
    s.add_argument("csv")
    s.add_argument("--threshold", type=num, help="crossing level (default: middle of the swing)")
    s.add_argument("--t-start", type=num, help="ignore the record before this time (start-up)")
    s.add_argument("--vdd", type=num, help="supply, to report the swing as a fraction of it")
    s.set_defaults(fn=cmd_clock)

    s = sub.add_parser("ldo", help="LDO (PMOS pass, output capacitor): pass size, gate range, loop at light and heavy load")
    s.add_argument("--vin", type=num, required=True)
    s.add_argument("--vin-min", type=num, help="lowest input voltage (dropout and EA range are checked here)")
    s.add_argument("--vout", type=num, required=True)
    s.add_argument("--il-max", type=num, required=True)
    s.add_argument("--il-min", type=num, required=True, help="lightest load including the divider / bleed current")
    s.add_argument("--cout", type=num, required=True)
    s.add_argument("--esr", type=num, default=0.0)
    s.add_argument("--lut-pass", required=True, help="pass-device table as <file.csv>:<L>")
    s.add_argument("--gmid-pass", type=num, default=12, help="gm/ID of the pass device at IL,max (default 12)")
    s.add_argument("--a-ea-db", type=num, required=True, help="error-amplifier DC gain [dB]")
    s.add_argument("--gm-ea", type=num, required=True, help="error-amplifier gm (sets its output resistance A/gm)")
    s.add_argument("--beta", type=num, default=1.0, help="feedback factor R2/(R1+R2) (default 1)")
    s.add_argument("--rload", action="store_true", help="the load is a resistor VOUT/IL (default: a current)")
    s.add_argument("--cgd-ratio", type=num, default=0.25, help="Cgd of the pass device as a fraction of its Cgg (default 0.25)")
    s.set_defaults(fn=cmd_ldo)

    s = sub.add_parser("fc", help="folded-cascode OTA first-pass sizing from the PDK tables")
    s.add_argument("--gbw", type=num, required=True)
    s.add_argument("--cl", type=num, required=True)
    s.add_argument("--gbw-margin", type=num, default=1.2)
    s.add_argument("--lut-n", required=True, help="NMOS table (CSV of gmid_lut.py)")
    s.add_argument("--lut-p", required=True, help="PMOS table")
    s.add_argument("--input-type", choices=["n", "p"], default="n", help="type of the input pair (default n)")
    s.add_argument("--icas-ratio", type=num, default=1.0, help="cascode branch current / input device current (default 1)")
    for role, gid, text in (("in", 16, "input pair M1/M2"), ("tail", 14, "tail M0"), ("src", 12, "folding-side sources M3/M4"),
                            ("cas", 14, "folding cascodes M5/M6"), ("mcas", 14, "mirror cascodes M7/M8"),
                            ("mir", 12, "mirror M9/M10")):
        s.add_argument(f"--gmid-{role}", type=num, default=gid, help=f"gm/ID of the {text} (default {gid})")
        s.add_argument(f"--l-{role}", required=True, help=f"L of the {text}, exactly as in the table")
    s.add_argument("--vdd", type=num)
    s.add_argument("--vcm", type=num, help="input common-mode voltage")
    s.add_argument("--vout", type=num, help="output DC voltage (default: middle of the output range)")
    s.add_argument("--src-margin", type=num, default=0.1, help="|VDS| - Vdsat given to M3/M4 and M9/M10 (default 0.1 V)")
    s.add_argument("--cj-ratio", type=num, default=0.5, help="drain capacitance of M1 and M3 as a fraction of their Cgg (default 0.5)")
    s.add_argument("--temp", type=float, default=27.0)
    s.set_defaults(fn=cmd_fc)

    s = sub.add_parser("ota5t", help="5T OTA first-pass sizing")
    s.add_argument("--gbw", type=num, required=True)
    s.add_argument("--cl", type=num, required=True)
    s.add_argument("--gmid-in", type=num, default=15)
    s.add_argument("--gmid-load", type=num, default=8)
    s.add_argument("--gbw-margin", type=num, default=1.2, help="design GBW = target*margin (default 1.2)")
    s.add_argument("--gmgds-in", type=num)
    s.add_argument("--gmgds-load", type=num)
    s.add_argument("--vdd", type=num)
    s.add_argument("--ispec-n", type=num, help="NMOS Ispec per square (input pair assumed NMOS)")
    s.add_argument("--ispec-p", type=num)
    s.add_argument("--l-in", type=num)
    s.add_argument("--l-load", type=num)
    s.add_argument("--ft-load", type=num, help="fT of the load device at its gm/ID and L")
    s.add_argument("--lut-in", help="input-pair table as <file.csv>:<L>, e.g. nmos_lut.csv:0.18 -> W, A0, headroom")
    s.add_argument("--lut-load", help="mirror-load table as <file.csv>:<L>")
    s.add_argument("--lut-tail", help="tail-source table as <file.csv>:<L> (same type as the input pair)")
    s.add_argument("--gmid-tail", type=num, default=10)
    s.add_argument("--vcm", type=num, help="input common-mode voltage for the headroom check")
    s.add_argument("--input-type", choices=["n", "p"], default="n", help="type of the input pair (default n)")
    s.add_argument("--n", type=num, default=1.3)
    s.add_argument("--temp", type=num, default=27)
    s.set_defaults(fn=cmd_ota5t)

    s = sub.add_parser("miller", help="two-stage Miller OTA first-pass sizing")
    s.add_argument("--gbw", type=num, required=True)
    s.add_argument("--cl", type=num, required=True)
    s.add_argument("--sr", type=num, help="slew rate [V/s], e.g. 10e6 for 10 V/us")
    s.add_argument("--cc-ratio", type=num, default=0.22)
    s.add_argument("--gbw-margin", type=num, default=1.2)
    s.add_argument("--gmid-in", type=num, default=15)
    s.add_argument("--gmid-load", type=num, default=8)
    s.add_argument("--gmid-2nd", type=num, default=10)
    s.add_argument("--gmid-2nd-load", type=num, default=8)
    s.add_argument("--gmgds-in", type=num)
    s.add_argument("--gmgds-load", type=num)
    s.add_argument("--gmgds-2nd", type=num)
    s.add_argument("--gmgds-2nd-load", type=num)
    s.add_argument("--vdd", type=num)
    s.add_argument("--lut-in", help="input-pair table as <file.csv>:<L> -> W, A0, parasitic-aware PM, headroom")
    s.add_argument("--lut-load", help="first-stage mirror-load table as <file.csv>:<L>")
    s.add_argument("--lut-2nd", help="second-stage driver M6 table as <file.csv>:<L> (same type, L and gm/ID as the load)")
    s.add_argument("--lut-tail", help="table of tail M5 and output sink M7 as <file.csv>:<L> (same type as the input pair)")
    s.add_argument("--gmid-tail", type=num, default=10)
    s.add_argument("--vcm", type=num, help="input common-mode voltage for the headroom check")
    s.add_argument("--vout", type=num, help="output DC voltage (default: VCM, a unity-gain buffer)")
    s.add_argument("--input-type", choices=["n", "p"], default="n", help="type of the input pair (default n)")
    s.set_defaults(fn=cmd_miller)

    s = sub.add_parser("pm", help="phase/gain margin from loop-gain CSV")
    s.add_argument("csv")
    s.add_argument("--pm-min", type=num, default=60)
    s.set_defaults(fn=cmd_pm)

    s = sub.add_parser("noise", help="integrate a noise density CSV (columns freq,vn with vn in V/sqrt(Hz))")
    s.add_argument("csv")
    s.add_argument("--f1", type=num)
    s.add_argument("--f2", type=num)
    s.add_argument("--gain", type=num, help="divide output RMS by this gain")
    s.set_defaults(fn=cmd_noise)

    s = sub.add_parser("ktc", help="kT/C noise")
    s.add_argument("--c", type=num)
    s.add_argument("--vn", type=num)
    s.add_argument("--bits", type=num)
    s.add_argument("--vfs", type=num, help="full-scale range [V]")
    s.add_argument("--temp", type=num, default=27)
    s.set_defaults(fn=cmd_ktc)

    s = sub.add_parser("pelgrom", help="mismatch vs area")
    s.add_argument("--avt", type=num, required=True, help="mV*um from the PDK mismatch doc")
    s.add_argument("--w", type=num, help="um")
    s.add_argument("--l", type=num, help="um")
    s.add_argument("--sigma-mv", type=num)
    s.set_defaults(fn=cmd_pelgrom)

    s = sub.add_parser("tc", help="box-method TC")
    s.add_argument("--csv", help="columns temp,vref")
    s.add_argument("--vmax", type=num)
    s.add_argument("--vmin", type=num)
    s.add_argument("--vnom", type=num)
    s.add_argument("--tmin", type=num)
    s.add_argument("--tmax", type=num)
    s.set_defaults(fn=cmd_tc)

    s = sub.add_parser("jitter", help="phase noise to RMS jitter")
    s.add_argument("csv", help="columns freq,l_dbc")
    s.add_argument("--fc", type=num, required=True)
    s.add_argument("--f1", type=num)
    s.add_argument("--f2", type=num)
    s.set_defaults(fn=cmd_jitter)

    s = sub.add_parser("fom", help="figures of merit")
    s.add_argument("kind", choices=["ota", "walden", "schreier", "pll", "vco"])
    s.add_argument("--pn", type=float, help="vco: phase noise at --offset [dBc/Hz]")
    s.add_argument("--f0", type=num, help="vco: oscillation frequency [Hz]")
    s.add_argument("--offset", type=num, help="vco: offset frequency of --pn [Hz]")
    s.add_argument("--p", type=num, required=True, help="power [W]")
    s.add_argument("--gbw", type=num)
    s.add_argument("--cl", type=num)
    s.add_argument("--sr", type=num)
    s.add_argument("--enob", type=num)
    s.add_argument("--fs", type=num)
    s.add_argument("--sndr", type=num)
    s.add_argument("--bw", type=num)
    s.add_argument("--jitter", type=num)
    s.set_defaults(fn=cmd_fom)

    s = sub.add_parser("step", help="slew, rise time, overshoot, settling from a transient CSV")
    s.add_argument("csv", help="columns time,v")
    s.add_argument("--t-step", type=num, help="time of the input step (default: first sample)")
    s.add_argument("--t-end", type=num, help="ignore the record after this time (one edge of a pulse: a time before the next edge)")
    s.add_argument("--gbw", type=num, help="unity-gain frequency of the loop [Hz]: decides slewing vs linear settling")
    s.add_argument("--band", type=num, default=0.01, help="settling band as fraction of step (default 0.01 = 1%%)")
    s.add_argument("--band-abs", type=num, help="settling band in volts (overrides --band)")
    s.add_argument("--tail-frac", type=num, default=0.05, help="fraction of record averaged for final value")
    s.set_defaults(fn=cmd_step)

    s = sub.add_parser("dnl", help="DNL/INL/monotonicity of any code sweep (DAC, PI phase, gain steps)")
    s.add_argument("csv", help="columns code,value")
    s.add_argument("--wrap", type=num, help="period at which the value wraps (PI delay: clock period)")
    s.add_argument("--full-circle", action="store_true", help="codes cover exactly one period (LSB = period/codes)")
    s.add_argument("--increasing", action="store_true", help="with --wrap: value is known to increase with code")
    s.add_argument("--lsb", type=num, help="ideal LSB (default: endpoint fit)")
    s.add_argument("--unit", default="", help="unit for printing, e.g. s, V, A, dB")
    s.add_argument("--dnl-max", type=num, default=1.0)
    s.add_argument("--inl-max", type=num, default=1.0)
    s.set_defaults(fn=cmd_dnl)

    s = sub.add_parser("sh", help="track-and-hold budget: settling tau, switch R, kT/C, jitter, ENOB")
    s.add_argument("--bits", type=num, required=True)
    s.add_argument("--fs", type=num, help="sampling rate of this T/H [Hz]")
    s.add_argument("--track-frac", type=num, default=0.4, help="usable track time as a fraction of 1/fs (default 0.4)")
    s.add_argument("--t-track", type=num, help="usable track time [s] (overrides --fs)")
    s.add_argument("--cs", type=num, help="sampling capacitor per side [F]")
    s.add_argument("--vfs", type=num, help="full-scale peak-to-peak (differential if --differential) [V]")
    s.add_argument("--fin", type=num)
    s.add_argument("--jitter", type=num, help="rms aperture jitter [s]")
    s.add_argument("--differential", action="store_true")
    s.add_argument("--temp", type=num, default=27)
    s.set_defaults(fn=cmd_sh)

    s = sub.add_parser("dac", help="current-DAC unit matching: sigma, W*L, DNL, monotonicity, differential range")
    s.add_argument("--bits", type=num, required=True)
    s.add_argument("--thermo", type=num, default=0, help="number of MSBs implemented as thermometer units")
    s.add_argument("--inl", type=num, default=0.5, help="INL target in LSB at --nsigma")
    s.add_argument("--nsigma", type=num, default=3.0)
    s.add_argument("--gmid", type=num, default=6.0, help="gm/ID of the unit current source")
    s.add_argument("--avt", type=num, help="mV*um (pair definition) from the PDK")
    s.add_argument("--l", type=num, help="um")
    s.add_argument("--ilsb", type=num, help="LSB unit current [A]")
    s.add_argument("--r", type=num, help="load resistance per side [Ohm]")
    s.add_argument("--steered", action="store_true", help="all units always on, each steered to P or N (constant CM)")
    s.set_defaults(fn=cmd_dac)

    s = sub.add_parser("enob", help="ENOB from SINAD")
    s.add_argument("--sinad", type=num, required=True)
    s.set_defaults(fn=cmd_enob)

    s = sub.add_parser("nodal", help="exact small-signal nodal (G+sC)v=b AC solver: miller2, nmc, rnmc, tia")
    s.add_argument("--mode", choices=["miller2", "nmc", "rnmc", "tia"], default="miller2")
    s.add_argument("--gm1", type=num, default=0.0, help="stage-1 gm [S]")
    s.add_argument("--g1", type=num, default=0.0, help="stage-1 output conductance [S]")
    s.add_argument("--c1", type=num, default=0.0, help="stage-1 parasitic capacitance [F]")
    s.add_argument("--gm2", type=num, default=0.0, help="stage-2 gm [S]")
    s.add_argument("--g2", type=num, default=0.0, help="stage-2 output conductance [S]")
    s.add_argument("--c2", type=num, default=0.0, help="stage-2 parasitic capacitance [F]")
    s.add_argument("--gm3", type=num, default=0.0, help="stage-3 gm [S] (nmc/rnmc)")
    s.add_argument("--g3", type=num, default=0.0, help="stage-3 output conductance [S]")
    s.add_argument("--c3", type=num, default=0.0, help="stage-3 parasitic capacitance [F]")
    s.add_argument("--cc", type=num, default=1e-12, help="primary Miller cap Cc / Cc1 [F]")
    s.add_argument("--rz", type=num, default=0.0, help="series resistor on Cc / Cc1 [Ohm]")
    s.add_argument("--cc2", type=num, default=0.0, help="inner cap Cc2 [F] (nmc/rnmc)")
    s.add_argument("--rz2", type=num, default=0.0, help="series resistor on Cc2 [Ohm]")
    s.add_argument("--cl", type=num, default=0.0, help="load capacitance CL [F]")
    s.add_argument("--gm-buf", type=num, default=0.0, help="optional source-follower buffer gm [S]")
    s.add_argument("--cgs-buf", type=num, default=0.0, help="follower Cgs [F]")
    s.add_argument("--g-buf", type=num, default=0.0, help="follower output conductance [S]")
    s.add_argument("--cin", type=num, help="TIA total input capacitance (photodiode + pad + Cgs) [F]")
    s.add_argument("--rf", type=num, help="TIA feedback resistor [Ohm]")
    s.add_argument("--cf", type=num, help="TIA feedback cap [F] (default: Butterworth optimum)")
    s.add_argument("--gbw", type=num, help="TIA core op-amp GBW [Hz]")
    s.add_argument("--a0-db", type=num, default=60.0, help="TIA core op-amp DC gain [dB]")
    s.add_argument("--rout", type=num, default=200.0, help="TIA core op-amp open-loop Rout [Ohm]")
    s.add_argument("--vn-oa", type=num, help="TIA op-amp input voltage noise density [V/sqrt(Hz)]")
    s.set_defaults(fn=cmd_nodal)

    s = sub.add_parser("dcpath", help="stack headroom, low-VDD slack, cascode interface window & VGS balance check")
    s.add_argument("--vdd", type=num, required=True)
    s.add_argument("--vss", type=num, default=0.0)
    s.add_argument("--vdd-min", type=num, help="minimum supply corner [V]")
    s.add_argument("--stack", help='comma list of role:vdsat, e.g. "P_load:0.12,N_cas:0.10,N_in:0.12,N_tail:0.11"')
    s.add_argument("--swing", type=num, default=0.0, help="required single-side output swing [V]")
    s.add_argument("--margin", type=num, default=0.05, help="Vds - Vdsat safety margin per device [V] (default 0.05)")
    s.add_argument("--n-floor", type=num, help="min NMOS cascode output voltage above VSS [V]")
    s.add_argument("--p-ceil", type=num, help="min PMOS cascode voltage drop below VDD [V]")
    s.add_argument("--v-pin", type=num, help="stage-2 input DC voltage pinning stage-1 output [V]")
    s.add_argument("--vgs-mirror", type=num, help="stage-1 mirror diode |VGS| [V]")
    s.add_argument("--vgs-stage2", type=num, help="stage-2 input |VGS| [V] (mismatch causes systematic offset)")
    s.set_defaults(fn=cmd_dcpath)

    s = sub.add_parser("vco", help="LC VCO (class-B, class-C, class-F with an optional 2*f0 CM resonance, series-resonant; "
                                   "multi-core) and Ring VCO sizing, PN and bank overlap")
    s.add_argument("--mode", choices=["lc", "ring"], default="lc")
    s.add_argument("--topology", choices=["nmos", "cmos"], default="cmos", help="LC cross-coupled topology")
    s.add_argument("--class-mode", choices=["b", "c", "f3", "f23", "series"], default="b",
                   help="harmonic/current-shaping mode: b = class-B, c = class-C, f3 = class-F (3*f0 DM peak), "
                        "f23 = class-F plus a 2*f0 common-mode resonance, series = series-resonant tank")
    s.add_argument("--cm-corner-div", type=num, default=8.0,
                   help="f23 only: assumed factor by which the 2*f0 CM resonance lowers the --f-corner 1/f^3 corner "
                        "(model assumption, default 8; set it from your own pss/pnoise)")
    s.add_argument("--cores", type=int, default=1, help="coupled identical VCO cores (1, 2, 4, 8 -> -10*log10(N) dB PN)")
    s.add_argument("--area-mm2", type=num, help="oscillator core area [mm^2] for FoM_A")
    s.add_argument("--l", type=num, help="tank differential inductance [H]")
    s.add_argument("--c", type=num, help="tank differential capacitance [F]")
    s.add_argument("--f0", type=num, help="target oscillation frequency [Hz]")
    s.add_argument("--ql", type=num, default=12.0, help="inductor Q at f0")
    s.add_argument("--qc", type=num, default=40.0, help="capacitor bank/varactor Q at f0")
    s.add_argument("--startup", type=num, default=2.5, help="small-signal startup loop-gain factor (default 2.5)")
    s.add_argument("--ibias", type=num, help="core/per-stage bias current [A]")
    s.add_argument("--gmid", type=num, default=12.0, help="cross-coupled transistor gm/ID [1/V]")
    s.add_argument("--vdd", type=num, help="core supply [V]")
    s.add_argument("--gamma", type=num, default=1.0, help="MOS thermal noise factor gamma")
    s.add_argument("--f-corner", type=num, default=0.0, help="1/f^3 phase-noise corner [Hz]")
    s.add_argument("--offset", type=num, help="phase-noise offset frequency df [Hz]")
    s.add_argument("--bank-bits", type=int, help="switched-cap bank bit count")
    s.add_argument("--f-range", type=num, help="fractional total tuning range (fmax-fmin)/f0, e.g. 0.25")
    s.add_argument("--overlap", type=num, default=1.6, help="band overlap safety ratio (default 1.6)")
    s.add_argument("--stages", type=num, help="ring VCO number of stages")
    s.add_argument("--cl", type=num, help="ring VCO load capacitance per stage [F]")
    s.add_argument("--vswing", type=num, help="ring VCO single-ended swing [V]")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_vco)

    s = sub.add_parser("sar", help="SAR / Nyquist ADC noise, CDAC matching, ref settling and jitter budget")
    s.add_argument("--bits", type=num, required=True)
    s.add_argument("--fs", type=num, required=True, help="sampling rate [Hz]")
    s.add_argument("--vfs", type=num, required=True, help="full-scale range [V] (diff pk-pk if --differential)")
    s.add_argument("--differential", action="store_true")
    s.add_argument("--snr-loss-db", type=num, default=1.0, help="allowed SNR degradation below quantization limit [dB]")
    s.add_argument("--track-frac", type=num, default=0.25, help="fraction of 1/fs spent tracking (rest is bit cycling)")
    s.add_argument("--redundancy-cycles", type=num, default=0.0, help="extra redundant SAR bit cycles")
    s.add_argument("--thermo-bits", type=num, default=0.0, help="MSB thermometer bits in CDAC")
    s.add_argument("--dnl-lsb", type=num, default=0.5, help="target max DNL [LSB]")
    s.add_argument("--nsigma", type=num, default=3.0)
    s.add_argument("--kc-mismatch", type=num, help="MOM/MIM pair mismatch constant sigma(dC/C)*sqrt(C[fF])")
    s.add_argument("--fin", type=num, help="input tone frequency for aperture jitter (default fs/2)")
    s.add_argument("--power", type=num, help="estimated ADC power [W] for Walden/Schreier FoM")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_sar)

    s = sub.add_parser("rfc", help="Recycling Folded Cascode & Monticelli Class-AB OTA calculator")
    s.add_argument("--gbw", type=num, required=True)
    s.add_argument("--cl", type=num, required=True)
    s.add_argument("--k", type=num, default=3.0, help="recycling mirror current ratio K (default 3 -> 2x Gm, 3x SR)")
    s.add_argument("--gbw-margin", type=num, default=1.2)
    s.add_argument("--gmid-in", type=num, default=16.0)
    s.add_argument("--gmid-mir", type=num, default=10.0)
    s.add_argument("--gmid-load", type=num, default=8.0)
    s.add_argument("--ft-mir", type=num, default=8e9, help="fT of recycling mirror M3/M4 at chosen L and gm/ID [Hz]")
    s.add_argument("--gamma", type=num, default=1.0)
    s.add_argument("--iq-ab", type=num, help="optional Monticelli Class-AB output quiescent current [A]")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_rfc)

    s = sub.add_parser("fia", help="Dynamic amplifiers: Floating Inverter Amplifier (FIA) & Ringamp dead-zone stability")
    s.add_argument("--mode", choices=["fia", "ringamp"], default="fia")
    s.add_argument("--cres", type=num, help="FIA floating reservoir capacitor [F]")
    s.add_argument("--cx", type=num, help="FIA integration load capacitor per side [F]")
    s.add_argument("--dvs", type=num, default=0.20, help="FIA reservoir voltage discharge swing [V] (default 0.20)")
    s.add_argument("--gmid-eff", type=num, default=40.0, help="FIA CMOS reuse average Gm/ID [1/V] (default 40)")
    s.add_argument("--vdd", type=num, default=1.0)
    s.add_argument("--vth", type=num, default=0.4)
    s.add_argument("--n-sub", type=num, default=1.3)
    s.add_argument("--fs", type=num, default=10e6, help="comparison / sampling frequency [Hz]")
    s.add_argument("--cl", type=num, help="Ringamp output load capacitance [F]")
    s.add_argument("--iramp", type=num, help="Ringamp initial slew current [A]")
    s.add_argument("--td", type=num, help="Ringamp stage-1+2 decision delay [s]")
    s.add_argument("--a1", type=num, help="Ringamp stage-1 inverter small-signal gain magnitude")
    s.add_argument("--a2", type=num, help="Ringamp stage-2 inverter gain magnitude")
    s.add_argument("--vdz", type=num, default=0.15, help="Ringamp embedded dead-zone voltage [V]")
    s.add_argument("--beta", type=num, default=0.5, help="feedback factor beta")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_fia)

    s = sub.add_parser("ccia", help="Capacitively-Coupled / Chopper IA (CCIA & Neural AFE): Zin, ripple, RRL, NEF/PEF")
    s.add_argument("--cin", type=num, required=True, help="input coupling capacitor per side [F]")
    s.add_argument("--cfb", type=num, required=True, help="feedback capacitor per side [F]")
    s.add_argument("--cp", type=num, default=0.2e-12, help="OTA input gate + parasitic cap [F]")
    s.add_argument("--vn-gm1", type=num, required=True, help="core Gm1 thermal input voltage noise density [V/sqrt(Hz)]")
    s.add_argument("--bw", type=num, required=True, help="signal -3 dB bandwidth [Hz]")
    s.add_argument("--fchop", type=num, default=0.0, help="chopping frequency [Hz] (0 for an unchopped capacitive-feedback neural amp)")
    s.add_argument("--vos", type=num, default=2e-3, help="core Gm1 input offset [V] causing chopper ripple")
    s.add_argument("--gm1", type=num, default=20e-6, help="core Gm1 transconductance [S]")
    s.add_argument("--cm", type=num, default=5e-12, help="Miller integration capacitor [F]")
    s.add_argument("--ripple-max", type=num, help="max allowed output chopper ripple [V]")
    s.add_argument("--rpseudo", type=num, help="pseudoresistor / feedback DC resistance [Ohm]")
    s.add_argument("--itot", type=num, help="total amplifier supply current [A] -> computes NEF & PEF")
    s.add_argument("--vdd", type=num, default=1.0)
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_ccia)

    s = sub.add_parser("lna", help="RF LNA: inductively-degenerated cascode (Ls/Lg match, NF) & noise-canceling CG-CS")
    s.add_argument("--mode", choices=["ind-cs", "nc-cg"], default="ind-cs")
    s.add_argument("--f0", type=num, required=True, help="RF center frequency [Hz]")
    s.add_argument("--z0", type=num, default=50.0)
    s.add_argument("--gm", type=num, help="ind-cs input FET gm [S]")
    s.add_argument("--cgs", type=num, help="ind-cs input FET total Cgs (incl. pad/extra C) [F]")
    s.add_argument("--rg", type=num, default=2.0, help="effective gate resistance Rg [Ohm]")
    s.add_argument("--rl", type=num, help="load resistance R_p / R_L [Ohm]")
    s.add_argument("--gamma", type=num, default=1.2)
    s.set_defaults(fn=cmd_lna)

    s = sub.add_parser("ftlimit", help="PDK fT/fmax speed-power frontier: peak fT*(gm/ID), g3=0 HD3 null, self-loading wall & multipliers")
    s.add_argument("--table", help="PDK gm/ID LUT CSV")
    s.add_argument("--l", type=num, help="channel length in LUT")
    s.add_argument("--ft", type=num, help="explicit device fT [Hz] if no LUT")
    s.add_argument("--gmid", type=num, help="operating gm/ID [1/V]")
    s.add_argument("--cdd-ratio", type=num, default=0.55, help="drain self-capacitance Cdd / Cgg ratio (default 0.55)")
    s.add_argument("--f-target", type=num, help="target GBW, clock or Nyquist frequency [Hz]")
    s.add_argument("--cl", type=num, help="external load capacitance [F]")
    s.add_argument("--vdd", type=num, default=1.0, help="supply [V] (default 1.0)")
    s.set_defaults(fn=cmd_ftlimit)

    s = sub.add_parser("feedback", help="bilateral asymptotic-gain model (A_inf, L, rho, Zin/Zout) & reverse noise budget")
    s.add_argument("--mode", choices=["tia", "inv"], default="tia")
    s.add_argument("--gm", type=num, required=True, help="core forward transconductance gm [S]")
    s.add_argument("--ro", type=num, default=5e3, help="core open-loop output resistance ro [Ohm]")
    s.add_argument("--rf", type=num, required=True, help="shunt feedback resistor R_F [Ohm]")
    s.add_argument("--cf", type=num, default=0.0, help="shunt feedback capacitor C_F [F]")
    s.add_argument("--cin", type=num, default=100e-15, help="input shunt capacitance C_in [F]")
    s.add_argument("--cl", type=num, default=50e-15, help="output load capacitance C_L [F]")
    s.add_argument("--rs", type=num, help="source resistance R_S [Ohm] (required for --mode inv)")
    s.add_argument("--in-rms-max", type=num, help="target max input-referred RMS noise current [A] (reverse budget)")
    s.add_argument("--bw", type=num, help="noise integration bandwidth [Hz]")
    s.add_argument("--rf-noise-share", type=num, default=0.45, help="fraction of noise variance allocated to R_F (default 0.45)")
    s.add_argument("--gamma", type=num, default=1.1)
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_feedback)

    s = sub.add_parser("adcdiag", help="4-param sine fit, Polar static-vs-dynamic distortion split & bit calibration")
    s.add_argument("csv", help="CSV with output samples (time,v / code) or raw bit columns")
    s.add_argument("--fs", type=num, help="sampling rate [Hz] if no time column")
    s.add_argument("--fin", type=num, help="optional initial input tone estimate [Hz]")
    s.add_argument("--col", help="value column name")
    s.add_argument("--bit-cols", help="comma-separated MSB..LSB column names for foreground bit-weight calibration")
    s.set_defaults(fn=cmd_adcdiag)

    s = sub.add_parser("dsm", help="Schreier Delta-Sigma NTF synthesizer (OBG Lee limit, opt zeros, SQNR) & CT-DSM ELD/jitter")
    s.add_argument("--order", type=int, default=3, choices=[1, 2, 3, 4, 5])
    s.add_argument("--osr", type=num, default=64.0)
    s.add_argument("--bits", type=int, default=1, help="internal quantizer bits (1..6)")
    s.add_argument("--bw", type=num, required=True, help="signal bandwidth [Hz]")
    s.add_argument("--vfs", type=num, default=1.0, help="full-scale reference range [V]")
    s.add_argument("--h-inf", type=num, default=1.5, help="Lee out-of-band NTF gain limit ||H||_inf (default 1.5)")
    s.add_argument("--opt-zeros", action="store_true", help="place optimal Chebyshev in-band NTF zeros")
    s.add_argument("--sndr-target", type=num, help="target SNDR [dB] for thermal Cs / R_in sizing")
    s.add_argument("--ct", action="store_true", help="Continuous-Time DSM mode (R_in, ELD tap k0, NRZ jitter SNR)")
    s.add_argument("--eld-ui", type=num, default=0.5, help="CT-DSM excess loop delay in clock periods (default 0.5)")
    s.add_argument("--jitter", type=num, help="CT-DSM DAC clock RMS jitter [s]")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_dsm)

    s = sub.add_parser("rf", help="Wideband .s2p Rollett K & Edwards-Sinsky mu>1 stability audit + Cripps PA/balun synthesis")
    s.add_argument("--s2p", help="2-port Touchstone .s2p file to audit across all frequencies")
    s.add_argument("--pa", action="store_true", help="run Cripps PA load-line & matching synthesis")
    s.add_argument("--class-mode", choices=["a", "ab", "e", "f"], default="ab")
    s.add_argument("--differential", action="store_true")
    s.add_argument("--vdd", type=num)
    s.add_argument("--vknee", type=num, default=0.15)
    s.add_argument("--pout-dbm", type=num)
    s.add_argument("--f0", type=num)
    s.add_argument("--z0", type=num, default=50.0)
    s.add_argument("--k-xfmr", type=num, default=0.72, help="on-chip transformer coupling factor k (default 0.72)")
    s.set_defaults(fn=cmd_rf)

    s = sub.add_parser("buckcomp", help="DC-DC Buck Type-III (voltage-mode) & Type-II + slope-comp (current-mode) synthesis")
    s.add_argument("--mode", choices=["voltage", "current"], default="voltage")
    s.add_argument("--vin", type=num, required=True)
    s.add_argument("--vout", type=num, required=True)
    s.add_argument("--vref", type=num, default=0.6)
    s.add_argument("--fsw", type=num, required=True)
    s.add_argument("--fc", type=num, help="target loop crossover [Hz] (default 0.12*fsw)")
    s.add_argument("--l", type=num, required=True, help="power inductor L [H]")
    s.add_argument("--cout", type=num, required=True, help="output capacitor Cout [F]")
    s.add_argument("--esr", type=num, default=10e-3, help="Cout ESR [Ohm]")
    s.add_argument("--r1", type=num, default=50e3, help="top feedback divider resistor R1 [Ohm]")
    s.add_argument("--vramp", type=num, default=1.0, help="PWM sawtooth ramp amplitude [V] (voltage-mode)")
    s.add_argument("--rsense", type=num, default=0.05, help="current-sense gain [V/A] (current-mode)")
    s.add_argument("--gm-ea", type=num, default=200e-6, help="error-amp Gm [S] (current-mode)")
    s.set_defaults(fn=cmd_buckcomp)

    s = sub.add_parser("parcap", help="Physics-based pre-layout node parasitic C-to-ground estimator (single node or full --netlist)")
    s.add_argument("--netlist", help="Spectre input.scs to generate a full per-subcircuit, per-node lvsIgnore=t C_par schedule")
    s.add_argument("--subckt", help="optional substring filter on subckt name when using --netlist")
    s.add_argument("--w-sum", type=num, help="sum of connected transistor widths on a single node [m], e.g. 12u")
    s.add_argument("--n-terms", type=int, default=3, help="number of connected device/subckt terminals on this node")
    s.add_argument("--process", choices=["legacy", "planar", "finfet"], default="planar")
    s.add_argument("--node-class", choices=["local", "diffpair", "interstage", "clock", "topbus"], default="interstage")
    s.add_argument("--wire-um", type=float, help="override Manhattan routing wire length [um]")
    s.add_argument("--mom-c", type=num, default=0.0, help="2-terminal MOM/MIM cap attached to node [F] (adds ~2.5%% fringe to sub)")
    s.add_argument("--res-area-um2", type=float, default=0.0, help="connected resistor W*L area [um^2]")
    s.add_argument("--r-node", type=num, help="optional node impedance [Ohm] to report parasitic RC pole")
    s.add_argument("--gm-drive", type=num, help="optional driving gm [S] to report gm/(2*pi*C_par)")
    s.set_defaults(fn=cmd_parcap)

    a = p.parse_args(argv)
    try:
        a.fn(a)
    except ValueError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
