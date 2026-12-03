#!/usr/bin/env python3
"""Zero-dependency high-resolution lossless PNG waveform, Bode/phase-noise, histogram,
and 2D persistence eye-diagram renderer for Spectre PSF (.raw) and CSV files.

Designed as the primary non-intrusive visual inspection engine alongside `export_view_image.py`:
renders crisp lossless PNGs directly from simulation data in milliseconds without opening ViVA
or hijacking the user's VNC desktop, so multimodal AI agents can inspect waveforms and high-UI-count
NRZ/PAM4 eye diagrams via `read` (and optionally display them via `browser.tabs.open({ path })`).

Subcommands:
  eye   2D color-density persistence eye diagram (NRZ / PAM4) with auto-centering, EH/EW & mask
  tran  Multi-panel stacked time-domain oscilloscope plot (; separates panels, , overlays traces)
  bode  Log-frequency plot for AC Bode (Gain/Phase), pnoise L(df) [dBc/Hz], or S-parameters
  hist  Monte Carlo / mismatch / corner histogram with Gaussian fit, +/-3*sigma & spec limits
"""
from __future__ import annotations

import argparse
import csv
import math
import struct
import sys
import zlib
from pathlib import Path
from typing import Iterable

# ---------------------------------------------------------------------------
# Compact 5x7 full printable ASCII bitmap font (codes 32..126)
# Each glyph is 5 columns (LSB = top row 0 .. bit 6 = bottom row 6)
# ---------------------------------------------------------------------------
_FONT_5X7: dict[str, tuple[int, int, int, int, int]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x00, 0x00, 0x5F, 0x00, 0x00),
    '"': (0x00, 0x07, 0x00, 0x07, 0x00),
    "#": (0x14, 0x7F, 0x14, 0x7F, 0x14),
    "$": (0x24, 0x2A, 0x7F, 0x2A, 0x12),
    "%": (0x23, 0x13, 0x08, 0x64, 0x62),
    "&": (0x36, 0x49, 0x55, 0x22, 0x50),
    "'": (0x00, 0x05, 0x03, 0x00, 0x00),
    "(": (0x00, 0x1C, 0x22, 0x41, 0x00),
    ")": (0x00, 0x41, 0x22, 0x1C, 0x00),
    "*": (0x14, 0x08, 0x3E, 0x08, 0x14),
    "+": (0x08, 0x08, 0x3E, 0x08, 0x08),
    ",": (0x00, 0x50, 0x30, 0x00, 0x00),
    "-": (0x08, 0x08, 0x08, 0x08, 0x08),
    ".": (0x00, 0x60, 0x60, 0x00, 0x00),
    "/": (0x20, 0x10, 0x08, 0x04, 0x02),
    "0": (0x3E, 0x51, 0x49, 0x45, 0x3E),
    "1": (0x00, 0x42, 0x7F, 0x40, 0x00),
    "2": (0x42, 0x61, 0x51, 0x49, 0x46),
    "3": (0x21, 0x41, 0x45, 0x4B, 0x31),
    "4": (0x18, 0x14, 0x12, 0x7F, 0x10),
    "5": (0x27, 0x45, 0x45, 0x45, 0x39),
    "6": (0x3C, 0x4A, 0x49, 0x49, 0x30),
    "7": (0x01, 0x71, 0x09, 0x05, 0x03),
    "8": (0x36, 0x49, 0x49, 0x49, 0x36),
    "9": (0x06, 0x49, 0x49, 0x29, 0x1E),
    ":": (0x00, 0x36, 0x36, 0x00, 0x00),
    ";": (0x00, 0x56, 0x36, 0x00, 0x00),
    "<": (0x08, 0x14, 0x22, 0x41, 0x00),
    "=": (0x14, 0x14, 0x14, 0x14, 0x14),
    ">": (0x00, 0x41, 0x22, 0x14, 0x08),
    "?": (0x02, 0x01, 0x51, 0x09, 0x06),
    "@": (0x32, 0x49, 0x79, 0x41, 0x3E),
    "A": (0x7E, 0x11, 0x11, 0x11, 0x7E),
    "B": (0x7F, 0x49, 0x49, 0x49, 0x36),
    "C": (0x3E, 0x41, 0x41, 0x41, 0x22),
    "D": (0x7F, 0x41, 0x41, 0x22, 0x1C),
    "E": (0x7F, 0x49, 0x49, 0x49, 0x41),
    "F": (0x7F, 0x09, 0x09, 0x09, 0x01),
    "G": (0x3E, 0x41, 0x49, 0x49, 0x7A),
    "H": (0x7F, 0x08, 0x08, 0x08, 0x7F),
    "I": (0x00, 0x41, 0x7F, 0x41, 0x00),
    "J": (0x20, 0x40, 0x41, 0x3F, 0x01),
    "K": (0x7F, 0x08, 0x14, 0x22, 0x41),
    "L": (0x7F, 0x40, 0x40, 0x40, 0x40),
    "M": (0x7F, 0x02, 0x0C, 0x02, 0x7F),
    "N": (0x7F, 0x04, 0x08, 0x10, 0x7F),
    "O": (0x3E, 0x41, 0x41, 0x41, 0x3E),
    "P": (0x7F, 0x09, 0x09, 0x09, 0x06),
    "Q": (0x3E, 0x41, 0x51, 0x21, 0x5E),
    "R": (0x7F, 0x09, 0x19, 0x29, 0x46),
    "S": (0x46, 0x49, 0x49, 0x49, 0x31),
    "T": (0x01, 0x01, 0x7F, 0x01, 0x01),
    "U": (0x3F, 0x40, 0x40, 0x40, 0x3F),
    "V": (0x1F, 0x20, 0x40, 0x20, 0x1F),
    "W": (0x3F, 0x40, 0x38, 0x40, 0x3F),
    "X": (0x63, 0x14, 0x08, 0x14, 0x63),
    "Y": (0x07, 0x08, 0x70, 0x08, 0x07),
    "Z": (0x61, 0x51, 0x49, 0x45, 0x43),
    "[": (0x00, 0x7F, 0x41, 0x41, 0x00),
    "\\": (0x02, 0x04, 0x08, 0x10, 0x20),
    "]": (0x00, 0x41, 0x41, 0x7F, 0x00),
    "^": (0x04, 0x02, 0x01, 0x02, 0x04),
    "_": (0x40, 0x40, 0x40, 0x40, 0x40),
    "`": (0x00, 0x01, 0x02, 0x04, 0x00),
    "a": (0x20, 0x54, 0x54, 0x54, 0x78),
    "b": (0x7F, 0x48, 0x44, 0x44, 0x38),
    "c": (0x38, 0x44, 0x44, 0x44, 0x20),
    "d": (0x38, 0x44, 0x44, 0x48, 0x7F),
    "e": (0x38, 0x54, 0x54, 0x54, 0x18),
    "f": (0x08, 0x7E, 0x09, 0x01, 0x02),
    "g": (0x0C, 0x52, 0x52, 0x52, 0x3E),
    "h": (0x7F, 0x08, 0x04, 0x04, 0x78),
    "i": (0x00, 0x44, 0x7D, 0x40, 0x00),
    "j": (0x20, 0x40, 0x44, 0x3D, 0x00),
    "k": (0x7F, 0x10, 0x28, 0x44, 0x00),
    "l": (0x00, 0x41, 0x7F, 0x40, 0x00),
    "m": (0x7C, 0x04, 0x18, 0x04, 0x78),
    "n": (0x7C, 0x08, 0x04, 0x04, 0x78),
    "o": (0x38, 0x44, 0x44, 0x44, 0x38),
    "p": (0x7C, 0x14, 0x14, 0x14, 0x08),
    "q": (0x08, 0x14, 0x14, 0x18, 0x7C),
    "r": (0x7C, 0x08, 0x04, 0x04, 0x08),
    "s": (0x48, 0x54, 0x54, 0x54, 0x20),
    "t": (0x04, 0x3F, 0x44, 0x40, 0x20),
    "u": (0x3C, 0x40, 0x40, 0x20, 0x7C),
    "v": (0x1C, 0x20, 0x40, 0x20, 0x1C),
    "w": (0x3C, 0x40, 0x30, 0x40, 0x3C),
    "x": (0x44, 0x28, 0x10, 0x28, 0x44),
    "y": (0x0C, 0x50, 0x50, 0x50, 0x3C),
    "z": (0x44, 0x64, 0x54, 0x4C, 0x44),
    "{": (0x00, 0x08, 0x36, 0x41, 0x00),
    "|": (0x00, 0x00, 0x7F, 0x00, 0x00),
    "}": (0x00, 0x41, 0x36, 0x08, 0x00),
    "~": (0x08, 0x04, 0x08, 0x10, 0x08),
}

THEMES = {
    "dark": {
        "bg": (14, 17, 24),
        "panel": (22, 27, 38),
        "border": (95, 110, 135),
        "grid": (44, 54, 72),
        "fg": (235, 240, 248),
        "muted": (165, 178, 198),
        "traces": [
            (0, 224, 255),    # cyan
            (255, 184, 28),   # amber
            (80, 250, 123),   # green
            (255, 105, 180),  # magenta
            (168, 130, 255),  # violet
            (255, 95, 86),    # coral
        ],
        "mask": (255, 75, 90),
    },
    "paper": {
        "bg": (255, 255, 255),
        "panel": (250, 251, 253),
        "border": (45, 52, 64),
        "grid": (214, 220, 230),
        "fg": (20, 24, 32),
        "muted": (85, 95, 112),
        "traces": [
            (0, 92, 197),     # IEEE blue
            (215, 58, 73),    # crimson
            (24, 134, 75),    # emerald
            (138, 63, 252),   # purple
            (217, 119, 6),    # ochre
            (15, 118, 110),   # teal
        ],
        "mask": (210, 30, 45),
    },
}


def parse_si(s: str | float) -> float:
    if isinstance(s, (int, float)):
        return float(s)
    st = str(s).strip()
    sfx = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
    if st and st[-1] in sfx:
        return float(st[:-1]) * sfx[st[-1]]
    return float(st)


def fmt_si(v: float, unit: str = "") -> str:
    av = abs(v)
    if av == 0:
        return f"0{unit}"
    for scale, pfx in [(1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")]:
        if av >= scale * 0.999:
            val = v / scale
            s = f"{val:.3g}"
            return f"{s} {pfx}{unit}".strip()
    return f"{v:.3e} {unit}".strip()


class Canvas:
    """Pure-Python RGB raster canvas with thick anti-aliased lines, text, and lossless PNG writer."""

    def __init__(self, width: int, height: int, bg: tuple[int, int, int]):
        self.w = int(width)
        self.h = int(height)
        self.buf = bytearray(bytes(bg) * (self.w * self.h))

    def set_px(self, x: int, y: int, color: tuple[int, int, int], alpha: float = 1.0) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            idx = (y * self.w + x) * 3
            if alpha >= 0.999:
                self.buf[idx] = color[0]
                self.buf[idx + 1] = color[1]
                self.buf[idx + 2] = color[2]
            elif alpha > 0.001:
                ia = 1.0 - alpha
                self.buf[idx] = int(self.buf[idx] * ia + color[0] * alpha)
                self.buf[idx + 1] = int(self.buf[idx + 1] * ia + color[1] * alpha)
                self.buf[idx + 2] = int(self.buf[idx + 2] * ia + color[2] * alpha)

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]) -> None:
        xa, xb = max(0, min(x0, x1)), min(self.w - 1, max(x0, x1))
        ya, yb = max(0, min(y0, y1)), min(self.h - 1, max(y0, y1))
        if xa > xb or ya > yb:
            return
        row_bytes = bytes(color) * (xb - xa + 1)
        span = (xb - xa + 1) * 3
        w3 = self.w * 3
        for y in range(ya, yb + 1):
            i0 = y * w3 + xa * 3
            self.buf[i0:i0 + span] = row_bytes

    def rect(self, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int], thickness: int = 1) -> None:
        for t in range(thickness):
            self.line(x0 + t, y0 + t, x1 - t, y0 + t, color, 1.0)
            self.line(x0 + t, y1 - t, x1 - t, y1 - t, color, 1.0)
            self.line(x0 + t, y0 + t, x0 + t, y1 - t, color, 1.0)
            self.line(x1 - t, y0 + t, x1 - t, y1 - t, color, 1.0)

    def dashed_hline(self, x0: int, x1: int, y: int, color: tuple[int, int, int], dash: int = 5, gap: int = 4) -> None:
        if not (0 <= y < self.h):
            return
        x = min(x0, x1)
        xe = max(x0, x1)
        while x <= xe:
            for k in range(min(dash, xe - x + 1)):
                self.set_px(x + k, y, color, 0.85)
            x += dash + gap

    def dashed_vline(self, x: int, y0: int, y1: int, color: tuple[int, int, int], dash: int = 5, gap: int = 4) -> None:
        if not (0 <= x < self.w):
            return
        y = min(y0, y1)
        ye = max(y0, y1)
        while y <= ye:
            for k in range(min(dash, ye - y + 1)):
                self.set_px(x, y + k, color, 0.85)
            y += dash + gap

    def line(self, x0: float, y0: float, x1: float, y1: float, color: tuple[int, int, int], width: float = 1.8) -> None:
        dx = x1 - x0
        dy = y1 - y0
        steps = int(max(abs(dx), abs(dy)))
        if steps == 0:
            self.set_px(int(round(x0)), int(round(y0)), color, 1.0)
            return
        sx = dx / steps
        sy = dy / steps
        r_half = max(0.0, 0.5 * (width - 1.0))
        x, y = x0, y0
        if r_half <= 0.15:
            for _ in range(steps + 1):
                self.set_px(int(round(x)), int(round(y)), color, 1.0)
                x += sx
                y += sy
        else:
            steep = abs(dy) > abs(dx)
            for _ in range(steps + 1):
                ix, iy = int(round(x)), int(round(y))
                self.set_px(ix, iy, color, 1.0)
                if steep:
                    self.set_px(ix - 1, iy, color, 0.55)
                    self.set_px(ix + 1, iy, color, 0.55)
                else:
                    self.set_px(ix, iy - 1, color, 0.55)
                    self.set_px(ix, iy + 1, color, 0.55)
                x += sx
                y += sy

    def text(self, x: int, y: int, s: str, color: tuple[int, int, int], scale: int = 2, align: str = "left") -> None:
        clean = "".join(ch if ch in _FONT_5X7 else "?" for ch in str(s))
        tw = len(clean) * 6 * scale - scale
        if align == "center":
            x -= tw // 2
        elif align == "right":
            x -= tw
        cx = x
        for ch in clean:
            cols = _FONT_5X7[ch]
            for c_idx, bits in enumerate(cols):
                if bits:
                    for r_idx in range(7):
                        if (bits >> r_idx) & 1:
                            for dy in range(scale):
                                for dx in range(scale):
                                    self.set_px(cx + c_idx * scale + dx, y + r_idx * scale + dy, color, 1.0)
            cx += 6 * scale

    def save_png(self, out_path: str | Path) -> Path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        w3 = self.w * 3
        raw = bytearray((w3 + 1) * self.h)
        for y in range(self.h):
            dst = y * (w3 + 1)
            raw[dst] = 0  # filter type 0 (None)
            src = y * w3
            raw[dst + 1:dst + 1 + w3] = self.buf[src:src + w3]

        def chunk(tag: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        idat = zlib.compress(bytes(raw), level=6)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
        p.write_bytes(png)
        return p


# ---------------------------------------------------------------------------
# Universal Data Loader: CSV or Spectre PSF (.raw directory / ASCII PSF file)
# ---------------------------------------------------------------------------
def load_columns(src: str | Path, result_glob: str = "*.tran*") -> tuple[list[str], dict[str, list[float]]]:
    p = Path(src)
    if p.is_dir() or p.suffix.lower() not in {".csv", ".tsv"}:
        # Try Virtuoso-Bridge PSF reader first
        raw_file = p
        if p.is_dir():
            cands = sorted(p.glob(result_glob)) or sorted(p.glob("*"))
            cands = [f for f in cands if f.is_file() and f.name not in {"logFile", "artistLogFile"}]
            if not cands:
                raise FileNotFoundError(f"No PSF result file matching {result_glob} inside {p}")
            raw_file = cands[0]
        try:
            import vb_helpers as _vb
            _vb.ensure_bridge_importable()
            from virtuoso_bridge.spectre.psf import read_psf_ascii
            d = read_psf_ascii(raw_file)
            cols = {}
            for k, v in d.items():
                if isinstance(v, list) and v:
                    cols[k] = _vb.to_real_list(v)
            names = list(cols.keys())
            return names, cols
        except Exception as exc:
            raise RuntimeError(f"Failed to read PSF {raw_file}: {exc}") from exc

    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.reader(fh) if r and not r[0].lstrip().startswith("#")]
    if len(rows) < 2:
        raise ValueError(f"CSV {p} has fewer than 2 rows")
    headers = [h.strip() for h in rows[0]]
    cols: dict[str, list[float]] = {h: [] for h in headers}
    for r in rows[1:]:
        if len(r) < len(headers):
            continue
        try:
            vals = [float(r[i]) for i in range(len(headers))]
        except ValueError:
            continue
        for h, val in zip(headers, vals):
            cols[h].append(val)
    return headers, cols


def _nice_ticks(vmin: float, vmax: float, n: int = 5) -> list[float]:
    if not math.isfinite(vmin) or not math.isfinite(vmax) or abs(vmax - vmin) < 1e-30:
        return [vmin]
    span = vmax - vmin
    raw_step = span / max(1, n)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    step = (1.0 if norm < 1.5 else 2.0 if norm < 3.5 else 5.0 if norm < 7.5 else 10.0) * mag
    start = math.ceil(vmin / step - 1e-9) * step
    ticks = []
    cur = start
    while cur <= vmax + 1e-9 * step and len(ticks) < 20:
        ticks.append(0.0 if abs(cur) < 1e-12 * step else cur)
        cur += step
    return ticks or [vmin, vmax]


def _persistence_color(norm_val: float, dark: bool) -> tuple[int, int, int]:
    """Oscilloscope persistence colormap (0..1 gamma-compressed hit density)."""
    u = max(0.0, min(1.0, norm_val ** 0.52))
    if dark:
        stops = [
            (0.00, (18, 34, 88)),
            (0.25, (0, 168, 232)),
            (0.55, (64, 236, 120)),
            (0.80, (255, 220, 40)),
            (1.00, (255, 255, 255)),
        ]
    else:
        stops = [
            (0.00, (195, 218, 250)),
            (0.30, (48, 118, 224)),
            (0.65, (124, 58, 237)),
            (0.88, (220, 38, 38)),
            (1.00, (120, 10, 20)),
        ]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if u <= t1:
            f = (u - t0) / max(t1 - t0, 1e-9)
            return (
                int(c0[0] + f * (c1[0] - c0[0])),
                int(c0[1] + f * (c1[1] - c0[1])),
                int(c0[2] + f * (c1[2] - c0[2])),
            )
    return stops[-1][1]


# ---------------------------------------------------------------------------
# 1. EYE DIAGRAM MODE (2D Color-Density Persistence, NRZ & PAM4, Auto-Centered)
# ---------------------------------------------------------------------------
def cmd_eye(a) -> int:
    th = THEMES[a.theme]
    dark = a.theme == "dark"
    headers, cols = load_columns(a.src)
    t_col = a.x or ("time" if "time" in cols else headers[0])
    t = cols[t_col]

    # Support differential `CK_I-CK_Q` or single column
    if "-" in a.signal and a.signal not in cols:
        p_nm, n_nm = a.signal.split("-", 1)
        y = [vp - vn for vp, vn in zip(cols[p_nm.strip()], cols[n_nm.strip()])]
    else:
        y = cols[a.signal]

    t_start = parse_si(a.t_start) if a.t_start else t[0]
    pts = [(ti, yi) for ti, yi in zip(t, y) if ti >= t_start]
    if len(pts) < 8:
        raise ValueError("Not enough waveform samples after --t-start for eye diagram")
    ts = [p[0] for p in pts]
    ys = [p[1] for p in pts]

    # Determine UI (explicit --ui or auto-estimate from threshold crossings)
    v_mid = 0.5 * (min(ys) + max(ys))
    crossings = [
        ts[i] + (v_mid - ys[i]) / (ys[i + 1] - ys[i]) * (ts[i + 1] - ts[i])
        for i in range(len(ts) - 1)
        if (ys[i] < v_mid <= ys[i + 1] or ys[i] >= v_mid > ys[i + 1]) and abs(ys[i + 1] - ys[i]) > 1e-15
    ]
    if a.ui:
        ui = parse_si(a.ui)
    else:
        if len(crossings) < 4:
            raise ValueError("Provide --ui explicitly (fewer than 4 zero crossings found)")
        diffs = sorted(crossings[i + 1] - crossings[i] for i in range(len(crossings) - 1) if crossings[i + 1] > crossings[i])
        # Cycle-slip-free sequential integer UI unwrapping + OLS Golden-CDR refinement!
        ui = sum(diffs[:max(1, len(diffs) // 3)]) / max(1, len(diffs) // 3)
        for _ in range(3):
            ns = [0]
            for k_c in range(1, len(crossings)):
                ns.append(ns[-1] + max(1, int(round((crossings[k_c] - crossings[k_c - 1]) / ui))))
            if ns[-1] > 0:
                n_bar = sum(ns) / len(ns)
                t_bar = sum(crossings) / len(crossings)
                num_ols = sum((nk - n_bar) * (tk - t_bar) for nk, tk in zip(ns, crossings))
                den_ols = sum((nk - n_bar) ** 2 for nk in ns)
                if den_ols > 0:
                    ui = num_ols / den_ols

    # Auto-align phase via circular mean so average transition sits at integer UI (eye wide open at 0.5 & 1.5 UI!)
    if crossings:
        angs = [2.0 * math.pi * ((tc % ui) / ui) for tc in crossings]
        mean_ang = math.atan2(sum(math.sin(a_) for a_ in angs), sum(math.cos(a_) for a_ in angs))
        if mean_ang < 0:
            mean_ang += 2.0 * math.pi
        t_offset = (mean_ang / (2.0 * math.pi)) * ui
    else:
        t_offset = ts[0]

    spans_ui = float(a.spans)
    win_t = spans_ui * ui
    cv = Canvas(a.width, a.height, th["bg"])
    ml, mr, mt, mb = 115, 45, 86, 78
    pw, ph = a.width - ml - mr, a.height - mt - mb
    cv.fill_rect(ml, mt, ml + pw, mt + ph, th["panel"])

    ymin_d, ymax_d = min(ys), max(ys)
    yspan = max(ymax_d - ymin_d, 1e-6)
    ylo, yhi = ymin_d - 0.10 * yspan, ymax_d + 0.10 * yspan

    # Gridlines
    for k in range(int(round(spans_ui * 2)) + 1):
        u_tick = 0.5 * k
        gx = ml + int(round((u_tick / spans_ui) * pw))
        cv.dashed_vline(gx, mt, mt + ph, th["grid"])
        cv.text(gx, mt + ph + 12, f"{u_tick:.1f} UI", th["muted"], scale=2, align="center")
    for yv in _nice_ticks(ylo, yhi, 6):
        gy = mt + ph - int(round((yv - ylo) / (yhi - ylo) * ph))
        cv.dashed_hline(ml, ml + pw, gy, th["grid"])
        cv.text(ml - 10, gy - 7, fmt_si(yv, "V"), th["muted"], scale=2, align="right")

    # Accumulate 2D persistence density grid with sub-step linear interpolation
    dens = [0] * (pw * ph)
    n_ui_folded = int((ts[-1] - ts[0]) / ui)
    for i in range(len(ts) - 1):
        t0, y0 = ts[i] - t_offset, ys[i]
        t1, y1 = ts[i + 1] - t_offset, ys[i + 1]
        dt = t1 - t0
        if dt <= 0:
            continue
        # Sub-interpolate so every pixel column gets hit smoothly; trigger on every 1-UI clock boundary
        # (overlays t and t + k*UI across the multi-UI window, matching a real Keysight/Tektronix UI-triggered DCA!)
        n_sub = max(2, int(math.ceil((dt / win_t) * pw * 1.5)))
        n_trig = max(1, int(round(spans_ui)))
        for s_idx in range(n_sub):
            f = s_idx / n_sub
            t_base = t0 + f * dt
            ym = y0 + f * (y1 - y0)
            iy = ph - 1 - int((ym - ylo) / (yhi - ylo) * (ph - 1))
            if 0 <= iy < ph:
                for tr_k in range(n_trig):
                    tm = (t_base + tr_k * ui) % win_t
                    ix = int((tm / win_t) * (pw - 1))
                    if 0 <= ix < pw:
                        dens[iy * pw + ix] += 1

    max_d = max(dens) if dens else 1
    if max_d > 0:
        for iy in range(ph):
            row_off = iy * pw
            for ix in range(pw):
                cnt = dens[row_off + ix]
                if cnt > 0:
                    col = _persistence_color(cnt / max_d, dark)
                    # Paint 2x2 soft persistence kernel for high-DPI visibility
                    cv.set_px(ml + ix, mt + iy, col, 1.0)
                    cv.set_px(ml + ix + 1, mt + iy, col, 0.55)
                    cv.set_px(ml + ix, mt + iy + 1, col, 0.55)

    # Measure vertical eye opening at 0.5 UI & horizontal eye opening at v_mid
    center_samples = [
        ys[i] for i in range(len(ts))
        if abs((((ts[i] - t_offset) % ui) / ui) - 0.5) <= 0.06
    ]
    if not center_samples:
        # Interpolate at exact (k + 0.5)*ui instants
        k_min = int(math.ceil((ts[0] - t_offset) / ui))
        k_max = int(math.floor((ts[-1] - t_offset) / ui))
        idx_scan = 0
        for k in range(k_min, k_max):
            t_samp = t_offset + (k + 0.5) * ui
            while idx_scan + 1 < len(ts) and ts[idx_scan + 1] < t_samp:
                idx_scan += 1
            if idx_scan + 1 < len(ts) and ts[idx_scan] <= t_samp <= ts[idx_scan + 1]:
                fr = (t_samp - ts[idx_scan]) / max(ts[idx_scan + 1] - ts[idx_scan], 1e-21)
                center_samples.append(ys[idx_scan] + fr * (ys[idx_scan + 1] - ys[idx_scan]))

    eh_str = ""
    if a.pam == 4 and len(center_samples) >= 16:
        cs = sorted(center_samples)
        n4 = len(cs) // 4
        lvls = [sum(cs[q * n4:(q + 1) * n4]) / max(1, n4) for q in range(4)]
        mins = [min(cs[(q + 1) * n4:(q + 2) * n4]) - max(cs[q * n4:(q + 1) * n4]) for q in range(3)]
        v_outer = (lvls[3] - lvls[0]) / 2.0
        rlm = 100.0 * min((lvls[3] - lvls[2]) / max(v_outer / 3, 1e-9),
                          (lvls[2] - lvls[1]) / max(v_outer / 3, 1e-9),
                          (lvls[1] - lvls[0]) / max(v_outer / 3, 1e-9))
        eh_str = f"PAM4 EH=[{fmt_si(mins[0],'V')}, {fmt_si(mins[1],'V')}, {fmt_si(mins[2],'V')}]  RLM~{rlm:.1f}%"
    else:
        hi_s = [v for v in center_samples if v > v_mid]
        lo_s = [v for v in center_samples if v <= v_mid]
        eh = (min(hi_s) - max(lo_s)) if (hi_s and lo_s) else 0.0
        xc_mod = [((tc - t_offset) % ui) / ui for tc in crossings]
        xc_fold = [x - 1.0 if x > 0.5 else x for x in xc_mod]
        tj_ui = (max(xc_fold) - min(xc_fold)) if len(xc_fold) >= 2 else 0.0
        ew_ui = max(0.0, 1.0 - tj_ui)
        eh_str = f"EH = {fmt_si(eh, 'V')}   EW = {ew_ui:.3f} UI ({fmt_si(ew_ui * ui, 's')})   TJ_pp = {tj_ui:.3f} UI"
        # Draw diamond mask at 0.5 UI if >0
        mw_ui = float(a.mask_ui) if a.mask_ui is not None else 0.25 * ew_ui
        mh_v = parse_si(a.mask_v) if a.mask_v is not None else 0.30 * max(eh, 0.0)
        if mw_ui > 0 and mh_v > 0:
            for eye_c in ([0.5, 1.5] if spans_ui >= 1.8 else [0.5]):
                cx_m = ml + int((eye_c / spans_ui) * pw)
                dx_m = int((0.5 * mw_ui / spans_ui) * pw)
                cy_m = mt + ph - int((v_mid - ylo) / (yhi - ylo) * ph)
                dy_m = int((0.5 * mh_v / (yhi - ylo)) * ph)
                pts_m = [(cx_m - dx_m, cy_m), (cx_m, cy_m - dy_m), (cx_m + dx_m, cy_m), (cx_m, cy_m + dy_m)]
                for i_m in range(4):
                    p0, p1 = pts_m[i_m], pts_m[(i_m + 1) % 4]
                    cv.line(p0[0], p0[1], p1[0], p1[1], th["mask"], 2.2)

    cv.rect(ml, mt, ml + pw, mt + ph, th["border"], 2)
    title = a.title or f"2D Persistence Eye Diagram: {a.signal} (UI = {fmt_si(ui, 's')}, {n_ui_folded} UIs folded)"
    cv.text(ml, 22, title, th["fg"], scale=3)
    cv.text(ml, 54, eh_str, th["traces"][0], scale=2)
    cv.text(ml + pw // 2, a.height - 28, f"Normalized Time (1 UI = {fmt_si(ui, 's')}, Rate = {fmt_si(1.0/ui, 'Hz')})", th["fg"], scale=2, align="center")
    out = cv.save_png(a.out)
    print(f"EYE_PNG_SAVED: {out} ({out.stat().st_size} bytes) | {eh_str}")
    return 0


# ---------------------------------------------------------------------------
# 2. TRAN MODE (Multi-Panel Stacked Time-Domain Oscilloscope Plot)
# ---------------------------------------------------------------------------
def cmd_tran(a) -> int:
    th = THEMES[a.theme]
    headers, cols = load_columns(a.src)
    t_col = a.x or ("time" if "time" in cols else headers[0])
    t_all = cols[t_col]
    t0 = parse_si(a.t_start) if a.t_start else t_all[0]
    t1 = parse_si(a.t_stop) if a.t_stop else t_all[-1]
    idxs = [i for i, ti in enumerate(t_all) if t0 <= ti <= t1]
    if len(idxs) < 2:
        raise ValueError("Fewer than 2 samples in [t_start, t_stop]")
    ts = [t_all[i] for i in idxs]

    panels = [
        [s.strip() for s in grp.split(",") if s.strip()]
        for grp in (a.signals.split(";") if a.signals else [",".join(h for h in headers if h != t_col)[:60]])
    ]
    n_pan = len(panels)
    cv = Canvas(a.width, a.height, th["bg"])
    ml, mr, mt, mb, gap_y = 118, 45, 72, 68, 26
    tot_ph = a.height - mt - mb - gap_y * (n_pan - 1)
    ph = max(80, tot_ph // n_pan)
    pw = a.width - ml - mr

    cv.text(ml, 24, a.title or f"Transient Waveforms ({Path(a.src).name})", th["fg"], scale=3)
    xtks = _nice_ticks(ts[0], ts[-1], 6)

    for p_idx, sig_list in enumerate(panels):
        py0 = mt + p_idx * (ph + gap_y)
        cv.fill_rect(ml, py0, ml + pw, py0 + ph, th["panel"])
        vals_all = [cols[s][i] for s in sig_list for i in idxs if s in cols]
        vmin, vmax = min(vals_all), max(vals_all)
        vsp = max(vmax - vmin, 1e-6)
        ylo, yhi = vmin - 0.10 * vsp, vmax + 0.10 * vsp

        for xt in xtks:
            gx = ml + int(round((xt - ts[0]) / max(ts[-1] - ts[0], 1e-30) * pw))
            cv.dashed_vline(gx, py0, py0 + ph, th["grid"])
            if p_idx == n_pan - 1:
                cv.text(gx, py0 + ph + 12, fmt_si(xt, "s"), th["muted"], scale=2, align="center")
        for yt in _nice_ticks(ylo, yhi, 4):
            gy = py0 + ph - int(round((yt - ylo) / (yhi - ylo) * ph))
            cv.dashed_hline(ml, ml + pw, gy, th["grid"])
            cv.text(ml - 10, gy - 7, fmt_si(yt, ""), th["muted"], scale=2, align="right")

        leg_x = ml + 16
        for s_idx, s_nm in enumerate(sig_list):
            if s_nm not in cols:
                continue
            col = th["traces"][(p_idx * 2 + s_idx) % len(th["traces"])]
            ys = [cols[s_nm][i] for i in idxs]
            # Decimate min/max envelope per pixel column when > 3*pw samples so high-freq clocks never alias!
            if len(ts) > pw * 3:
                prev_px = None
                step_b = max(1, len(ts) // pw)
                for b0 in range(0, len(ts), step_b):
                    chunk_t = ts[b0:b0 + step_b]
                    chunk_y = ys[b0:b0 + step_b]
                    px = ml + int(round((chunk_t[len(chunk_t) // 2] - ts[0]) / max(ts[-1] - ts[0], 1e-30) * (pw - 1)))
                    py_lo = py0 + ph - 1 - int(round((min(chunk_y) - ylo) / (yhi - ylo) * (ph - 1)))
                    py_hi = py0 + ph - 1 - int(round((max(chunk_y) - ylo) / (yhi - ylo) * (ph - 1)))
                    cv.line(px, py_hi, px, py_lo, col, 2.0)
                    if prev_px is not None:
                        cv.line(prev_px[0], prev_px[1], px, (py_lo + py_hi) // 2, col, 1.8)
                    prev_px = (px, (py_lo + py_hi) // 2)
            else:
                for k in range(len(ts) - 1):
                    x_a = ml + (ts[k] - ts[0]) / max(ts[-1] - ts[0], 1e-30) * (pw - 1)
                    y_a = py0 + ph - 1 - (ys[k] - ylo) / (yhi - ylo) * (ph - 1)
                    x_b = ml + (ts[k + 1] - ts[0]) / max(ts[-1] - ts[0], 1e-30) * (pw - 1)
                    y_b = py0 + ph - 1 - (ys[k + 1] - ylo) / (yhi - ylo) * (ph - 1)
                    cv.line(x_a, y_a, x_b, y_b, col, 2.2)

            lbl = f"{s_nm} [{fmt_si(min(ys))}..{fmt_si(max(ys))}]"
            cv.fill_rect(leg_x, py0 + 10, leg_x + 18, py0 + 22, col)
            cv.text(leg_x + 24, py0 + 10, lbl, th["fg"], scale=2)
            leg_x += 34 + len(lbl) * 12

        cv.rect(ml, py0, ml + pw, py0 + ph, th["border"], 2)

    cv.text(ml + pw // 2, a.height - 26, "Time [s]", th["fg"], scale=2, align="center")
    out = cv.save_png(a.out)
    print(f"TRAN_PNG_SAVED: {out} ({out.stat().st_size} bytes, {n_pan} panel(s))")
    return 0


# ---------------------------------------------------------------------------
# 3. BODE / PNOISE / LOG-FREQUENCY MODE
# ---------------------------------------------------------------------------
def cmd_bode(a) -> int:
    th = THEMES[a.theme]
    headers, cols = load_columns(a.src, result_glob="*")
    f_col = a.x or ("freq" if "freq" in cols else headers[0])
    fs_raw = cols[f_col]
    valid = [i for i, fv in enumerate(fs_raw) if fv > 0]
    lf = [math.log10(fs_raw[i]) for i in valid]
    y_cols = [s.strip() for s in a.signals.split(",") if s.strip()] if a.signals else [h for h in headers if h != f_col][:2]

    n_pan = len(y_cols) if a.split else 1
    groups = [[c] for c in y_cols] if a.split else [y_cols]

    cv = Canvas(a.width, a.height, th["bg"])
    ml, mr, mt, mb, gap_y = 118, 45, 72, 68, 28
    ph = (a.height - mt - mb - gap_y * (n_pan - 1)) // n_pan
    pw = a.width - ml - mr
    cv.text(ml, 24, a.title or f"Frequency-Domain Plot ({Path(a.src).name})", th["fg"], scale=3)

    d_min, d_max = int(math.floor(min(lf))), int(math.ceil(max(lf)))
    for p_idx, g_cols in enumerate(groups):
        py0 = mt + p_idx * (ph + gap_y)
        cv.fill_rect(ml, py0, ml + pw, py0 + ph, th["panel"])
        ys_all = [cols[c][i] for c in g_cols for i in valid if c in cols]
        vmin, vmax = min(ys_all), max(ys_all)
        vsp = max(vmax - vmin, 1.0)
        ylo, yhi = vmin - 0.08 * vsp, vmax + 0.08 * vsp

        for dec in range(d_min, d_max + 1):
            if min(lf) - 1e-6 <= dec <= max(lf) + 1e-6:
                gx = ml + int(round((dec - min(lf)) / max(max(lf) - min(lf), 1e-9) * pw))
                cv.dashed_vline(gx, py0, py0 + ph, th["grid"])
                if p_idx == n_pan - 1:
                    cv.text(gx, py0 + ph + 12, fmt_si(10.0 ** dec, "Hz"), th["muted"], scale=2, align="center")
        for yt in _nice_ticks(ylo, yhi, 5):
            gy = py0 + ph - int(round((yt - ylo) / (yhi - ylo) * ph))
            cv.dashed_hline(ml, ml + pw, gy, th["grid"])
            cv.text(ml - 10, gy - 7, f"{yt:g}", th["muted"], scale=2, align="right")

        leg_x = ml + 16
        for s_idx, c_nm in enumerate(g_cols):
            col = th["traces"][(p_idx + s_idx) % len(th["traces"])]
            yv = [cols[c_nm][i] for i in valid]
            for k in range(len(lf) - 1):
                xa = ml + (lf[k] - min(lf)) / max(max(lf) - min(lf), 1e-9) * (pw - 1)
                ya = py0 + ph - 1 - (yv[k] - ylo) / (yhi - ylo) * (ph - 1)
                xb = ml + (lf[k + 1] - min(lf)) / max(max(lf) - min(lf), 1e-9) * (pw - 1)
                yb = py0 + ph - 1 - (yv[k + 1] - ylo) / (yhi - ylo) * (ph - 1)
                cv.line(xa, ya, xb, yb, col, 2.5)
            cv.fill_rect(leg_x, py0 + 10, leg_x + 18, py0 + 22, col)
            cv.text(leg_x + 24, py0 + 10, f"{c_nm} [{min(yv):.1f} .. {max(yv):.1f}]", th["fg"], scale=2)
            leg_x += 320

        cv.rect(ml, py0, ml + pw, py0 + ph, th["border"], 2)

    cv.text(ml + pw // 2, a.height - 26, "Frequency [Hz] (log scale)", th["fg"], scale=2, align="center")
    out = cv.save_png(a.out)
    print(f"BODE_PNG_SAVED: {out} ({out.stat().st_size} bytes)")
    return 0


# ---------------------------------------------------------------------------
# 4. HIST MODE (Monte Carlo / Corner Distribution Histogram + Spec Limits)
# ---------------------------------------------------------------------------
def cmd_hist(a) -> int:
    th = THEMES[a.theme]
    headers, cols = load_columns(a.src)
    c_nm = a.col or headers[0]
    vals = cols[c_nm]
    n = len(vals)
    if n < 2:
        raise ValueError("Histogram needs at least 2 samples")
    mu = sum(vals) / n
    sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / max(1, n - 1))
    vmin, vmax = min(vals), max(vals)
    lo_x = min(vmin, mu - 3.5 * sd, a.min if a.min is not None else vmin)
    hi_x = max(vmax, mu + 3.5 * sd, a.max if a.max is not None else vmax)
    sp = max(hi_x - lo_x, 1e-9)
    lo_x, hi_x = lo_x - 0.06 * sp, hi_x + 0.06 * sp

    nb = max(6, int(a.bins))
    bw = (hi_x - lo_x) / nb
    counts = [0] * nb
    for v in vals:
        b = min(nb - 1, max(0, int((v - lo_x) / bw)))
        counts[b] += 1
    max_c = max(counts) * 1.22

    cv = Canvas(a.width, a.height, th["bg"])
    ml, mr, mt, mb = 110, 45, 84, 72
    pw, ph = a.width - ml - mr, a.height - mt - mb
    cv.fill_rect(ml, mt, ml + pw, mt + ph, th["panel"])

    for xt in _nice_ticks(lo_x, hi_x, 6):
        gx = ml + int(round((xt - lo_x) / (hi_x - lo_x) * pw))
        cv.dashed_vline(gx, mt, mt + ph, th["grid"])
        cv.text(gx, mt + ph + 12, f"{xt:.4g}", th["muted"], scale=2, align="center")
    for yt in _nice_ticks(0, max_c, 5):
        gy = mt + ph - int(round(yt / max_c * ph))
        cv.dashed_hline(ml, ml + pw, gy, th["grid"])
        cv.text(ml - 10, gy - 7, f"{yt:g}", th["muted"], scale=2, align="right")

    bar_col = th["traces"][0]
    for b_idx, cnt in enumerate(counts):
        if cnt > 0:
            bx0 = ml + int(round((b_idx * bw) / (hi_x - lo_x) * pw)) + 2
            bx1 = ml + int(round(((b_idx + 1) * bw) / (hi_x - lo_x) * pw)) - 2
            by0 = mt + ph - int(round(cnt / max_c * ph))
            cv.fill_rect(bx0, by0, max(bx0 + 2, bx1), mt + ph - 1, bar_col)

    # Gaussian curve overlay
    if sd > 1e-18:
        g_col = th["traces"][1]
        pts_g = []
        for k in range(201):
            xv = lo_x + (k / 200.0) * (hi_x - lo_x)
            yc = n * bw * math.exp(-0.5 * ((xv - mu) / sd) ** 2) / (sd * math.sqrt(2.0 * math.pi))
            px = ml + (xv - lo_x) / (hi_x - lo_x) * (pw - 1)
            py = mt + ph - 1 - min(1.0, yc / max_c) * (ph - 1)
            pts_g.append((px, py))
        for k in range(len(pts_g) - 1):
            cv.line(pts_g[k][0], pts_g[k][1], pts_g[k + 1][0], pts_g[k + 1][1], g_col, 2.4)

    for lim, lbl in [(a.min, "MIN"), (a.max, "MAX")]:
        if lim is not None and lo_x <= lim <= hi_x:
            lx = ml + int(round((lim - lo_x) / (hi_x - lo_x) * pw))
            cv.line(lx, mt, lx, mt + ph, th["mask"], 2.6)
            cv.text(lx, mt + 8, f"{lbl}={lim:g}", th["mask"], scale=2, align="center")

    cv.rect(ml, mt, ml + pw, mt + ph, th["border"], 2)
    cv.text(ml, 22, a.title or f"Monte Carlo Distribution: {c_nm} (N = {n})", th["fg"], scale=3)
    cv.text(ml, 54, f"mean = {mu:.4g}   sigma = {sd:.4g}   [min..max] = [{vmin:.4g} .. {vmax:.4g}]", th["traces"][1], scale=2)
    cv.text(ml + pw // 2, a.height - 26, c_nm, th["fg"], scale=2, align="center")
    out = cv.save_png(a.out)
    print(f"HIST_PNG_SAVED: {out} ({out.stat().st_size} bytes, N={n}, mean={mu:.4g}, sd={sd:.4g})")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("src", help="Input .csv file or Spectre .raw PSF directory/file")
        sp.add_argument("--out", required=True, help="Output lossless .png path")
        sp.add_argument("--width", type=int, default=1600)
        sp.add_argument("--height", type=int, default=1000)
        sp.add_argument("--theme", choices=["dark", "paper"], default="dark")
        sp.add_argument("--title", help="Custom plot title")

    s = sub.add_parser("eye", help="2D color-density persistence eye diagram (NRZ / PAM4)")
    common(s)
    s.add_argument("--signal", required=True, help="Column name or differential 'OUTP-OUTN'")
    s.add_argument("--x", help="Time column (default: time)")
    s.add_argument("--ui", help="Unit interval in seconds, e.g. 90.909p (auto-estimated if omitted)")
    s.add_argument("--spans", type=float, default=2.0, help="Horizontal span in UIs (default: 2.0)")
    s.add_argument("--t-start", help="Ignore startup transient before this time, e.g. 20n")
    s.add_argument("--pam", choices=[2, 4], type=int, default=2, help="2 for NRZ, 4 for PAM4")
    s.add_argument("--mask-ui", type=float, help="Optional diamond mask width [UI]")
    s.add_argument("--mask-v", help="Optional diamond mask height [V], e.g. 200m")
    s.set_defaults(fn=cmd_eye)

    s = sub.add_parser("tran", help="Multi-panel stacked time-domain oscilloscope plot")
    common(s)
    s.add_argument("--signals", help="';' separates stacked panels, ',' overlays traces, e.g. 'VCTRL;CK_I,CK_Q'")
    s.add_argument("--x", help="Time column (default: time)")
    s.add_argument("--t-start", help="Start time, e.g. 45n")
    s.add_argument("--t-stop", help="Stop time, e.g. 46n")
    s.set_defaults(fn=cmd_tran)

    s = sub.add_parser("bode", help="Log-frequency plot for AC Bode, pnoise L(df), or S-parameters")
    common(s)
    s.add_argument("--signals", help="Comma-separated Y columns, e.g. 'gain_db,phase_deg' or 'l_dbc'")
    s.add_argument("--x", help="Frequency column (default: freq)")
    s.add_argument("--split", action="store_true", help="Put each column in its own stacked panel")
    s.set_defaults(fn=cmd_bode)

    s = sub.add_parser("hist", help="Monte Carlo / mismatch distribution histogram + Gaussian fit")
    common(s)
    s.add_argument("--col", help="Sample column name")
    s.add_argument("--bins", type=int, default=18)
    s.add_argument("--min", type=float, help="Lower spec limit")
    s.add_argument("--max", type=float, help="Upper spec limit")
    s.set_defaults(fn=cmd_hist)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
