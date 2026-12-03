#!/usr/bin/env python3
"""SerDes / high-speed link calculator. Standard library only (uses analog_calc.py helpers).

Subcommands (run `python serdes_calc.py <cmd> -h`):
  ber      Q <-> BER, or BER from eye height, noise sigma and residual offset (NRZ / PAM4)
  tj       total jitter at a BER from RJ (rms, RSS) and DJ (pp, linear sum): TJ = DJ + 2*Q*RJ
  eye      worst-case (peak-distortion) eye from pulse-response cursors, with TX FFE and ideal DFE taps
  ctle     source-degenerated CTLE: design R/C from peaking target, or evaluate given gm, RS, CS, RD, CL
  tcoil    bridged T-coil values for a pad/ESD capacitance; bandwidth and return loss without it
  txdrv    TX driver swing/current (SST or CML), FFE boost, slices per tap, pad bandwidth
  pll      charge-pump PLL: design R, C1, C2 for bandwidth and phase margin, or evaluate a loop
  cdr      digital bang-bang CDR: bandwidth, damping, phase margin, dither, ppm tracking from Kp, Ki
  lin      static linearity from a DC transfer CSV: gain, 1 dB compression, HD3/THD at an amplitude
  rlm      PAM4 level separation mismatch ratio from the four levels
  sevref   single-ended link levels and optimum Vref (POD / ground / center-tap termination)
  s4p      Touchstone (.s2p/.s4p) channel audit: passivity, reciprocity, explicit port-pair mixed-mode Sdd21/Sdd11/Scd21, CTLE cascade
  mmse     optimal MMSE FFE + DFE + (1+alpha*D) duobinary / MLSD equalizer solver (112G/224G PAM4 noise enhancement & BER)
  tiadc    time-interleaved ADC-DSP receiver budget: quantization, thermal, clock RJ, TI skew/gain/offset spurs & bottleneck
  sspll    Sub-Sampling PLL vs Divider PLL jitter, sampled kT/C floor, clock-chain JTF peaking & QEC EOJ
  fracpll  DTC-based fractional-N PLL (DTC range, quantization and calibration residue, range reduction), reference buffer,
           double-edge or reference sampling & cascaded PLL spur/jitter
  ilcm     MDLL / sub-harmonic injection-locked clock multiplier (ILCM) spur vs FTL offset, false-lock-free DLL & PSIJ spine
  cdrpi    PAM4 CDR with a low-latency proportional path and an optional jitter-attenuating retimer (JTOL & JTRAN peaking)
           + CML / CMOS / integrating phase interpolator
"""
from __future__ import annotations

import argparse
import cmath
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analog_calc import column, eng, line, num, read_csv  # noqa: E402


def floats(text: str) -> list[float]:
    return [num(x) for x in str(text).replace(";", ",").split(",") if x.strip()]


def qfunc(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2))


def q_for_ber(ber: float, factor: float = 1.0) -> float:
    lo, hi = 0.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if factor * qfunc(mid) > ber:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def db(x: float) -> float:
    return 20 * math.log10(abs(x)) if x else -math.inf


# ---------------------------------------------------------------- ber / tj

def ber_from_q(q: float, pam: int) -> float:
    # NRZ: Q(q). PAM-M with Gray coding: BER ~ 2(1-1/M)/log2(M) * Q(q), q = half sub-eye / sigma
    factor = 1.0 if pam == 2 else 2 * (1 - 1 / pam) / math.log2(pam)
    return factor * qfunc(q)


def cmd_ber(a):
    factor = 1.0 if a.pam == 2 else 2 * (1 - 1 / a.pam) / math.log2(a.pam)
    print(f"BER <-> Q (PAM{a.pam}): BER = {factor:g} * 0.5*erfc(Q/sqrt(2)); Q = (eye_height/2 - offset)/sigma")
    if a.eye_h is not None:
        if not a.sigma:
            sys.exit("give --sigma with --eye-h")
        half = a.eye_h / 2 - a.offset
        q = half / a.sigma
        line("inner eye height (per eye)", eng(a.eye_h, "V"))
        line("half eye - residual offset", eng(half, "V"))
        line("noise sigma (rms)", eng(a.sigma, "V"))
        line("Q", f"{q:.2f}")
        line("BER", f"{ber_from_q(q, a.pam):.3e}" if q > 0 else "0.5 (eye closed)")
        if a.ber:
            qn = q_for_ber(a.ber, factor)
            need = 2 * (qn * a.sigma + a.offset)
            line(f"eye height needed for {a.ber:g}", f"{eng(need, 'V')}  (margin {eng(a.eye_h - need, 'V')})")
    elif a.q is not None:
        line("Q", f"{a.q:.3f}")
        line("BER", f"{ber_from_q(a.q, a.pam):.3e}")
    elif a.ber:
        qn = q_for_ber(a.ber, factor)
        line("target BER", f"{a.ber:g}")
        line("Q needed", f"{qn:.3f}  (SNR = {db(qn):.1f} dB as half-eye/sigma)")
        line("error-free bits for 95% confidence", f"{3 / a.ber:.2e}  (transient simulation cannot reach this: extrapolate from sigma)")
    else:
        sys.exit("give --eye-h/--sigma, or --q, or --ber")


def cmd_tj(a):
    rj = math.sqrt(sum(x * x for x in floats(a.rj))) if a.rj else 0.0
    dj = sum(floats(a.dj)) if a.dj else 0.0
    q = q_for_ber(a.ber)
    tj = dj + 2 * q * rj
    print("Total jitter (dual-Dirac): TJ(BER) = DJ_pp + 2*Q(BER)*RJ_rms; RJ sources add as RSS, DJ sources add linearly")
    line("RJ rms (RSS)", eng(rj, "s"))
    line("DJ pp (sum)", eng(dj, "s"))
    line(f"2*Q at BER {a.ber:g}", f"{2 * q:.2f}")
    line("TJ pp", eng(tj, "s"))
    if a.ui:
        line("UI", eng(a.ui, "s"))
        line("TJ", f"{tj / a.ui:.3f} UI")
        line("horizontal eye opening", f"{1 - tj / a.ui:.3f} UI ({eng(a.ui - tj, 's')})" if tj < a.ui else "CLOSED")


# ---------------------------------------------------------------- eye (peak distortion)

def convolve(x, h):
    out = [0.0] * (len(x) + len(h) - 1)
    for i, xv in enumerate(x):
        for j, hv in enumerate(h):
            out[i + j] += xv * hv
    return out


def cmd_eye(a):
    cur = floats(a.cursors)
    main = a.main if a.main is not None else max(range(len(cur)), key=lambda i: abs(cur[i]))
    print("Peak-distortion (worst-case) eye from pulse-response cursors sampled 1 UI apart")
    line("cursors (channel+RX)", ", ".join(f"{c:.4g}" for c in cur) + f"   main index {main}")
    if a.ffe:
        taps = floats(a.ffe)
        tmain = a.ffe_main if a.ffe_main is not None else max(range(len(taps)), key=lambda i: abs(taps[i]))
        norm = sum(abs(t) for t in taps)
        line("TX FFE taps", ", ".join(f"{t:.4g}" for t in taps) + f"   sum|c| = {norm:.3g}, main index {tmain}")
        if abs(norm - 1) > 0.02:
            print("  NOTE: sum|c| != 1. A real driver has fixed peak swing: normalize taps so sum|c| = 1.")
        line("FFE low-freq level / boost", f"{abs(sum(taps)) / norm:.3f} of peak / {db(norm / abs(sum(taps))) if sum(taps) else math.inf:.2f} dB")
        cur = convolve(cur, taps)
        main += tmain
        line("cursors after FFE", ", ".join(f"{c:.4g}" for c in cur))
    h0 = abs(cur[main])
    pre = [cur[i] for i in range(main)]
    post = [cur[i] for i in range(main + 1, len(cur))]
    dfe_taps = post[: a.dfe]
    resid_post = []
    for k, v in enumerate(post):
        if k < a.dfe:
            lim = a.dfe_max * h0 if a.dfe_max is not None else None
            if lim is not None and abs(v) > lim:
                resid_post.append(abs(v) - lim)
                print(f"  WARNING: tap h{k + 1} = {v:.4g} exceeds DFE range {lim:.4g}; residual left.")
            else:
                resid_post.append(0.0)
        else:
            resid_post.append(abs(v))
    isi_pre = sum(abs(v) for v in pre)
    isi_post = sum(resid_post)
    line("main cursor h0", f"{h0:.4g}")
    line("pre-cursor ISI sum", f"{isi_pre:.4g}  (DFE cannot remove it: use TX FFE pre-tap or CTLE)")
    if a.dfe:
        line(f"DFE taps h1..h{a.dfe}", ", ".join(f"{v:.4g}" for v in dfe_taps) + "   (h_k/h0: " + ", ".join(f"{v / h0:.2f}" for v in dfe_taps) + ")")
        if dfe_taps and abs(dfe_taps[0]) / h0 > 0.7:
            print("  NOTE: h1/h0 > 0.7 -> heavy reliance on DFE (error propagation, tight h1 timing): add CTLE/FFE boost.")
    line("residual post-cursor ISI sum", f"{isi_post:.4g}")
    levels = a.pam - 1
    half = h0 / levels - (isi_pre + isi_post)
    line(f"half eye height (PAM{a.pam})", f"{half:.4g}   = h0/{levels} - sum|ISI|")
    if half <= 0:
        print("  EYE CLOSED in the worst case -> more equalization needed.")
        return
    line("inner eye height", f"{2 * half:.4g}  ({100 * half * levels / h0:.1f} % of ideal)")
    if a.sigma:
        q = (half - a.offset) / a.sigma
        line("Q = (half eye - offset)/sigma", f"{q:.2f}")
        b = ber_from_q(q, a.pam)
        line("BER (worst-case ISI, Gaussian noise)", f"{b:.3e}" if b > 0 else "< 1e-300")
        print("  Peak distortion is pessimistic for long channels; a statistical eye gives a lower BER. Use this as the safe bound.")


# ---------------------------------------------------------------- CTLE

def ctle_h(f, gm, rs, cs, rd, cl, gds=0.0, ctail=0.0):
    s = 2j * math.pi * f
    # Differential half-circuit source impedance Z_s = (RS/2) || (1/(s*2*CS)) || (1/(s*ctail))
    y_s = (2.0 / rs if rs > 0 else 1e12) + s * (2.0 * cs + ctail)
    z_s = 1.0 / y_s
    # Finite short-channel r_o = 1/gds shunts RD and source degeneration: Gm_eff = gm / (1 + (gm + gds)*Z_s + gds*RD)
    # Small-signal KCL of the CS stage with source impedance Z_s, load Z_L = RD / (1 + s*RD*CL), and drain-source gds:
    z_l = rd / (1.0 + s * rd * cl)
    return (gm * z_l) / (1.0 + gm * z_s + gds * (z_s + z_l))


def ctle_report(gm, rs, cs, rd, cl, fnyq, gmid, vdd, gmgds=0.0, cdd=0.0, ctail=0.0):
    cl_tot = cl + cdd
    gds = (gm / gmgds) if gmgds and gmgds > 0 else 0.0
    dc = abs(ctle_h(1.0, gm, rs, cs, rd, cl_tot, gds=gds, ctail=ctail))
    pk_ideal = 1 + gm * rs / 2
    fz = 1 / (2 * math.pi * rs * cs)
    fp1 = pk_ideal * fz
    fp2 = 1 / (2 * math.pi * rd * cl_tot)
    line("gm, RS, CS", f"{eng(gm, 'S')}, {eng(rs, 'Ohm')}, {eng(cs, 'F')}  (RS, CS = total values between the two sources)")
    par_note = f"  [incl. Cdd={eng(cdd, 'F')}, gm/gds={gmgds:g}, Ctail={eng(ctail, 'F')}]" if (cdd or gmgds or ctail) else ""
    line("RD (per side), CL_tot", f"{eng(rd, 'Ohm')}, {eng(cl_tot, 'F')}{par_note}")
    line("DC gain (incl. finite gds)" if gds else "DC gain = gm*RD/(1+gm*RS/2)", f"{dc:.3f} V/V = {db(dc):.2f} dB")
    line("ideal peaking = 1+gm*RS/2", f"{pk_ideal:.3f} = {db(pk_ideal):.2f} dB")
    line("zero fz = 1/(2pi*RS*CS)", eng(fz, "Hz"))
    line("pole fp1 = fz*(1+gm*RS/2)", eng(fp1, "Hz"))
    line("pole fp2 = 1/(2pi*RD*CL)", eng(fp2, "Hz"))
    fs = [fz / 100 * (10 ** (i / 200)) for i in range(0, 1401)]
    mags = [abs(ctle_h(f, gm, rs, cs, rd, cl_tot, gds=gds, ctail=ctail)) for f in fs]
    k = max(range(len(fs)), key=lambda i: mags[i])
    line("actual peak", f"{db(mags[k]):.2f} dB at {eng(fs[k], 'Hz')}  -> peaking {db(mags[k] / dc):.2f} dB (less than ideal because of fp2)")
    if fnyq:
        g = abs(ctle_h(fnyq, gm, rs, cs, rd, cl_tot, gds=gds, ctail=ctail))
        line("gain at Nyquist", f"{db(g):.2f} dB at {eng(fnyq, 'Hz')}  -> boost vs DC {db(g / dc):.2f} dB")
        if fp2 < fnyq:
            print("  WARNING: fp2 < Nyquist: the load pole eats the boost. Lower RD or CL (or add inductive peaking / negative-C).")
    i_d = gm / gmid
    line(f"ID per side at gm/ID={gmid:g}", f"{eng(i_d, 'A')}  (total {eng(2 * i_d, 'A')})")
    line("DC drop ID*RD", f"{eng(i_d * rd, 'V')}" + (f"  -> output CM = {vdd - i_d * rd:.3f} V" if vdd else ""))
    line("max linear diff output ~ 2*ID*RD", eng(2 * i_d * rd, "V") + " pk (hard limit; keep signal peak < 50 % of this)")


def cmd_ctle(a):
    cl_eff = (a.cl or 0.0) + a.cdd
    if a.design:
        for req in ("fnyq", "peaking_db", "cl"):
            if getattr(a, req) is None:
                sys.exit("design mode needs --fnyq --peaking-db --cl (optional --dc-gain-db, --fp2-ratio, --fp1-ratio)")
        p = 10 ** (a.peaking_db / 20)
        fp2 = a.fp2_ratio * a.fnyq
        rd = 1 / (2 * math.pi * fp2 * cl_eff)
        gm = 10 ** (a.dc_gain_db / 20) * p / rd
        rs = 2 * (p - 1) / gm
        fp1 = a.fp1_ratio * a.fnyq
        cs = 1 / (2 * math.pi * (fp1 / p) * rs)
        print(f"CTLE design: ideal peaking {a.peaking_db:g} dB, DC gain {a.dc_gain_db:g} dB, fp1 = {a.fp1_ratio:g}*fnyq, fp2 = {a.fp2_ratio:g}*fnyq")
    else:
        for req in ("gm", "rs", "cs", "rd", "cl"):
            if getattr(a, req) is None:
                sys.exit("evaluate mode needs --gm --rs --cs --rd --cl (or use --design)")
        gm, rs, cs, rd = a.gm, a.rs, a.cs, a.rd
        print("CTLE evaluation: H(s) = gm*RD*(1+s*RS*CS) / ((1+s*RS*CS+gm*RS/2)*(1+s*RD*CL))")
    ctle_report(gm, rs, cs, rd, a.cl, a.fnyq, a.gmid, a.vdd, gmgds=a.gmgds, cdd=a.cdd, ctail=a.ctail)


# ---------------------------------------------------------------- T-coil

def cmd_tcoil(a):
    c, r, z = a.c, a.r, a.zeta
    lhalf = c * r * r / 4 * (1 + 1 / (4 * z * z))
    k = (4 * z * z - 1) / (4 * z * z + 1)
    cb = c / (16 * z * z)
    wn = 4 * z / (r * c)
    # -3 dB frequency of wn^2/(s^2+2*z*wn*s+wn^2)
    u = math.sqrt((1 - 2 * z * z) + math.sqrt((1 - 2 * z * z) ** 2 + 1))
    f_node = u * wn / (2 * math.pi)
    f_plain = 1 / (2 * math.pi * (r / 2) * c)
    print("Bridged T-coil for a pad/ESD capacitance C at the center tap, termination R at the far end")
    line("C, R, zeta", f"{eng(c, 'F')}, {r:g} Ohm, {z:g}  (0.866 = flat group delay, 0.707 = max flat magnitude)")
    line("L1 = L2 = (C*R^2/4)(1+1/(4z^2))", eng(lhalf, "H"))
    line("coupling k = (4z^2-1)/(4z^2+1)", f"{k:.3f}  (mutual M = {eng(k * lhalf, 'H')})")
    line("bridge capacitor CB = C/(16z^2)", eng(cb, "F") + "  (winding parasitic capacitance counts toward it)")
    line("without T-coil: pole 1/(2pi*(R/2)*C)", eng(f_plain, "Hz"))
    line("with T-coil: BW at the C (ESD) node", f"{eng(f_node, 'Hz')}  ({f_node / f_plain:.2f} x)")
    print("  The node at the termination end is all-pass in the ideal case (input impedance = R at all f):")
    print("  take the RX input there, not at the ESD node. Real limits: RX input C at that node, k and CB tolerance, self-resonance.")
    if a.f:
        x = 2 * math.pi * a.f * c * r
        s11 = x / math.sqrt(4 + x * x)
        line(f"return loss w/o T-coil at {eng(a.f, 'Hz')}", f"{db(s11):.1f} dB  (ideal T-coil: matched)")


# ---------------------------------------------------------------- TX driver

def cmd_txdrv(a):
    print(f"TX driver ({a.type.upper()}), differential, line Z0 = {a.z0:g} Ohm per side, far end terminated 2*Z0 differential")
    if a.type == "sst":
        vdd = a.vppd
        i = vdd / (4 * a.z0)
        line("driver supply = Vppd (matched)", eng(vdd, "V"))
        line("static current = VDD/(4*Z0)", eng(i, "A"))
        line("static power", eng(vdd * i, "W") + "  (pre-driver CV^2f power comes on top and often dominates)")
    else:
        i = a.vppd / a.z0
        line("tail current = Vppd/Z0", eng(i, "A") + "  (4x the SST current for the same swing)")
        if a.vdd:
            line("power = Itail*VDD", eng(i * a.vdd, "W"))
        line("single-ended swing Vppd/2", eng(a.vppd / 2, "V") + "  -> output low level = VDD - Vppd/2 must keep the tail in saturation")
    if a.taps:
        taps = floats(a.taps)
        norm = sum(abs(t) for t in taps)
        lf = abs(sum(taps)) / norm
        line("FFE taps (normalized)", ", ".join(f"{t / norm:+.3f}" for t in taps))
        line("low-frequency swing", f"{eng(a.vppd * lf, 'V')} ppd = {lf:.3f} of peak")
        line("FFE boost = 20log(peak/LF)", f"{-db(lf):.2f} dB  (FFE lowers the LF swing; it never raises the peak)")
        if a.slices:
            alloc = [round(abs(t) / norm * a.slices) for t in taps]
            line(f"slices per tap (N={a.slices})", ", ".join(str(n) for n in alloc) + f"   sum {sum(alloc)}")
            line("per-slice impedance N*Z0", eng(a.slices * a.z0, "Ohm") + f"   tap resolution 1/N = {1 / a.slices:.4f}")
            if sum(alloc) != a.slices:
                print("  NOTE: rounding changed the slice total -> adjust one tap by 1 slice to keep the output impedance at Z0.")
    if a.cpad:
        tau = (a.z0 / 2) * a.cpad
        line("pad pole 1/(2pi*(Z0/2)*Cpad)", eng(1 / (2 * math.pi * tau), "Hz"))
        line("20-80 % edge from pad RC alone", eng(1.386 * tau, "s"))
        if a.baud:
            ratio = 1 / (2 * math.pi * tau) / (a.baud / 2)
            line("pad pole / Nyquist", f"{ratio:.2f}  (want >= 1.5; otherwise add a T-coil or cut Cpad)")


# ---------------------------------------------------------------- PLL

def pll_l(f, kvco, icp, n, r, c1, c2):
    s = 2j * math.pi * f
    return (icp * kvco / n) * (1 + s * r * c1) / (s * s * (c1 + c2) * (1 + s * r * c1 * c2 / (c1 + c2)))


def pll_dual_l(f: float, n: float, ikp: float, rp: float, cp: float, kvco_p: float,
               iki: float, ci: float, kvco_i: float, r_rip: float = 0.0, c_rip: float = 0.0) -> complex:
    """Open-loop transfer L(s) of a dual-path (split Kp/Ki) PLL (separate proportional and integral VCO ports)."""
    s = 2j * math.pi * f
    hp = (ikp * rp * kvco_p) / (1.0 + s * rp * cp)
    hi = (iki * kvco_i) / (s * ci * (1.0 + s * r_rip * c_rip))
    return (hp + hi) / (n * s)


def cmd_pll(a):
    if getattr(a, "dual_path", False):
        if None in (a.n, a.kvco, a.kvco_p):
            sys.exit("dual-path mode needs --n, --kvco (integral Kvco_I [Hz/V]), and --kvco-p (proportional Kvco_P [Hz/V])")
        kv_i, kv_p = a.kvco, a.kvco_p
        if a.design:
            if None in (a.fc, a.icp):
                sys.exit("dual-path --design needs --fc and --icp (proportional I_KP [A]); optional --iki (default I_KP/5), --pm (default 65)")
            ikp = a.icp
            iki = a.iki if a.iki else 0.20 * ikp
            wc = 2.0 * math.pi * a.fc
            t = math.tan(math.radians(a.pm))
            g = t + math.sqrt(t * t + 1.0)
            rp = (2.0 * math.pi * a.fc * a.n) / (ikp * kv_p)
            cp = 1.0 / (wc * g * rp)
            wz = wc / g
            ci = (iki * kv_i) / (wz * ikp * rp * kv_p)
            r_rip = a.r_rip if a.r_rip else 1800.0
            c_rip = a.c_rip if a.c_rip else (1.0 / (6.0 * wc * g * r_rip))
            print(f"Dual-path PLL synthesis for fc = {eng(a.fc, 'Hz')}, PM ~ {a.pm:g} deg (separate proportional and integral VCO ports; capacitive integral path, no series Rz)")
        else:
            if None in (a.icp, a.iki, a.r, a.c2, a.c1):
                sys.exit("dual-path evaluate needs --icp (I_KP), --iki (I_KI), --r (R_P), --c2 (C_P), --c1 (C_I)")
            ikp, iki, rp, cp, ci = a.icp, a.iki, a.r, a.c2, a.c1
            r_rip, c_rip = a.r_rip or 0.0, a.c_rip or 0.0
            print("Dual-path PLL evaluation (proportional R_P||C_P -> proportional VCO port + integral C_I -> integral VCO port)")

        lo, hi = 1.0, 1e12
        for _ in range(200):
            mid = math.sqrt(lo * hi)
            if abs(pll_dual_l(mid, a.n, ikp, rp, cp, kv_p, iki, ci, kv_i, r_rip, c_rip)) > 1.0:
                lo = mid
            else:
                hi = mid
        fc = math.sqrt(lo * hi)
        l_fc = pll_dual_l(fc, a.n, ikp, rp, cp, kv_p, iki, ci, kv_i, r_rip, c_rip)
        pm = (180.0 + math.degrees(cmath.phase(l_fc)) + 180.0) % 360.0 - 180.0
        fz = (iki * kv_i) / (2.0 * math.pi * ci * ikp * rp * kv_p)
        fp_p = 1.0 / (2.0 * math.pi * rp * cp) if cp > 0 else math.inf
        vn_rp = math.sqrt(4.0 * 1.380649e-23 * 300.0 * rp)
        l_rp_10m = 10.0 * math.log10(max((kv_p * vn_rp) ** 2 / (2.0 * (10e6 ** 2) * (1.0 + (10e6 / fp_p) ** 2)), 1e-30))
        line("Kvco_I / Kvco_P / N", f"{eng(kv_i, 'Hz/V')} / {eng(kv_p, 'Hz/V')} / N = {a.n:g}")
        line("Kp path (I_KP, R_P, C_P)", f"I_KP = {eng(ikp, 'A')}, R_P = {eng(rp, 'Ohm')}, C_P = {eng(cp, 'F')} (fp_P = {eng(fp_p, 'Hz')})")
        line("Ki path (I_KI, C_I, post-RC)", f"I_KI = {eng(iki, 'A')}, C_I = {eng(ci, 'F')} (no series Rz in the integral path), R_rip={eng(r_rip,'Ohm')}, C_rip={eng(c_rip,'F')}")
        line("crossover fc / zero fz / PM", f"fc = {eng(fc, 'Hz')} | fz = {eng(fz, 'Hz')} (fc/fz = {fc/max(fz,1.0):.1f}x) | PM = {pm:.1f} deg")
        line("R_P thermal noise @ 10 MHz", f"{vn_rp*1e9:.2f} nV/rtHz x Kvco_P -> {l_rp_10m:.1f} dBc/Hz")
        if a.vco_pn or a.inband is not None:
            pll_noise_budget(
                a, rp, ci, cp, fc,
                l_fn=lambda f: pll_dual_l(f, a.n, ikp, rp, cp, kv_p, iki, ci, kv_i, r_rip, c_rip),
                kvco_r=kv_p,
                fp_r=fp_p,
            )
        return

    if a.design:
        if None in (a.fc, a.kvco, a.icp, a.n):
            sys.exit("design mode needs --fc --kvco --icp --n (and --pm, default 60)")
        wc = 2 * math.pi * a.fc
        t = math.tan(math.radians(a.pm))
        g = t + math.sqrt(t * t + 1)  # gamma: wz = wc/g, wp = wc*g
        ctot = a.icp * a.kvco * g / (a.n * wc * wc)
        c2 = ctot / (g * g)
        c1 = ctot - c2
        r = g / (wc * c1)
        print(f"Charge-pump PLL design for fc = {eng(a.fc, 'Hz')}, PM = {a.pm:g} deg (zero at fc/{g:.2f}, third pole at fc*{g:.2f})")
    else:
        if None in (a.kvco, a.icp, a.n, a.r, a.c1, a.c2):
            sys.exit("evaluate mode needs --kvco --icp --n --r --c1 --c2 (or use --design)")
        r, c1, c2 = a.r, a.c1, a.c2
        print("Charge-pump PLL evaluation: L(s) = (Icp*Kvco/N)*(1+s*R*C1) / (s^2*(C1+C2)*(1+s*R*C1*C2/(C1+C2)))")
    line("Kvco, Icp, N", f"{eng(a.kvco, 'Hz/V')}, {eng(a.icp, 'A')}, {a.n:g}")
    line("R, C1, C2", f"{eng(r, 'Ohm')}, {eng(c1, 'F')}, {eng(c2, 'F')}  (C1/C2 = {c1 / c2:.1f})")
    lo, hi = 1.0, 1e12
    for _ in range(200):
        mid = math.sqrt(lo * hi)
        if abs(pll_l(mid, a.kvco, a.icp, a.n, r, c1, c2)) > 1:
            lo = mid
        else:
            hi = mid
    fc = math.sqrt(lo * hi)
    pm = 180 + math.degrees(cmath.phase(pll_l(fc, a.kvco, a.icp, a.n, r, c1, c2)))
    pm = (pm + 180) % 360 - 180
    wn = math.sqrt(a.icp * a.kvco / (a.n * c1))
    zeta = r * c1 * wn / 2
    line("unity-gain bandwidth fc", eng(fc, "Hz"))
    line("phase margin", f"{pm:.1f} deg")
    line("zero 1/(2pi*R*C1)", eng(1 / (2 * math.pi * r * c1), "Hz"))
    line("third pole", eng((c1 + c2) / (2 * math.pi * r * c1 * c2), "Hz"))
    line("natural frequency, damping", f"{eng(wn / (2 * math.pi), 'Hz')}, zeta = {zeta:.2f}  (2nd-order approx, C2 ignored)")
    line("approx fc = Icp*R*Kvco/(2pi*N)", eng(a.icp * r * a.kvco / (2 * math.pi * a.n), "Hz"))
    line("lock time ~ 4/(zeta*wn)", eng(4 / (zeta * wn), "s"))
    line("R thermal noise sqrt(4kTR)", f"{math.sqrt(4 * 1.380649e-23 * 300 * r) * 1e9:.2f} nV/rtHz on Vctrl (x Kvco -> VCO FM noise)")
    if a.fref:
        ratio = a.fref / fc
        line("fref / fc", f"{ratio:.1f}  ({'OK' if ratio >= 10 else 'TOO LOW: keep fc <= fref/10 (sampling effects, spurs)'})")
    if pm < 45:
        print("  WARNING: PM < 45 deg -> jitter peaking and ringing. Increase C1/C2 ratio or R.")
    if a.vco_pn or a.inband is not None:
        pll_noise_budget(a, r, c1, c2, fc)


def pll_noise_budget(a, r, c1, c2, fc, l_fn=None, kvco_r=None, fp_r=math.inf):
    """Closed-loop phase noise and jitter: VCO noise x |1/(1+L)|^2, in-band floor x |L/(1+L)|^2, loop-filter R noise."""
    import csv
    fout = a.fout if a.fout else (a.n * a.fref if a.fref else None)
    if not fout:
        sys.exit("noise budget needs --fout (or --fref with --n)")
    vco = []
    if a.vco_pn:
        with open(a.vco_pn, newline="", encoding="utf-8-sig") as fh:
            rows = [row for row in csv.reader(fh) if row and not row[0].lstrip().startswith("#")]
        head = [h.strip().lower() for h in rows[0]]
        if "freq" not in head or "l_dbc" not in head:
            sys.exit(f"{a.vco_pn}: needs columns freq,l_dbc (free-running VCO phase noise at the output frequency)")
        i, j = head.index("freq"), head.index("l_dbc")
        vco = sorted((float(row[i]), float(row[j])) for row in rows[1:])
    f1 = a.f1 if a.f1 else (vco[0][0] if vco else fc / 1000)
    f2 = a.f2 if a.f2 else (vco[-1][0] if vco else fc * 100)

    def vco_at(f):                                           # log-log interpolation, -20 dB/decade outside the table
        if f <= vco[0][0]:
            return vco[0][1] - 30 * math.log10(f / vco[0][0])
        if f >= vco[-1][0]:
            return vco[-1][1] - 20 * math.log10(f / vco[-1][0])
        k = next(n for n in range(1, len(vco)) if vco[n][0] >= f)
        (x0, y0), (x1, y1) = vco[k - 1], vco[k]
        return y0 + (y1 - y0) * math.log10(f / x0) / math.log10(x1 / x0)

    n_pts = 400
    grid = [f1 * (f2 / f1) ** (k / (n_pts - 1)) for k in range(n_pts)]
    kt4r = 4 * 1.380649e-23 * 300 * r
    parts = {"VCO (high-pass)": [], "in-band floor (low-pass)": [], "loop-filter R": []}
    kv_eff_r = kvco_r if kvco_r is not None else a.kvco
    for f in grid:
        l = l_fn(f) if l_fn is not None else pll_l(f, a.kvco, a.icp, a.n, r, c1, c2)
        hp, lp = abs(1 / (1 + l)) ** 2, abs(l / (1 + l)) ** 2
        r_sh = 1.0 / (1.0 + (f / fp_r) ** 2) if math.isfinite(fp_r) else 1.0
        parts["VCO (high-pass)"].append(10 ** (vco_at(f) / 10) * hp if vco else 0.0)
        parts["in-band floor (low-pass)"].append(10 ** (a.inband / 10) * lp if a.inband is not None else 0.0)
        parts["loop-filter R"].append((kv_eff_r ** 2) * kt4r * r_sh / (2 * f * f) * hp)

    def jitter(y):
        area = sum((grid[k + 1] - grid[k]) * (y[k] + y[k + 1]) / 2 for k in range(n_pts - 1))
        return math.sqrt(2 * area) / (2 * math.pi * fout)

    total = [sum(v[k] for v in parts.values()) for k in range(n_pts)]
    print(f"Closed-loop noise budget at {eng(fout, 'Hz')}, integrated {eng(f1, 'Hz')} .. {eng(f2, 'Hz')}:")
    for name, y in parts.items():
        if any(y):
            line(name, f"{jitter(y) * 1e15:.4g} fs rms")
    line("total", f"{jitter(total) * 1e15:.4g} fs rms")
    for spot in (fc / 10, fc, 10 * fc):
        if f1 <= spot <= f2:
            k = min(range(n_pts), key=lambda q: abs(math.log(grid[q] / spot)))
            line(f"L({eng(grid[k], 'Hz')})", f"{10 * math.log10(total[k]):.1f} dBc/Hz")
    j = {name: jitter(y) for name, y in parts.items()}
    worst = max(j, key=j.get)
    hint = {"VCO (high-pass)": "raise fc (up to fref/10), lower the VCO noise (power, device area for 1/f), or use an LC VCO",
            "in-band floor (low-pass)": "lower fc, raise Icp (scale C1, C2 up and R down), or use a cleaner reference",
            "loop-filter R": "lower R (raise Icp and the capacitors) or lower Kvco (coarse bands)"}[worst]
    print(f"  Largest part: {worst} -> {hint}.")
    if a.csv_out:
        with open(a.csv_out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["freq", "l_dbc"])
            w.writerows([[repr(f), repr(10 * math.log10(v))] for f, v in zip(grid, total) if v > 0])
        print(f"  CSV_SAVED: {a.csv_out}  (closed-loop freq,l_dbc)")


# ---------------------------------------------------------------- CDR (digital, bang-bang PD)

def cmd_cdr(a):
    m, d = a.decim, a.latency
    kpd = a.pd_gain if a.pd_gain is not None else 2 * a.td / (math.sqrt(2 * math.pi) * a.sigma_ui)
    t_up = m / a.baud
    meff = m if a.vote_sum else 1  # majority vote: treated as one vote per update (conservative gain)
    print("Digital 2nd-order CDR with bang-bang phase detector (linearized). Per loop update (every M UI):")
    print("  phase += Kp*e + freq ;  freq += Ki*e ;  e = sum of M early/late votes")
    line("Kp, Ki", f"{a.kp:g} UI/update/vote, {a.ki:g} UI/update^2/vote  (Kp/Ki = {a.kp / a.ki:.0f})" if a.ki else f"{a.kp:g} UI/update/vote, Ki = 0 (first-order loop)")
    line("M (UI per update), latency D", f"{m:g}, {d:g} updates  (update period {eng(t_up, 's')})")
    line("BB PD gain Kpd = 2*TD/(sqrt(2pi)*sigma)", f"{kpd:.2f} votes/UI per UI of error  (sigma_j = {a.sigma_ui:g} UI rms, TD = {a.td:g})")
    wc = a.kp * kpd * meff / t_up
    line("loop bandwidth fc ~ Kp*Kpd*Meff/(2pi*Tupd)", f"{eng(wc / (2 * math.pi), 'Hz')}  (= baud/{a.baud / (wc / (2 * math.pi)):.0f})")
    pm = 90.0
    if a.ki:
        wn = math.sqrt(kpd * meff * a.ki) / t_up
        zeta = a.kp / 2 * math.sqrt(kpd * meff / a.ki)
        wz = a.ki / (a.kp * t_up)
        line("natural frequency, damping", f"{eng(wn / (2 * math.pi), 'Hz')}, zeta = {zeta:.2f}  (want zeta >= 1.5 for < 1 dB jitter peaking)")
        pm = math.degrees(math.atan(wc / wz))
    pm -= math.degrees(wc * (d + 0.5) * t_up)
    line("phase margin incl. latency", f"{pm:.1f} deg  (latency costs {math.degrees(wc * (d + 0.5) * t_up):.1f} deg)")
    dither = (1 + 2 * d) * a.kp * meff
    line("BB limit-cycle dither ~ (1+2D)*step", f"{dither:.4f} UI pp  (dominates when it exceeds ~2*sigma_j = {2 * a.sigma_ui:g} UI; then the linear model is optimistic)")
    ppm = a.kp * meff / m * 1e6
    line("ppm tracking, proportional path only", f"{ppm:.0f} ppm max  (keep the real offset below ~1/3 of this, or rely on Ki)")
    if a.ki:
        line("frequency slew of Ki path", f"{a.ki * meff / m / t_up * 1e6:.3g} ppm/s max")
    if pm < 45:
        print("  WARNING: PM < 45 deg -> reduce Kp, reduce latency, or increase Kp/Ki.")


# ---------------------------------------------------------------- linearity

def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0] + (ys[1] - ys[0]) * (x - xs[0]) / (xs[1] - xs[0])
    if x >= xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) * (x - xs[-1]) / (xs[-1] - xs[-2])
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo])


def cmd_lin(a):
    header, rows = read_csv(a.csv)
    x = column(header, rows, "vin", "x", "in")
    y = column(header, rows, "vout", "y", "out")
    if x is None or y is None:
        sys.exit("CSV needs columns vin and vout (differential DC sweep, symmetric about 0)")
    pts = sorted(zip(x, y))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    amax = min(-xs[0], xs[-1])
    if amax <= 0:
        sys.exit("sweep must span negative and positive vin")
    da = amax / 400
    g0 = (interp(xs, ys, da) - interp(xs, ys, -da)) / (2 * da)
    off = interp(xs, ys, 0.0)
    print("Static linearity from DC transfer curve (valid at low frequency; confirm HF linearity with PSS or transient)")
    line("small-signal gain at 0", f"{g0:.4g} V/V = {db(g0):.2f} dB")
    line("output at vin = 0 (offset)", eng(off, "V"))

    def comp(amp):
        return ((interp(xs, ys, amp) - interp(xs, ys, -amp)) / (2 * amp)) / g0

    p1 = None
    for i in range(1, 401):
        amp = i * da
        if db(comp(amp)) <= -1:
            lo_a, hi_a = amp - da, amp
            for _ in range(40):
                mid = (lo_a + hi_a) / 2
                if db(comp(mid)) <= -1:
                    hi_a = mid
                else:
                    lo_a = mid
            p1 = hi_a
            break
    if p1:
        line("1 dB compression input", f"{eng(p1, 'V')} pk diff  (output {eng(abs(g0) * p1 * 10 ** (-1 / 20), 'V')} pk)")
    else:
        line("1 dB compression input", f"> {eng(amax, 'V')} (not reached in sweep)")
    if a.amp:
        if a.amp > amax:
            sys.exit(f"--amp {a.amp} exceeds sweep range {amax}")
        n = 256
        samples = [interp(xs, ys, a.amp * math.sin(2 * math.pi * k / n)) for k in range(n)]
        harm = []
        for h in range(1, 8):
            re = sum(samples[k] * math.cos(2 * math.pi * h * k / n) for k in range(n))
            im = sum(samples[k] * math.sin(2 * math.pi * h * k / n) for k in range(n))
            harm.append(2 * math.hypot(re, im) / n)
        thd = math.sqrt(sum(v * v for v in harm[1:])) / harm[0]
        line(f"at input {eng(a.amp, 'V')} pk", f"gain compression {db(comp(a.amp)):.2f} dB")
        line("HD2, HD3", f"{db(harm[1] / harm[0]):.1f} dBc, {db(harm[2] / harm[0]):.1f} dBc")
        line("THD (H2..H7)", f"{db(thd):.1f} dB")
        if p1:
            line("back-off from 1 dB point", f"{db(p1 / a.amp):.1f} dB")


def cmd_rlm(a):
    v = sorted(floats(a.levels))
    if len(v) != 4:
        sys.exit("--levels needs exactly four values")
    vmid = (v[0] + v[3]) / 2
    es1 = (v[1] - vmid) / (v[0] - vmid)
    es2 = (v[2] - vmid) / (v[3] - vmid)
    rlm = min(3 * es1, 3 * es2, 2 - 3 * es1, 2 - 3 * es2)
    print("PAM4 level separation mismatch ratio (IEEE 802.3): RLM = min(3*ES1, 3*ES2, 2-3*ES1, 2-3*ES2)")
    line("levels", ", ".join(f"{x:.5g}" for x in v))
    line("eye spacings (low, mid, high)", ", ".join(f"{v[i + 1] - v[i]:.5g}" for i in range(3)))
    line("ES1, ES2", f"{es1:.4f}, {es2:.4f}  (ideal 1/3)")
    line("RLM", f"{rlm:.4f}  ({'OK' if rlm >= a.min else 'FAIL'} vs min {a.min})")


def cmd_sevref(a):
    ron, rtt, v = a.ron, a.rtt, a.vddq
    print(f"Single-ended link levels, termination to {a.term.upper()} (driver Ron, receiver RTT)")
    if a.term == "vddq":      # POD: DDR4/DDR5
        hi, lo = v, v * ron / (ron + rtt)
    elif a.term == "vss":     # ground-terminated: LPDDR4/5 LVSTL, UCIe-style low swing
        hi, lo = v * rtt / (ron + rtt), 0.0
    else:                     # center-tap / VDDQ/2
        hi = v / 2 + (v / 2) * rtt / (ron + rtt)
        lo = v / 2 - (v / 2) * rtt / (ron + rtt)
    vref = (hi + lo) / 2
    line("VDDQ, Ron, RTT", f"{v:g} V, {ron:g} Ohm, {rtt:g} Ohm")
    line("high / low level (DC)", f"{hi:.4f} V / {lo:.4f} V  (swing {eng(hi - lo, 'V')})")
    line("optimum Vref (mid-swing)", f"{vref:.4f} V = {vref / v:.3f} * VDDQ")
    line("input common mode", f"{vref:.3f} V -> " + ("NMOS input pair" if vref > 0.55 * v else "PMOS input pair" if vref < 0.4 * v else "either / rail-to-rail input"))
    if a.slew:
        line("Vref error -> timing/DCD", f"{1e-3 / a.slew * 1e12:.3g} ps per mV at {a.slew:g} V/s edge slew")


# ---------------------------------------------------------------- Touchstone (.s2p / .s4p) mixed-mode & CTLE cascade

def _read_touchstone(path: str, nports: int | None = None):
    ext = os.path.splitext(path)[1].lower()
    if nports is None:
        if ext in (".s2p", ".s4p"):
            nports = int(ext[2])
        else:
            sys.exit("ERROR: give a .s2p or .s4p file (or specify --ports 2 or 4)")
    fscale, fmt, param, z0 = 1e9, "MA", "S", 50.0
    nums: list[float] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            ln = raw.split("!", 1)[0].strip()
            if not ln:
                continue
            if ln.startswith("#"):
                toks = ln[1:].upper().split()
                i = 0
                while i < len(toks):
                    t = toks[i]
                    if t in ("HZ", "KHZ", "MHZ", "GHZ"):
                        fscale = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}[t]
                    elif t in ("DB", "MA", "RI"):
                        fmt = t
                    elif t in ("S", "Y", "Z"):
                        param = t
                    elif t == "R" and i + 1 < len(toks):
                        z0 = float(toks[i + 1])
                        i += 1
                    i += 1
                continue
            if ln.startswith("["):      # Touchstone v2 metadata lines stopped before [Network Data] if needed
                continue
            nums.extend(float(x) for x in ln.split())
    if param != "S":
        sys.exit(f"ERROR: Touchstone parameter is {param}; expected S-parameters")
    stride = 1 + 2 * nports * nports
    if len(nums) < stride or len(nums) % stride != 0:
        # 2-port files sometimes append 4 noise parameters after the highest S-parameter frequency: truncate cleanly if monotonic stops
        pts = len(nums) // stride
        if pts == 0:
            sys.exit(f"ERROR: {path} does not contain complete {nports}-port records")
        nums = nums[: pts * stride]

    def to_c(x: float, y: float) -> complex:
        if fmt == "RI":
            return complex(x, y)
        mag = 10 ** (x / 20.0) if fmt == "DB" else x
        ang = math.radians(y)
        return complex(mag * math.cos(ang), mag * math.sin(ang))

    freqs, mats = [], []
    for base in range(0, len(nums), stride):
        f = nums[base] * fscale
        if freqs and f <= freqs[-1]:
            break                       # stop before trailing 2-port noise-parameter table
        pairs = [to_c(nums[base + 1 + 2 * k], nums[base + 2 + 2 * k]) for k in range(nports * nports)]
        if nports == 2:
            # Touchstone v1 2-port order is S11, S21, S12, S22!
            s = [[pairs[0], pairs[2]], [pairs[1], pairs[3]]]
        else:
            # Touchstone v1 N>=3 order is row-major S11..S1N, S21..S2N, ...
            s = [pairs[r * nports : (r + 1) * nports] for r in range(nports)]
        freqs.append(f)
        mats.append(s)
    return nports, z0, fmt, freqs, mats


def _sigma_max(s: list[list[complex]]) -> float:
    n = len(s)
    # Power iteration on H = S^H * S for exact spectral norm (passivity requires sigma_max(S) <= 1)
    v = [complex(1.0 / math.sqrt(n), 0.0) for _ in range(n)]
    lam = 0.0
    for _ in range(25):
        sv = [sum(s[r][c] * v[c] for c in range(n)) for r in range(n)]
        sh_sv = [sum(s[r][c].conjugate() * sv[r] for r in range(n)) for c in range(n)]
        norm = math.sqrt(sum(abs(x) ** 2 for x in sh_sv))
        if norm < 1e-30:
            return 0.0
        v = [x / norm for x in sh_sv]
        lam = norm
    return math.sqrt(lam)


def _interp_db(freqs: list[float], vals_c: list[complex], f_target: float) -> float:
    if f_target <= freqs[0]:
        return db(abs(vals_c[0]))
    if f_target >= freqs[-1]:
        return db(abs(vals_c[-1]))
    for i in range(len(freqs) - 1):
        if freqs[i] <= f_target <= freqs[i + 1]:
            w = (f_target - freqs[i]) / (freqs[i + 1] - freqs[i])
            m0, m1 = db(abs(vals_c[i])), db(abs(vals_c[i + 1]))
            return m0 + w * (m1 - m0)
    return db(abs(vals_c[-1]))


def cmd_s4p(a):
    nports, z0, fmt, freqs, mats = _read_touchstone(a.file, a.ports)
    max_sv = max(_sigma_max(m) for m in mats)
    max_recip = max(
        (abs(m[i][j] - m[j][i]) for m in mats for i in range(nports) for j in range(i + 1, nports)),
        default=0.0,
    )
    print(f"Touchstone {nports}-port channel audit ({a.file}, format={fmt}, Z0={z0:g} Ohm per port)")
    line("frequency span", f"{eng(freqs[0], 'Hz')} .. {eng(freqs[-1], 'Hz')} ({len(freqs)} points)"
         + ("  [no DC point: transient step/eye needs causal DC extrapolation]" if freqs[0] > 0 else "  [includes DC]"))
    line("passivity max sigma(S)", f"{max_sv:.5f}  ({'PASSIVE' if max_sv <= 1.001 else 'NON-PASSIVE VIOLATION (>1.001)!'})")
    line("reciprocity max |Sij-Sji|", f"{max_recip:.4g}  ({'reciprocal passive' if max_recip <= 1e-3 else 'NON-RECIPROCAL (active stage or port error)'})")
    fnyq = (a.baud / 2.0) if a.baud else (0.5 * freqs[-1])
    if nports == 2:
        s21 = [m[1][0] for m in mats]
        s11 = [m[0][0] for m in mats]
        line("low-freq |S21|", f"{db(abs(s21[0])):.2f} dB at {eng(freqs[0], 'Hz')}")
        line(f"|S21| @ f_Nyq={eng(fnyq, 'Hz')}", f"{_interp_db(freqs, s21, fnyq):.2f} dB")
        line("worst |S11| in band", f"{max(db(abs(x)) for f, x in zip(freqs, s11) if f <= fnyq):.2f} dB")
        thru = s21
    else:
        if not a.pair:
            # Never silently assume port ordering on a .s4p! Compare the two standard VNA conventions.
            c1234 = [0.5 * (m[2][0] - m[2][1] - m[3][0] + m[3][1]) for m in mats]
            c1324 = [0.5 * (m[1][0] - m[1][2] - m[3][0] + m[3][2]) for m in mats]
            print("  WARNING: .s4p does NOT specify port pairing! Conditional comparison at f_Nyq=" + eng(fnyq, "Hz") + ":")
            line("if --pair 1,2,3,4 (1/2->3/4)", f"Sdd21(f0)={db(abs(c1234[0])):.2f} dB, Sdd21(fNyq)={_interp_db(freqs, c1234, fnyq):.2f} dB")
            line("if --pair 1,3,2,4 (1/3->2/4)", f"Sdd21(f0)={db(abs(c1324[0])):.2f} dB, Sdd21(fNyq)={_interp_db(freqs, c1324, fnyq):.2f} dB")
            print("  Re-run with explicit --pair p1p,p1n,p2p,p2n confirmed from the channel/package header before sizing CTLE/DFE.")
            return
        idx = [int(x.strip()) - 1 for x in a.pair.split(",")]
        if len(idx) != 4 or sorted(idx) != [0, 1, 2, 3]:
            sys.exit("ERROR: --pair must be a permutation of 1,2,3,4 (e.g. 1,2,3,4 or 1,3,2,4)")
        p1p, p1n, p2p, p2n = idx
        sdd21 = [0.5 * (m[p2p][p1p] - m[p2p][p1n] - m[p2n][p1p] + m[p2n][p1n]) for m in mats]
        sdd11 = [0.5 * (m[p1p][p1p] - m[p1p][p1n] - m[p1n][p1p] + m[p1n][p1n]) for m in mats]
        sdd22 = [0.5 * (m[p2p][p2p] - m[p2p][p2n] - m[p2n][p2p] + m[p2n][p2n]) for m in mats]
        scd21 = [0.5 * (m[p2p][p1p] - m[p2p][p1n] + m[p2n][p1p] - m[p2n][p1n]) for m in mats]
        scc21 = [0.5 * (m[p2p][p1p] + m[p2p][p1n] + m[p2n][p1p] + m[p2n][p1n]) for m in mats]
        line("confirmed pairing (Zdiff)", f"TX=({p1p+1}+,{p1n+1}-) -> RX=({p2p+1}+,{p2n+1}-), Zdiff={2*z0:g} Ohm")
        line("low-freq Sdd21", f"{db(abs(sdd21[0])):.2f} dB at {eng(freqs[0], 'Hz')}")
        line(f"Sdd21 @ f_Nyq={eng(fnyq, 'Hz')}", f"{_interp_db(freqs, sdd21, fnyq):.2f} dB")
        inband = [i for i, f in enumerate(freqs) if f <= max(fnyq, freqs[0])]
        line("worst Sdd11 / Sdd22 <= f_Nyq", f"{max(db(abs(sdd11[i])) for i in inband):.2f} dB / {max(db(abs(sdd22[i])) for i in inband):.2f} dB")
        line("worst mode conv. Scd21 <= f_Nyq", f"{max(db(abs(scd21[i])) for i in inband):.2f} dB  (Scc21(fNyq)={_interp_db(freqs, scc21, fnyq):.2f} dB)")
        thru = sdd21
    if a.ctle_gm and a.ctle_rs is not None and a.ctle_cs is not None and a.ctle_rd and a.ctle_cl:
        # Cascade loaded source-degenerated CTLE voltage transfer with matched channel response (approximation assuming terminated RX input)
        tot = []
        ctle_h = []
        for f, ch in zip(freqs, thru):
            s = 1j * 2 * math.pi * f
            zs = a.ctle_rs / (1.0 + s * a.ctle_rs * a.ctle_cs) if a.ctle_rs > 0 else 0j
            zl = a.ctle_rd / (1.0 + s * a.ctle_rd * a.ctle_cl)
            hc = (a.ctle_gm * zl) / (1.0 + 0.5 * a.ctle_gm * zs)
            ctle_h.append(hc)
            tot.append(ch * hc)
        line("CTLE alone DC / peak / f_Nyq", f"{db(abs(ctle_h[0])):.2f} / {max(db(abs(x)) for x in ctle_h):.2f} / {_interp_db(freqs, ctle_h, fnyq):.2f} dB")
        line("channel*CTLE @ low-f / f_Nyq", f"{db(abs(tot[0])):.2f} dB / {_interp_db(freqs, tot, fnyq):.2f} dB  "
             f"(residual droop {_interp_db(freqs, tot, fnyq) - db(abs(tot[0])):.2f} dB; verify eye & termination reflection in tran)")


# ---------------------------------------------------------------- MMSE FFE + DFE + (1 + alpha*D) Duobinary / MLSD

def _solve_sym(mat: list[list[float]], rhs: list[float]) -> list[float]:
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-30:
            a[col][col] += 1e-12
            piv = col
        a[col], a[piv] = a[piv], a[col]
        inv = 1.0 / a[col][col]
        for r in range(col + 1, n):
            f = a[r][col] * inv
            if f:
                for c in range(col, n + 1):
                    a[r][c] -= f * a[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (a[r][n] - sum(a[r][c] * x[c] for c in range(r + 1, n))) / a[r][r]
    return x


def _solve_mmse_eq(h: list[float], main_h: int, n_ffe: int, n_pre: int, n_dfe: int,
                   sigma_n: float, pam: int, alpha_pr: float):
    # Outer levels normalized to +-1 -> symbol variance sigma_a^2 = (M + 1) / (3 * (M - 1))
    sig_a2 = (pam + 1.0) / (3.0 * (pam - 1.0))
    ny = len(h) + n_ffe - 1
    d = main_h + n_pre
    if d < 0 or d >= ny:
        raise ValueError("invalid FFE pre-cursor tap count vs channel length")
    # Build convolution matrix H (ny x n_ffe)
    H = [[0.0] * n_ffe for _ in range(ny)]
    for i, hv in enumerate(h):
        for j in range(n_ffe):
            H[i + j][j] += hv
    target = [0.0] * ny
    target[d] = 1.0
    pr_idx = d + 1 if (alpha_pr > 0 and d + 1 < ny) else -1
    if pr_idx >= 0:
        target[pr_idx] = alpha_pr
    # DFE cancels post-cursors AFTER the target memory (if alpha_pr > 0 and mlsd used, DFE starts at d+2; else d+1)
    dfe_start = d + 2 if pr_idx >= 0 else d + 1
    dfe_set = set(range(dfe_start, min(ny, dfe_start + n_dfe)))

    reg = (sigma_n ** 2) / max(sig_a2, 1e-30)
    A = [[(reg if r == c else 0.0) for c in range(n_ffe)] for r in range(n_ffe)]
    b = [0.0] * n_ffe
    for n in range(ny):
        if n in dfe_set:
            continue
        row = H[n]
        tn = target[n]
        for r in range(n_ffe):
            if tn:
                b[r] += tn * row[r]
            hr = row[r]
            if hr:
                for c in range(n_ffe):
                    A[r][c] += hr * row[c]
    w = _solve_sym(A, b)
    y = [sum(H[n][j] * w[j] for j in range(n_ffe)) for n in range(ny)]
    dfe_taps = [y[n] for n in sorted(dfe_set)]
    w_norm2 = sum(x * x for x in w)
    noise_out2 = (sigma_n ** 2) * w_norm2
    isi_unc2 = sig_a2 * sum(
        (y[n] ** 2) for n in range(ny)
        if n not in dfe_set and n != d and n != pr_idx
    )
    # Unbiased decision SNR: main cursor y[d] (for MLSD on 1 + alpha*D, minimum Euclidean distance squared scales by 1 + alpha^2 if noise were white;
    # colored FFE noise slightly reduces the ideal 1+alpha^2 gain, approximated conservatively via lag-1 correlation rho1):
    y0 = y[d]
    if pr_idx >= 0:
        # Lag-1 noise correlation from FFE: r1 = sum w[k]*w[k-1]
        r1 = sum(w[k] * w[k - 1] for k in range(1, n_ffe))
        # Worst error event [e, -e] or [e] in Viterbi on (1 + alpha*D): signal energy = y0^2 + y[pr_idx]^2; noise along [1, alpha] has variance w_norm2*(1+alpha^2) + 2*alpha*r1
        sig_eff2 = sig_a2 * (y0 ** 2 + y[pr_idx] ** 2)
        noise_viterbi2 = max(1e-30, (sigma_n ** 2) * (w_norm2 * (1.0 + alpha_pr ** 2) + 2.0 * alpha_pr * r1) + isi_unc2 * (1.0 + alpha_pr ** 2))
        snr_lin = sig_eff2 / noise_viterbi2
    else:
        snr_lin = (sig_a2 * (y0 ** 2)) / max(noise_out2 + isi_unc2, 1e-30)
    # Convert unbiased symbol SNR to PAM-M Q-factor: d_min/2 = y0 / (M - 1) -> Q = (d_min/2) / sigma_tot = sqrt(3 * snr_lin / (M^2 - 1))
    q_eff = math.sqrt(max(0.0, 3.0 * snr_lin / (pam * pam - 1.0)))
    ber = ber_from_q(q_eff, pam)
    return {
        "w": w, "dfe": dfe_taps, "y0": y0,
        "y1": y[pr_idx] if pr_idx >= 0 else 0.0,
        "ne_db": 10 * math.log10(max(w_norm2, 1e-30)),
        "snr_db": 10 * math.log10(max(snr_lin, 1e-30)),
        "q": q_eff, "ber": ber,
        "isi_rms": math.sqrt(isi_unc2), "noise_rms": math.sqrt(noise_out2),
    }


def cmd_mmse(a):
    cur = floats(a.cursors)
    main = a.main if a.main is not None else max(range(len(cur)), key=lambda i: abs(cur[i]))
    sig_a2 = (a.pam + 1.0) / (3.0 * (a.pam - 1.0))
    if a.sigma is not None:
        sigma_n = a.sigma
    else:
        # Define input SNR relative to peak pulse h0 symbol energy sig_a2 * sum(h^2)
        ch_pow = sig_a2 * sum(x * x for x in cur)
        sigma_n = math.sqrt(ch_pow / (10 ** (a.snr_db / 10.0)))
    fr = _solve_mmse_eq(cur, main, a.ffe_taps, a.ffe_pre, a.dfe_taps, sigma_n, a.pam, 0.0)
    print(f"MMSE FFE + DFE / Partial-Response MLSD Solver (PAM{a.pam}, {a.ffe_taps}-tap FFE [{a.ffe_pre} pre], {a.dfe_taps}-tap DFE)")
    line("channel cursors (main idx)", ", ".join(f"{c:.4g}" for c in cur[:10]) + ("..." if len(cur) > 10 else "") + f"  [main={main}]")
    line("input noise sigma_n", f"{sigma_n:.4g}  (main cursor h0 = {cur[main]:.4g})")
    line("Full-Response FFE noise boost", f"{fr['ne_db']:+.2f} dB  (post-FFE noise={fr['noise_rms']:.4g}, resid ISI={fr['isi_rms']:.4g})")
    line("Full-Response SNR / Q / BER", f"{fr['snr_db']:.2f} dB / Q={fr['q']:.2f} / BER={fr['ber']:.3e}")
    line("FR optimal FFE taps (peak-5)", ", ".join(f"{x:+.3f}" for x in fr["w"][max(0, a.ffe_pre - 1): min(len(fr["w"]), a.ffe_pre + 4)]))
    if fr["dfe"]:
        line("FR optimal DFE taps", ", ".join(f"{x:+.4f}" for x in fr["dfe"][:6]))
    if a.alpha > 0:
        pr = _solve_mmse_eq(cur, main, a.ffe_taps, a.ffe_pre, a.dfe_taps, sigma_n, a.pam, a.alpha)
        gain_db = pr["snr_db"] - fr["snr_db"]
        print(f"  --- Partial-Response (1 + {a.alpha:g}*D) + Reduced-State Viterbi MLSD Comparison ---")
        line(f"PR (1+{a.alpha:g}D) FFE noise boost", f"{pr['ne_db']:+.2f} dB  ({fr['ne_db'] - pr['ne_db']:+.2f} dB LESS noise enhancement than FR!)")
        line(f"PR+MLSD eff. SNR / Q / BER", f"{pr['snr_db']:.2f} dB ({gain_db:+.2f} dB vs FR!) / Q={pr['q']:.2f} / BER~={pr['ber']:.3e}")


# ---------------------------------------------------------------- 112G / 224G Time-Interleaved ADC-DSP Receiver Budget

def cmd_tiadc(a):
    f_slice = a.baud / a.ways
    f_nyq = a.baud / 2.0
    f_test = a.fin if a.fin else f_nyq
    vsig_rms = a.vfs / (2.0 * math.sqrt(2.0))          # full-scale sine wave rms (standard IEEE ADC SNDR test)
    lsb = a.vfs / (2 ** a.bits)
    vq2 = (lsb ** 2) / 12.0
    vth2 = (a.vn_rms ** 2) if a.vn_rms else 0.0
    # Sampling clock random jitter (shared across all slices) + slice-to-slice uncalibrated timing skew (creates M-spur images!)
    vrj2 = ((2 * math.pi * f_test * vsig_rms * a.rj) ** 2) if a.rj else 0.0
    vskew2 = ((2 * math.pi * f_test * vsig_rms * a.skew) ** 2) if a.skew else 0.0
    vgain2 = ((a.gain_err * vsig_rms) ** 2) if a.gain_err else 0.0
    vos2 = (a.offset ** 2) if a.offset else 0.0
    parts = [
        ("quantization (" + str(int(a.bits)) + "b)", vq2),
        ("AFE+ADC thermal noise", vth2),
        ("sampling clock RJ", vrj2),
        ("TI slice timing skew", vskew2),
        ("TI slice gain mismatch", vgain2),
        ("TI slice offset mismatch", vos2),
    ]
    vtot2 = sum(p[1] for p in parts)
    sndr_db = 10 * math.log10((vsig_rms ** 2) / max(vtot2, 1e-36))
    enob_nyq = (sndr_db - 1.76) / 6.02
    dom_name, dom_v2 = max(parts, key=lambda t: t[1])
    print(f"Time-Interleaved ADC-DSP Receiver Budget ({int(a.ways)}x {int(a.bits)}-bit @ {eng(a.baud, 'Bd')}, fin={eng(f_test, 'Hz')})")
    line("per-slice conversion rate", f"{eng(f_slice, 'Hz')}  (front-end T/H track BW needed >= {eng(0.75 * a.baud, 'Hz')})")
    for nm, v2 in parts:
        if v2 > 0:
            snr_i = 10 * math.log10((vsig_rms ** 2) / v2)
            line(f"limit: {nm}", f"{snr_i:.1f} dB  ({100 * v2 / vtot2:.1f}% of noise+spur power)")
    line("total Nyquist SNDR / ENOB", f"{sndr_db:.2f} dB / {enob_nyq:.2f} ENOB  (112G/224G PAM4 LR typically needs 27-32 dB)")
    line("primary bottleneck", f"{dom_name} ({100 * dom_v2 / vtot2:.0f}% share)"
         + (" -> DO NOT add ADC bits; calibrate timing skew / lower clock RJ!" if "RJ" in dom_name or "skew" in dom_name else ""))


# ---------------------------------------------------------------- Sub-Sampling PLL (SSPLL) & Clock-Distribution Jitter

def cmd_sspll(a):
    K_B = 1.380649e-23
    kt = K_B * (a.temp + 273.15)
    n_div = a.fout / a.fref
    # SSPLL sampled kT/C plateau + N^2-multiplied reference crystal/buffer floor!
    # Even a noiseless SSPLL multiplies INPUT REFERENCE phase noise by N^2; what SSPLL eliminates is N^2 * (CP + PFD + divider) noise!
    l_ref_out_lin = (10 ** (a.ref_pn / 10.0)) * (n_div ** 2)
    l_sam_lin = 2.0 * kt / (a.csam * (a.vsw ** 2) * a.fref)
    l_sspll_inband = 10 * math.log10(max(l_sam_lin + l_ref_out_lin, 1e-30))
    l_div_inband = 10 * math.log10(max((10 ** (a.cp_1m_ref_dbc / 10.0) + 10 ** (a.ref_pn / 10.0)) * (n_div ** 2), 1e-30))

    # Numerical log-spaced integration from 10 kHz to fout/2 (capped at 10 GHz)
    f1, f2, npts = 1e4, min(0.5 * a.fout, 10e9), 400
    freqs = [f1 * ((f2 / f1) ** (i / (npts - 1))) for i in range(npts)]

    def integrate_rj(l_inband_dbc: float, apply_jtf: bool, apply_cdr: bool) -> float:
        area = 0.0
        for i in range(npts - 1):
            fa, fb = freqs[i], freqs[i + 1]
            fm = math.sqrt(fa * fb)
            # Closed-loop shaping: low-pass |H_cl|^2 = 1 / (1 + (f/fc)^2), high-pass |1 - H_cl|^2 = (f/fc)^2 / (1 + (f/fc)^2)
            lp = 1.0 / (1.0 + (fm / a.fc) ** 2)
            hp = ((fm / a.fc) ** 2) * lp
            # Free-running VCO L(f) = L(1MHz) * (1MHz / f)^2 + floor (-152 dBc/Hz)
            l_vco_lin = (10 ** (a.vco_pn_1m / 10.0)) * ((1e6 / fm) ** 2) + 10 ** (-15.2)
            s_tot = (10 ** (l_inband_dbc / 10.0)) * lp + l_vco_lin * hp
            if apply_jtf and a.buf_stages > 0:
                # Clock chain JTF peaking near clock pole (~fout/2)
                jtf_gain = 10 ** ((a.buf_stages * a.jtf_peak_db / 10.0) * min(1.0, (fm / (0.15 * a.fout)) ** 2))
                s_tot *= jtf_gain
            if apply_cdr and a.cdr_bw > 0:
                cdr_hp = (fm ** 2) / (fm ** 2 + a.cdr_bw ** 2)
                s_tot *= cdr_hp
            area += s_tot * (fb - fa)
        return math.sqrt(2.0 * area) / (2 * math.pi * a.fout)

    rj_div = integrate_rj(l_div_inband, False, False)
    rj_ss_raw = integrate_rj(l_sspll_inband, False, False)
    rj_ss_dist = integrate_rj(l_sspll_inband, True, False)
    rj_ss_cdr = integrate_rj(l_sspll_inband, True, True)
    eoj = (a.iq_err_deg / 360.0) / a.fout
    print(f"Sub-Sampling PLL (SSPLL) & Quadrature Clock-Chain Jitter Budget (fout={eng(a.fout, 'Hz')}, fref={eng(a.fref, 'Hz')}, N={n_div:g})")
    line("Divider-PLL in-band floor", f"{l_div_inband:.1f} dBc/Hz  -> raw integrated RJ = {eng(rj_div, 's')} rms")
    line("SSPLL sampled kT/C floor", f"{l_sspll_inband:.1f} dBc/Hz  ({l_div_inband - l_sspll_inband:+.1f} dB quieter in-band: NO N^2 multiplication!)")
    line("SSPLL raw integrated RJ", f"{eng(rj_ss_raw, 's')} rms  (fc={eng(a.fc, 'Hz')}, VCO@1MHz={a.vco_pn_1m:g} dBc/Hz)")
    line(f"after {a.buf_stages} clock buffers (JTF)", f"{eng(rj_ss_dist, 's')} rms  (+{100*(rj_ss_dist/max(rj_ss_raw,1e-30)-1):.0f}% JTF amplification -> use resonant/quarter-rate distribution!)")
    line(f"untracked RJ after {eng(a.cdr_bw, 'Hz')} CDR", f"{eng(rj_ss_cdr, 's')} rms")
    line(f"quadrature EOJ ({a.iq_err_deg:g} deg IQ err)", f"{eng(eoj, 's')} pk  (keep EOJ below ~0.5 % of the UI; tighten QEC if it is larger)")
    if a.power:
        fom = 10 * math.log10((rj_ss_raw ** 2) * (a.power * 1e3))
        line("SSPLL jitter-power FoM", f"{fom:.1f} dB  (state of the art: around -250 dB)")


# ---------------------------------------------------------------- Fractional-N DTC-PLL, reference path & Cascaded PLL

def cmd_fracpll(a):
    n_tot = a.fout / a.fref
    n_int = round(n_tot)
    alpha_frac = abs(n_tot - n_int)
    f_beat = (alpha_frac if alpha_frac > 1e-9 else 1e-3) * a.fref
    tvco = 1.0 / a.fout
    mph = max(1, int(a.dtc_phases))
    # DSM peak-to-peak accumulated quantization phase error in VCO periods: 2^(order-1) * Tvco, divided by M_ph range reduction
    dr_dtc = (2 ** (int(a.dsm_order) - 1)) * tvco / mph
    lsb_dtc = dr_dtc / (2 ** int(a.dtc_bits))

    # Reference XO + on-chip reference (sine-to-square) buffer noise
    l_xo_lin = 10 ** (a.xo_pn / 10.0)
    rj_buf = 0.0 if a.ref_sampling else a.ref_buf_rj
    l_buf_lin = (((2 * math.pi * a.fref * rj_buf) ** 2) / a.fref) if rj_buf > 0 else 0.0
    ds_div = 2.0 if a.double_sample else 1.0                  # Double-sampling PD averages rising+falling edges (-3 dB)
    l_ref_out_lin = ((l_xo_lin + l_buf_lin) / ds_div) * (n_tot ** 2)

    # DTC quantization, thermal (scales down with 1/M_ph range reduction!), and residual DSM gain-mismatch noise
    rj_dtc_eff = a.dtc_rj / mph
    l_dtcq_lin = ((2 * math.pi * a.fout * lsb_dtc) ** 2) / (12.0 * a.fref)
    l_dtcth_lin = ((2 * math.pi * a.fout * rj_dtc_eff) ** 2) / a.fref
    # Residual K_dtc gain error leaves gain_err * sigma_dsm uncancelled, plus 2nd-order INL folds high-pass DSM noise
    t_dsm_rms = dr_dtc / math.sqrt(12.0)
    t_res_rms = math.hypot(a.gain_err * t_dsm_rms, 0.35 * a.dtc_inl_lsb * lsb_dtc)
    l_fold_lin = ((2 * math.pi * a.fout * t_res_rms) ** 2) / a.fref

    if a.cascaded:
        # Two-stage cascaded PLL with a shared DSM: N and N+1 MMDs cancel Q-error by 1/N^2 without DTC!
        l_inband_lin = l_ref_out_lin + (((2 * math.pi * a.fout * (tvco / max(n_tot ** 2, 1.0))) ** 2) / (12.0 * a.fref))
    else:
        l_inband_lin = l_ref_out_lin + l_dtcq_lin + l_dtcth_lin + l_fold_lin
    l_inband_dbc = 10 * math.log10(max(l_inband_lin, 1e-30))

    # Near-integer fractional spur at f_beat from residual DTC INL (or cascaded MMD mismatch)
    dt_spur_pk = (0.05 * tvco / max(n_tot ** 2, 1.0)) if a.cascaded else (a.dtc_inl_lsb * lsb_dtc)
    h_cl_beat = 1.0 / math.sqrt(1.0 + (f_beat / a.fc) ** 2)
    phi_spur_pk = 2 * math.pi * a.fout * dt_spur_pk * h_cl_beat
    spur_dbc = 20 * math.log10(max(0.5 * phi_spur_pk, 1e-12))
    rj_spur_rms = (math.sqrt(2.0) * (10 ** (spur_dbc / 20.0))) / (2 * math.pi * a.fout)

    # Integrate closed-loop random jitter 10 kHz .. min(fout/2, 2 GHz)
    f1, f2, npts = 1e4, min(0.5 * a.fout, 2e9), 400
    freqs = [f1 * ((f2 / f1) ** (i / (npts - 1))) for i in range(npts)]
    area_ref, area_dtc, area_vco = 0.0, 0.0, 0.0
    l_dtc_only_lin = max(l_inband_lin - l_ref_out_lin, 0.0)
    for i in range(npts - 1):
        fa, fb = freqs[i], freqs[i + 1]
        fm = math.sqrt(fa * fb)
        lp = 1.0 / (1.0 + (fm / a.fc) ** 2)
        hp = ((fm / a.fc) ** 2) * lp
        l_vco = (10 ** (a.vco_pn_1m / 10.0)) * ((1e6 / fm) ** 2) + 10 ** (-15.5)
        area_ref += l_ref_out_lin * lp * (fb - fa)
        area_dtc += l_dtc_only_lin * lp * (fb - fa)
        area_vco += l_vco * hp * (fb - fa)
    to_rj = lambda ar: math.sqrt(2.0 * ar) / (2 * math.pi * a.fout)
    rj_ref, rj_dtc_tot, rj_vco = to_rj(area_ref), to_rj(area_dtc), to_rj(area_vco)
    rj_rand = math.sqrt(rj_ref ** 2 + rj_dtc_tot ** 2 + rj_vco ** 2)
    tj_rms_w_spur = math.hypot(rj_rand, rj_spur_rms)

    arch = "Two-stage cascaded PLL with a shared DSM (no DTC)" if a.cascaded else f"Fractional-N DTC-PLL (DSM ord={a.dsm_order}, {a.dtc_bits}b DTC, 1/{mph} range)"
    ref_tag = ("reference sampling: XO sine sampled directly (no buffer)" if a.ref_sampling
               else ("double-sampling PD (-3 dB on buffer + XO)" if a.double_sample else f"buffer rj={eng(rj_buf, 's')}"))
    print(f"{arch} @ fout={eng(a.fout, 'Hz')}, fref={eng(a.fref, 'Hz')} (N={n_tot:.5f}, f_beat={eng(f_beat, 'Hz')})")
    line("reference path (XO + buffer)", f"XO={a.xo_pn:g} dBc/Hz, {ref_tag} -> out floor {10*math.log10(max(l_ref_out_lin,1e-30)):.1f} dBc/Hz ({eng(rj_ref, 's')} rms)")
    if not a.cascaded:
        line("DTC full-scale range & LSB", f"DR = {eng(dr_dtc, 's')}, LSB = {eng(lsb_dtc, 's')}  (eff DTC thermal rj = {eng(rj_dtc_eff, 's')})")
        line("total in-band PN plateau", f"{l_inband_dbc:.1f} dBc/Hz  (DTC+folding adds {eng(rj_dtc_tot, 's')} rms)")
    else:
        line("shared-DSM Q-error cancel", f"N/(N+1) dual-MMD suppresses Q-error by 20*log10(N) = {20*math.log10(max(n_tot,1)):.1f} dB without DTC!")
    line("random jitter (RJ, no spur)", f"{eng(rj_rand, 's')} rms  (ref {eng(rj_ref, 's')}, DTC/Q {eng(rj_dtc_tot, 's')}, VCO {eng(rj_vco, 's')})")
    line("near-integer frac spur", f"{spur_dbc:.1f} dBc @ {eng(f_beat, 'Hz')}  (adds {eng(rj_spur_rms, 's')} rms -> total RJ+spur = {eng(tj_rms_w_spur, 's')} rms)")
    if a.power:
        fom_j = 10 * math.log10((rj_rand ** 2) * (a.power * 1e3))
        fom_n = fom_j - 10 * math.log10(max(n_tot, 1.0))      # FoM_jitter,N = 10*log10(sigma_t^2 * P_mW / N)
        line("FoM_jitter / FoM_jitter,N", f"{fom_j:.1f} dB / {fom_n:.1f} dB  (state of the art frac-N: FoM_J around -250 dB, FoM_N around -270 dB)")


# ---------------------------------------------------------------- MDLL / Injection-Locked Clock Multiplier (ILCM), DLL & PSIJ

def cmd_ilcm(a):
    n_mult = a.fout / a.fref
    beta = min(max(a.beta, 0.02), 1.0)
    # Discrete-time z-domain injection-locking noise transfer:
    # VCO phase error decays by (1 - beta) every T_ref -> effective high-pass corner f_inj ~= (fref/(2*pi)) * beta / (1 - 0.5*beta)
    f_inj = (a.fref / (2 * math.pi)) * (beta / max(1.0 - 0.5 * beta, 0.25))
    df_rel = abs(a.ftl_err_ppm) * 1e-6
    lock_limit_rel = beta / (math.pi * n_mult)
    locked = df_rel < lock_limit_rel

    # In steady lock, free-running VCO drifts by dt_drift = T_ref * (df/f0) over N-1 cycles and snaps back every T_ref!
    dt_drift = (1.0 / a.fref) * df_rel
    comp_factor = 0.35 if a.comp_inj else 1.0                 # compensated injection (complementary / energy-restoring pulse): model factor on the spur
    spur_amp = comp_factor * n_mult * df_rel
    spur_dbc = 20 * math.log10(max(spur_amp, 1e-12)) if locked else 0.0
    ftl_ppm_for_60dbc = (1e-3 / (comp_factor * n_mult)) * 1e6

    # Integrate phase noise 10 kHz .. min(fout/2, 2 GHz) using exact discrete-time |H_vco(z)|^2 below fref/2
    f1, f2, npts = 1e4, min(0.5 * a.fout, 2e9), 400
    freqs = [f1 * ((f2 / f1) ** (i / (npts - 1))) for i in range(npts)]
    l_ref_out = (10 ** (a.ref_pn / 10.0)) * (n_mult ** 2)
    area_ref, area_vco = 0.0, 0.0
    for i in range(npts - 1):
        fa, fb = freqs[i], freqs[i + 1]
        fm = math.sqrt(fa * fb)
        if fm < 0.5 * a.fref:
            th = 2 * math.pi * fm / a.fref
            num_h = 4.0 * (math.sin(0.5 * th) ** 2)
            den_h = max(1.0 + (1.0 - beta) ** 2 - 2.0 * (1.0 - beta) * math.cos(th), 1e-12)
            hp = min(num_h / den_h, 4.0)
            lp = max(1.0 - min(hp, 1.0), 0.0) + (beta ** 2) / den_h * 0.0
            # Exact discrete reference transfer |beta / (1 - (1-beta)z^-1)|^2:
            lp = (beta ** 2) / den_h
        else:
            hp, lp = 1.0, 0.0
        l_vco = (10 ** (a.vco_pn_1m / 10.0)) * ((1e6 / fm) ** 2) + 10 ** (-15.5)
        area_ref += l_ref_out * lp * (fb - fa)
        area_vco += l_vco * hp * (fb - fa)
    rj_ref = math.sqrt(2.0 * area_ref) / (2 * math.pi * a.fout)
    rj_vco = math.sqrt(2.0 * area_vco) / (2 * math.pi * a.fout)
    rj_tot = math.hypot(rj_ref, rj_vco)
    rj_spur = (math.sqrt(2.0) * (10 ** (spur_dbc / 20.0))) / (2 * math.pi * a.fout) if locked else float("inf")
    rj_inc_spur = math.hypot(rj_tot, rj_spur) if locked else float("inf")

    mode_str = "Ideal MDLL (edge replacement beta=1)" if beta >= 0.99 else f"Subharmonic ILCM (beta={beta:g}{', compensated injection' if a.comp_inj else ''})"
    print(f"{mode_str} @ fout={eng(a.fout, 'Hz')}, fref={eng(a.fref, 'Hz')} (N={n_mult:g})")
    line("effective VCO-suppression BW", f"{eng(f_inj, 'Hz')}  (= fref/{a.fref / f_inj:.1f}: up to ~3x wider than any fref/10 PLL!)")
    line("lock range |df_free / f0|_max", f"{lock_limit_rel * 1e6:.0f} ppm  (given FTL offset = {a.ftl_err_ppm:g} ppm -> {'LOCKED' if locked else 'OUT OF LOCK - SLIPPING!'})")
    line("random jitter RJ (ref / VCO)", f"{eng(rj_tot, 's')} rms  (ref: {eng(rj_ref, 's')}, suppressed VCO: {eng(rj_vco, 's')})")
    if locked:
        line("FTL drift -> reference spur", f"dt_drift = {eng(dt_drift, 's')}/Tref -> spur = {spur_dbc:.1f} dBc @ {eng(a.fref, 'Hz')} (RJ+spur = {eng(rj_inc_spur, 's')} rms)")
        line("FTL accuracy for <= -60 dBc", f"|df_free / f0| <= {ftl_ppm_for_60dbc:.1f} ppm  (use an offset-free replica, chopped or period-comparator FTL)")
    if a.power and locked:
        fom_j = 10 * math.log10((rj_tot ** 2) * (a.power * 1e3))
        fom_sp = 10 * math.log10((rj_inc_spur ** 2) * (a.power * 1e3))
        line("FoM_J (RJ only / incl. spur)", f"{fom_j:.1f} dB / {fom_sp:.1f} dB  (state of the art FoM_J+spur: around -255 dB)")
    if a.dll_stages and a.td_min and a.td_max:
        tclk = 1.0 / a.fout
        tmin_tot, tmax_tot = a.dll_stages * a.td_min, a.dll_stages * a.td_max
        safe_low, safe_high = 0.5 * tclk, 1.5 * tclk
        ok_lock = (tmin_tot < tclk < tmax_tot)
        harmonic_risk = (tmin_tot <= safe_low) or (tmax_tot >= safe_high)
        line("DLL delay range vs T_clk", f"[{eng(tmin_tot, 's')}, {eng(tmax_tot, 's')}] vs T_clk={eng(tclk, 's')} ({'COVERS 1*T' if ok_lock else 'FAILS 1*T COVERAGE!'})")
        line("DLL harmonic/false-lock check", f"safe init window (0.5T..1.5T) = [{eng(safe_low, 's')}, {eng(safe_high, 's')}] -> "
             + ("MUST add start-up reset + harmonic-lock detector (range crosses 0.5T or 1.5T!)" if harmonic_risk else "inherently immune"))
    if a.spine_delay and a.vdd_ripple:
        psij_raw = a.spine_delay * (a.vdd_ripple / max(a.vov, 0.15))
        psij_res = psij_raw * (10 ** (-a.psij_cancel_db / 20.0))
        line("clock spine PSIJ (raw -> FF)", f"{eng(psij_raw, 's')} pp -> {eng(psij_res, 's')} pp with {a.psij_cancel_db:g} dB active feedforward cancellation")


# ---------------------------------------------------------------- Hybrid / Retimer PAM4 CDR & Phase Interpolator

def cmd_cdrpi(a):
    ui = 1.0 / a.baud
    m, d_dig = a.decim, a.latency
    t_up = m * ui
    # PAM4 transition filtering tradeoff: unfiltered skewed (+3->-1) transitions add ~0.07 UI deterministic edge skew!
    td_map = {"all": (0.75, 0.075), "symmetric+unambiguous": (0.50, 0.015), "symmetric-only": (0.375, 0.0),
              "all-deskewed": (0.75, 0.0)}
    td_eff, skew_pdj_ui = (a.td, 0.0) if a.pam == 2 else td_map[a.pam4_filter]
    kpd = 2.0 * td_eff / (math.sqrt(2 * math.pi) * a.sigma_ui)
    meff = m if a.vote_sum else 1.0
    wc = a.kp * kpd * meff / t_up
    wz = (a.ki / (a.kp * t_up)) if a.ki > 0 else 0.0
    tau_dig = (d_dig + 0.5) * t_up
    tau_prop = (a.prop_latency_ui * ui) if a.prop_latency_ui is not None else tau_dig
    eye_eff = max(a.eye_margin_ui - skew_pdj_ui, 0.02)

    def eval_loop(tp: float):
        fgrid = [1e4 * ((0.2 * a.baud / 1e4) ** (i / 399)) for i in range(400)]
        peak_db, jtol_1m, jtol_10m = -99.0, 0.0, 0.0
        pm_deg = 90.0
        for f in fgrid:
            w = 2 * math.pi * f
            lp_term = (wc / (1j * w)) * complex(math.cos(-w * tp), math.sin(-w * tp))
            li_term = ((wc * wz) / ((1j * w) ** 2)) * complex(math.cos(-w * tau_dig), math.sin(-w * tau_dig)) if wz > 0 else 0j
            l_open = lp_term + li_term
            jtran_db = 20 * math.log10(max(abs(l_open / (1.0 + l_open)), 1e-12))
            if jtran_db > peak_db:
                peak_db = jtran_db
            if abs(f - wc / (2 * math.pi)) / max(wc / (2 * math.pi), 1.0) < 0.03:
                ang = math.degrees(math.atan2(l_open.imag, l_open.real))
                pm_deg = 180.0 + (ang if ang < 0 else ang - 360.0)
            if abs(math.log10(f / 1e6)) < 0.02:
                jtol_1m = eye_eff * abs(1.0 + l_open)
            if abs(math.log10(f / 1e7)) < 0.02:
                jtol_10m = eye_eff * abs(1.0 + l_open)
        dith = (1.0 + 2.0 * (tp / t_up)) * a.kp * meff
        return pm_deg, peak_db, jtol_1m, jtol_10m, dith

    pm_dig, pk_dig, jt1_dig, jt10_dig, dith_dig = eval_loop(tau_dig)
    print(f"CDR + Phase-Interpolator Co-Design ({'PAM4' if a.pam == 4 else 'NRZ'} @ {eng(a.baud, 'Bd')}, UI={eng(ui, 's')})")
    if a.pam == 4:
        line("PAM4 edge filter & PDJ loss", f"mode={a.pam4_filter} (TD_eff={td_eff:.3f}, skewed-transition PDJ={skew_pdj_ui:.3f} UI -> HF JTOL floor={eye_eff:.3f} UIpp)")
    line("CDR bandwidth fc", f"{eng(wc / (2 * math.pi), 'Hz')}  (Kpd={kpd:.1f}, M={m:g}, D_dig={d_dig:g} updates = {d_dig*m:g} UI)")
    line("pipelined digital PI-CDR", f"PM={pm_dig:.1f} deg, JTRAN peak={pk_dig:+.2f} dB, dither={dith_dig:.3f} UIpp, JTOL(1M/10M)={jt1_dig:.2f}/{jt10_dig:.2f} UIpp")
    if a.prop_latency_ui is not None:
        pm_hyb, pk_hyb, jt1_hyb, jt10_hyb, dith_hyb = eval_loop(tau_prop)
        line(f"low-latency P path ({a.prop_latency_ui:g} UI)", f"PM={pm_hyb:.1f} deg, JTRAN peak={pk_hyb:+.2f} dB, dither={dith_hyb:.3f} UIpp, JTOL(1M/10M)={jt1_hyb:.2f}/{jt10_hyb:.2f} UIpp")
    if a.retimer_atten_db > 0:
        pk_base = pk_hyb if a.prop_latency_ui is not None else pk_dig
        line("jitter-attenuating retimer", f"JTRAN -> {pk_base - a.retimer_atten_db:+.2f} dB (-{a.retimer_atten_db:g} dB attenuation without shrinking JTOL BW)")

    # Phase Interpolator linearity & rotation spur
    fclk = a.fclk if a.fclk else 0.5 * a.baud
    tclk = 1.0 / fclk
    n_steps = 2 ** int(a.pi_bits)
    lsb_s = tclk / n_steps
    lsb_deg = 360.0 / n_steps
    # Intrinsic peak-to-peak INL [deg of fclk] & min normalized envelope amplitude
    pi_db = {
        "cml4": (8.14, 0.707, "4-phase 90-deg linear CML: +-4.07 deg sine bow + -3 dB mid-code droop"),
        "cml8": (0.92, 0.924, "8-phase 45-deg linear CML: +-0.46 deg bow, requires 8-phase clock routing"),
        "cmos4": (11.0, 0.750, "4-phase CMOS inverter without slew-tracking: severe FF mid-code jump"),
        "integrating4": (2.20, 0.960, "integrating PI: square-wave 4-phase input, code-independent slope at the comparator"),
    }
    inl_arch_deg, env_min, pi_note = pi_db[a.pi_mode]
    inl_tot_lsb = (inl_arch_deg + a.iq_err_deg) / lsb_deg
    # Plesiochronous rotation spur when tracking ppm offset: phase ripple repeats 4x per fclk cycle -> tone at 4*f_rot
    f_rot = abs(a.ppm) * 1e-6 * a.baud
    phi_rip_pk_rad = (math.pi / 180.0) * (0.5 * inl_arch_deg + 0.5 * a.iq_err_deg) * (a.baud / fclk)
    rot_spur_dbc = 20 * math.log10(max(0.5 * phi_rip_pk_rad, 1e-12))
    line(f"PI ({a.pi_mode}, {a.pi_bits}b @ {eng(fclk, 'Hz')})", f"LSB = {eng(lsb_s, 's')} ({lsb_deg:.2f} deg) | {pi_note}")
    line("PI INL_pp (arch + IQ) & env", f"{inl_arch_deg + a.iq_err_deg:.2f} deg = {inl_tot_lsb:.2f} LSBpp (min amp={env_min:.2f}x -> {'LOW AM-PM' if env_min >= 0.9 else 'WATCH AM-PM!'})")
    line(f"rotation spur @ {a.ppm:g} ppm", f"{rot_spur_dbc:.1f} dBc @ {eng(4 * f_rot, 'Hz')} offset  (integrating PI: remove slow baseline wander with a high-pass stage or a DCC loop faster than the rotation)")


# ---------------------------------------------------------------- CLI

LIST_OPTS = {"--taps", "--ffe", "--cursors", "--levels", "--rj", "--dj"}


def is_number(tok: str) -> bool:
    try:
        floats(tok)
        return True
    except (argparse.ArgumentTypeError, ValueError):
        return False


def join_list_args(argv: list[str]) -> list[str]:
    """Let list options take values that start with '-' and be given comma- or space-separated:
    --taps -0.1,0.7,-0.2   or   --levels -3 -1 1 3   both become one --opt=a,b,c token."""
    out, i = [], 0
    while i < len(argv):
        tok = argv[i]
        if tok in LIST_OPTS:
            vals, i = [], i + 1
            while i < len(argv) and is_number(argv[i]):
                vals.append(argv[i])
                i += 1
            out.append(tok + "=" + ",".join(vals))
        else:
            out.append(tok)
            i += 1
    return out

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ber")
    s.add_argument("--eye-h", type=num, help="inner eye height (full, per sub-eye) [V]")
    s.add_argument("--sigma", type=num, help="total rms noise at the slicer input [V]")
    s.add_argument("--offset", type=num, default=0.0, help="residual slicer offset after calibration [V]")
    s.add_argument("--q", type=num)
    s.add_argument("--ber", type=float)
    s.add_argument("--pam", type=int, default=2, choices=[2, 4])
    s.set_defaults(fn=cmd_ber)

    s = sub.add_parser("tj")
    s.add_argument("--rj", help="comma list of RJ rms values [s]")
    s.add_argument("--dj", help="comma list of DJ pp values [s]")
    s.add_argument("--ber", type=float, default=1e-12)
    s.add_argument("--ui", type=num)
    s.set_defaults(fn=cmd_tj)

    s = sub.add_parser("eye")
    s.add_argument("--cursors", required=True, help='pulse response at UI spacing, e.g. "0.02,0.45,0.2,0.08,0.03"')
    s.add_argument("--main", type=int, help="index of the main cursor (default: largest)")
    s.add_argument("--ffe", help='TX FFE taps, e.g. "-0.1,0.7,-0.2"')
    s.add_argument("--ffe-main", type=int)
    s.add_argument("--dfe", type=int, default=0, help="number of DFE taps (cancel first N post-cursors)")
    s.add_argument("--dfe-max", type=num, help="max DFE tap magnitude as a fraction of h0")
    s.add_argument("--sigma", type=num)
    s.add_argument("--offset", type=num, default=0.0)
    s.add_argument("--pam", type=int, default=2, choices=[2, 4])
    s.set_defaults(fn=cmd_eye)

    s = sub.add_parser("ctle")
    s.add_argument("--design", action="store_true")
    s.add_argument("--fnyq", type=num)
    s.add_argument("--peaking-db", type=num)
    s.add_argument("--dc-gain-db", type=num, default=0.0)
    s.add_argument("--fp2-ratio", type=num, default=1.5)
    s.add_argument("--fp1-ratio", type=num, default=1.0)
    s.add_argument("--gm", type=num)
    s.add_argument("--rs", type=num)
    s.add_argument("--cs", type=num)
    s.add_argument("--rd", type=num)
    s.add_argument("--cl", type=num)
    s.add_argument("--gmid", type=num, default=10.0)
    s.add_argument("--vdd", type=num)
    s.add_argument("--gmgds", type=num, default=0.0, help="short-channel intrinsic gain gm/gds of input pair (0 = ideal)")
    s.add_argument("--cdd", type=num, default=0.0, help="per-side drain self-loading + wire capacitance added to CL [F]")
    s.add_argument("--ctail", type=num, default=0.0, help="per-side tail current-sink drain capacitance on source node [F]")
    s.set_defaults(fn=cmd_ctle)

    s = sub.add_parser("tcoil")
    s.add_argument("--c", type=num, required=True)
    s.add_argument("--r", type=num, default=50.0)
    s.add_argument("--zeta", type=num, default=0.866)
    s.add_argument("--f", type=num, help="frequency for the return-loss estimate")
    s.set_defaults(fn=cmd_tcoil)

    s = sub.add_parser("txdrv")
    s.add_argument("--type", choices=["sst", "cml"], required=True)
    s.add_argument("--vppd", type=num, required=True, help="differential peak-to-peak swing at the pad [V]")
    s.add_argument("--z0", type=num, default=50.0)
    s.add_argument("--vdd", type=num)
    s.add_argument("--taps", help='FFE taps, e.g. "-0.1,0.7,-0.2"')
    s.add_argument("--slices", type=int)
    s.add_argument("--cpad", type=num)
    s.add_argument("--baud", type=num)
    s.set_defaults(fn=cmd_txdrv)

    s = sub.add_parser("pll")
    s.add_argument("--design", action="store_true")
    s.add_argument("--dual-path", action="store_true", help="dual-path (split Kp/Ki) PLL (separate proportional and integral VCO ports)")
    s.add_argument("--fc", type=num)
    s.add_argument("--pm", type=num, default=60.0)
    s.add_argument("--kvco", type=num, help="Hz/V (or integral Kvco_I in --dual-path mode)")
    s.add_argument("--kvco-p", type=num, help="proportional VCO port gain Kvco_P [Hz/V] (--dual-path)")
    s.add_argument("--icp", type=num, help="CP current [A] (or I_KP in --dual-path)")
    s.add_argument("--iki", type=num, help="integral CP current I_KI [A] (--dual-path)")
    s.add_argument("--n", type=num)
    s.add_argument("--r", type=num)
    s.add_argument("--c1", type=num)
    s.add_argument("--c2", type=num)
    s.add_argument("--r-rip", type=num, help="post-integrator glitch R [Ohm] (--dual-path)")
    s.add_argument("--c-rip", type=num, help="post-integrator glitch C [F] (--dual-path)")
    s.add_argument("--fref", type=num)
    s.add_argument("--vco-pn", help="noise budget: CSV freq,l_dbc of the free-running VCO at the output frequency")
    s.add_argument("--inband", type=float, help="noise budget: in-band floor at the output [dBc/Hz] (reference, CP, divider, x N^2)")
    s.add_argument("--fout", type=num, help="output frequency (default N x fref)")
    s.add_argument("--f1", type=num, help="jitter integration start")
    s.add_argument("--f2", type=num, help="jitter integration stop")
    s.add_argument("--csv-out", help="write the closed-loop phase noise as freq,l_dbc")
    s.set_defaults(fn=cmd_pll)

    s = sub.add_parser("cdr")
    s.add_argument("--kp", type=num, required=True, help="phase step per vote [UI]")
    s.add_argument("--ki", type=num, default=0.0, help="frequency-register step per vote [UI/update]")
    s.add_argument("--baud", type=num, required=True)
    s.add_argument("--decim", type=num, default=1.0, help="UI per loop update (M)")
    s.add_argument("--latency", type=num, default=2.0, help="loop latency in updates (D)")
    s.add_argument("--sigma-ui", type=num, default=0.02, help="rms jitter at the phase detector [UI]")
    s.add_argument("--td", type=num, default=0.5, help="transition density")
    s.add_argument("--pd-gain", type=num, help="override linearized PD gain [votes/UI per UI]")
    s.add_argument("--no-vote-sum", dest="vote_sum", action="store_false",
                   help="majority vote (one +-1 per update) instead of summing M votes")
    s.set_defaults(fn=cmd_cdr)

    s = sub.add_parser("lin")
    s.add_argument("csv", help="columns vin,vout")
    s.add_argument("--amp", type=num, help="input amplitude (pk, differential) for HD3/THD")
    s.set_defaults(fn=cmd_lin)

    s = sub.add_parser("rlm")
    s.add_argument("--levels", required=True, help='four levels, e.g. "-0.3,-0.1,0.1,0.3" or -0.3 -0.1 0.1 0.3')
    s.add_argument("--min", type=num, default=0.95)
    s.set_defaults(fn=cmd_rlm)

    s = sub.add_parser("sevref")
    s.add_argument("--vddq", type=num, required=True)
    s.add_argument("--ron", type=num, required=True)
    s.add_argument("--rtt", type=num, required=True)
    s.add_argument("--term", choices=["vddq", "vss", "ct"], default="vddq")
    s.add_argument("--slew", type=num, help="input edge slew at the crossing [V/s]")
    s.set_defaults(fn=cmd_sevref)

    s = sub.add_parser("s4p")
    s.add_argument("file", help="Touchstone .s2p or .s4p file")
    s.add_argument("--ports", type=int, choices=[2, 4], help="override port count if extension is non-standard")
    s.add_argument("--pair", help='confirmed 1-based port order TX+,TX-,RX+,RX- (e.g. "1,2,3,4" or "1,3,2,4")')
    s.add_argument("--baud", type=num, help="symbol rate [Bd] -> evaluates Nyquist at baud/2 (PAM4: give symbol rate, not bit rate)")
    s.add_argument("--ctle-gm", type=num, help="optional CTLE input gm [S] for cascaded transfer estimate")
    s.add_argument("--ctle-rs", type=num, help="CTLE degeneration R_S [Ohm]")
    s.add_argument("--ctle-cs", type=num, help="CTLE degeneration C_S [F]")
    s.add_argument("--ctle-rd", type=num, help="CTLE load R_D per side [Ohm]")
    s.add_argument("--ctle-cl", type=num, help="CTLE load C_L per side [F]")
    s.set_defaults(fn=cmd_s4p)

    s = sub.add_parser("mmse")
    s.add_argument("--cursors", required=True, help='channel pulse response cursors, e.g. "0.03,0.22,0.18,0.12,0.08,0.05"')
    s.add_argument("--main", type=int, help="index of main cursor h0 (default: largest)")
    s.add_argument("--ffe-taps", type=int, default=15, help="number of RX FFE taps")
    s.add_argument("--ffe-pre", type=int, default=3, help="number of pre-cursor FFE taps")
    s.add_argument("--dfe-taps", type=int, default=1, help="number of post-FFE DFE taps")
    s.add_argument("--snr-db", type=num, default=28.0, help="input pulse-energy-to-noise SNR [dB] (ignored if --sigma given)")
    s.add_argument("--sigma", type=num, help="input white noise rms before FFE")
    s.add_argument("--pam", type=int, default=4, choices=[2, 4, 6, 8])
    s.add_argument("--alpha", type=num, default=0.0, help="Partial-Response (1 + alpha*D) + MLSD coefficient (e.g. 0.7 or 1.0)")
    s.set_defaults(fn=cmd_mmse)

    s = sub.add_parser("tiadc")
    s.add_argument("--baud", type=num, required=True, help="symbol rate [Bd] (e.g. 56G for 112G PAM4, 112G for 224G PAM4)")
    s.add_argument("--ways", type=num, default=64, help="interleaving factor M (e.g. 32, 64)")
    s.add_argument("--bits", type=num, default=6, help="SAR slice resolution [bits]")
    s.add_argument("--vfs", type=num, default=0.6, help="ADC differential full-scale pk-pk range [V]")
    s.add_argument("--vn-rms", type=num, default=1.2e-3, help="AFE + ADC input thermal noise rms [V]")
    s.add_argument("--rj", type=num, default=70e-15, help="sampling clock RJ rms [s]")
    s.add_argument("--skew", type=num, default=60e-15, help="residual TI slice-to-slice timing skew rms [s]")
    s.add_argument("--gain-err", type=num, default=0.005, help="residual TI slice relative gain mismatch rms (0.005 = 0.5%%)")
    s.add_argument("--offset", type=num, default=1e-3, help="residual TI slice offset rms [V]")
    s.add_argument("--fin", type=num, help="evaluation input frequency [Hz] (default: Nyquist baud/2)")
    s.set_defaults(fn=cmd_tiadc)

    s = sub.add_parser("sspll")
    s.add_argument("--fout", type=num, required=True, help="PLL / clock frequency [Hz] (e.g. 28G quarter-rate for 224G PAM4)")
    s.add_argument("--fref", type=num, default=156.25e6, help="reference clock frequency [Hz]")
    s.add_argument("--fc", type=num, default=3e6, help="SSPLL loop bandwidth [Hz]")
    s.add_argument("--vco-pn-1m", type=float, default=-110.0, help="free-running VCO phase noise at 1 MHz offset [dBc/Hz]")
    s.add_argument("--csam", type=num, default=80e-15, help="SSPD sampling capacitance [F]")
    s.add_argument("--vsw", type=num, default=0.8, help="sampled VCO peak amplitude [V]")
    s.add_argument("--ref-pn", type=float, default=-162.0, help="reference clock phase noise floor at 1 MHz [dBc/Hz] (still multiplied by N^2!)")
    s.add_argument("--cp-1m-ref-dbc", type=float, default=-142.0, help="input-referred CP/PFD floor of a classic divider PLL [dBc/Hz]")
    s.add_argument("--buf-stages", type=int, default=4, help="number of cascaded clock distribution buffers")
    s.add_argument("--jtf-peak-db", type=num, default=0.8, help="high-frequency JTF peaking per buffer stage [dB]")
    s.add_argument("--cdr-bw", type=num, default=4e6, help="RX CDR jitter-tracking high-pass corner [Hz]")
    s.add_argument("--iq-err-deg", type=num, default=0.5, help="residual quadrature phase error [deg]")
    s.add_argument("--power", type=num, help="PLL power [W] for FoM")
    s.add_argument("--temp", type=num, default=27.0)
    s.set_defaults(fn=cmd_sspll)

    s = sub.add_parser("fracpll")
    s.add_argument("--fout", type=num, required=True, help="fractional-N output frequency [Hz] (e.g. 12.3G)")
    s.add_argument("--fref", type=num, default=125e6, help="reference XO frequency [Hz]")
    s.add_argument("--fc", type=num, default=2e6, help="PLL closed-loop bandwidth [Hz]")
    s.add_argument("--dsm-order", type=int, choices=[1, 2, 3], default=2, help="DSM order (1=1st-ord, 2=MASH 1-1, 3=MASH 1-1-1)")
    s.add_argument("--dtc-bits", type=int, default=10, help="DTC resolution [bits]")
    s.add_argument("--dtc-phases", type=int, default=1,
                   help="multi-phase DTC range reduction M_ph (1, 2, 4 or 8: number of VCO/divider phases the PD can use)")
    s.add_argument("--dtc-rj", type=num, default=75e-15, help="DTC rms thermal jitter at 1*Tvco full-scale range [s]")
    s.add_argument("--dtc-inl-lsb", type=num, default=0.25, help="residual peak DTC INL after calibration [LSB]")
    s.add_argument("--gain-err", type=num, default=0.0015, help="residual K_dtc gain mismatch fraction (0.0015 = 0.15%%)")
    s.add_argument("--xo-pn", type=float, default=-170.0, help="off-chip crystal oscillator floor [dBc/Hz]")
    s.add_argument("--ref-buf-rj", type=num, default=15e-15, help="on-chip sine-to-square reference buffer rms jitter [s]")
    s.add_argument("--double-sample", action="store_true", help="double-sampling PD: samples rising and falling reference edges (-3 dB)")
    s.add_argument("--ref-sampling", action="store_true", help="reference-sampling PLL: VCO edges sample the XO sine directly (no buffer)")
    s.add_argument("--cascaded", action="store_true", help="two-stage cascaded PLL with a shared DSM (no DTC)")
    s.add_argument("--vco-pn-1m", type=float, default=-116.0, help="free-running VCO phase noise @ 1 MHz [dBc/Hz]")
    s.add_argument("--power", type=num, help="total PLL power [W] for FoM_J and FoM_N")
    s.set_defaults(fn=cmd_fracpll)

    s = sub.add_parser("ilcm")
    s.add_argument("--fout", type=num, required=True, help="multiplied output clock frequency [Hz]")
    s.add_argument("--fref", type=num, default=100e6, help="reference injection frequency [Hz]")
    s.add_argument("--beta", type=num, default=0.5, help="injection strength (0..1; 1.0 = ideal MDLL edge replacement)")
    s.add_argument("--ftl-err-ppm", type=num, default=50.0, help="residual free-running VCO frequency error after FTL [ppm]")
    s.add_argument("--comp-inj", action="store_true",
                   help="injection shaped to cancel part of the phase step (complementary pulse in a ring, energy-restoring pulse in an LC tank): "
                        "noticeably lower reference spur (model factor 0.35)")
    s.add_argument("--ref-pn", type=float, default=-166.0, help="reference phase noise floor [dBc/Hz]")
    s.add_argument("--vco-pn-1m", type=float, default=-96.0, help="free-running VCO phase noise @ 1 MHz [dBc/Hz] (ring ~ -95, LC ~ -116)")
    s.add_argument("--power", type=num, help="total ILCM/MDLL power [W] for FoM_J and FoM_J+spur")
    s.add_argument("--dll-stages", type=int, help="optional DLL stage count for harmonic/false-lock audit")
    s.add_argument("--td-min", type=num, help="DLL min per-stage delay at FF_cold [s]")
    s.add_argument("--td-max", type=num, help="DLL max per-stage delay at SS_hot [s]")
    s.add_argument("--spine-delay", type=num, help="optional clock-distribution insertion delay [s] for PSIJ check")
    s.add_argument("--vdd-ripple", type=num, help="supply ripple amplitude pk-pk [V]")
    s.add_argument("--vov", type=num, default=0.55, help="CMOS buffer effective V_DD - V_T [V]")
    s.add_argument("--psij-cancel-db", type=num, default=15.0, help="active feedforward PSIJ cancellation [dB]")
    s.set_defaults(fn=cmd_ilcm)

    s = sub.add_parser("cdrpi")
    s.add_argument("--baud", type=num, required=True, help="symbol rate [Bd] (e.g. 56G for 112G PAM4)")
    s.add_argument("--fclk", type=num, help="PI input clock frequency [Hz] (default: baud/2)")
    s.add_argument("--kp", type=num, default=2e-4, help="proportional step per vote [UI]")
    s.add_argument("--ki", type=num, default=3e-7, help="integral step per vote [UI/update]")
    s.add_argument("--decim", type=num, default=32.0, help="UI per digital update (M)")
    s.add_argument("--latency", type=num, default=4.0, help="digital pipeline latency in updates (D_dig)")
    s.add_argument("--prop-latency-ui", type=num, help="direct-proportional hybrid path latency [UI] (e.g. 2 UI)")
    s.add_argument("--retimer-atten-db", type=num, default=0.0,
                   help="jitter-attenuating retimer: JTRAN attenuation from subtracting the recovered low-frequency phase [dB]")
    s.add_argument("--sigma-ui", type=num, default=0.025, help="rms random jitter at PD [UI]")
    s.add_argument("--eye-margin-ui", type=num, default=0.30, help="intrinsic high-frequency eye timing margin [UIpp]")
    s.add_argument("--pam", type=int, choices=[2, 4], default=4)
    s.add_argument("--pam4-filter", choices=["all", "symmetric-only", "symmetric+unambiguous", "all-deskewed"],
                   default="symmetric+unambiguous",
                   help="PAM4 edge-transition filter for the phase detector. "
                        "all: every transition (skewed ones add pattern-dependent jitter, PDJ); "
                        "symmetric-only: only transitions that cross their threshold at mid-UI (no PDJ, fewest votes); "
                        "symmetric+unambiguous: the symmetric ones plus the skewed votes whose direction is unambiguous (default); "
                        "all-deskewed: every transition with its skew removed (idealised bound: full density, no PDJ)")
    s.add_argument("--td", type=num, default=0.5, help="NRZ transition density")
    s.add_argument("--no-vote-sum", dest="vote_sum", action="store_false")
    s.add_argument("--pi-mode", choices=["cml4", "cml8", "cmos4", "integrating4"], default="integrating4",
                   help="PI type: 4- or 8-phase linear CML, 4-phase CMOS inverter, or 4-phase integrating (slope-based)")
    s.add_argument("--pi-bits", type=int, default=7, help="PI resolution per 360-deg clock period [bits]")
    s.add_argument("--iq-err-deg", type=num, default=0.5, help="quadrature spacing error at PI input [deg]")
    s.add_argument("--ppm", type=num, default=200.0, help="frequency offset for rotation spur calculation [ppm]")
    s.set_defaults(fn=cmd_cdrpi)

    a = p.parse_args(join_list_args(sys.argv[1:] if argv is None else list(argv)))
    a.fn(a)


if __name__ == "__main__":
    main()
