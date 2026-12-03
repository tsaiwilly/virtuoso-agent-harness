#!/usr/bin/env python3
"""Find the right section of the skill files without reading whole files (standard library only).

  python skill_search.py list                                  # categories, files, titles
  python skill_search.py search phase margin two-stage         # ranked sections + matching lines
  python skill_search.py search "Maestro readback" --all       # also search the sibling skills
  python skill_search.py show references/blocks/ldo.md         # outline (headings only)
  python skill_search.py show references/blocks/ldo.md --section "Debug table"

Keyword (BM25) ranking over sections split at #, ## and ### headings. Exact tokens such as device
names, spec names and function names are matched literally; common abbreviations and a few Chinese
terms are expanded (PM -> phase margin). Deterministic: same files and query give the same order.
"""
import argparse
import math
import os
import re
import sys
from collections import Counter, namedtuple

OWN_SKILL = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HEADING = re.compile(r"^(#{1,3})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
STOP = set("the a an of to for and or in on is are how what which do i my with at by it when be this that "
           "too not does should can from as if about into than then there".split())
K1, B = 1.5, 0.5
W_HEADING, W_CONTEXT, W_ALIAS = 3.0, 1.5, 0.6
W_FILE = 1.2        # bonus per query term found in the file name or file title (the card's identity)
ROUTER_FACTOR = 0.6  # SKILL.md only routes to the cards: rank the cards above it
MAX_PER_FILE = 2

# abbreviation <-> phrase (both directions: the abbreviation adds the phrase, the phrase adds the abbreviation)
ALIASES = [
    ("pm", "phase margin"), ("gm", "gain margin transconductance"), ("bw", "bandwidth"), ("gbw", "gain bandwidth"),
    ("ugb", "unity gain bandwidth"), ("sr", "slew rate"), ("psrr", "power supply rejection"),
    ("cmrr", "common mode rejection"), ("icmr", "input common mode range"), ("cmfb", "common mode feedback"),
    ("pi", "phase interpolator"), ("pd", "phase detector"), ("cp", "charge pump"), ("lf", "loop filter"),
    ("tc", "temperature coefficient"), ("mc", "monte carlo"), ("tb", "testbench"), ("sh", "sample hold"),
    ("th", "track hold"), ("bgr", "bandgap"), ("iref", "current reference"), ("ffe", "de emphasis equalization"),
    ("ber", "bit error"), ("isi", "intersymbol interference"), ("rj", "random jitter"),
    ("dj", "deterministic jitter"), ("s2d", "single ended differential"), ("eq", "equalization equalizer"),
    ("pvt", "corner"), ("oppoint", "operating point"), ("dlev", "data level eye height"),
    ("sslms", "sign sign lms"), ("opamp", "ota amplifier"), ("amp", "ota amplifier"),
    ("mosfet", "transistor device"), ("mos", "transistor device"), ("transistor", "device"),
    ("resize", "sizing size tuning"), ("size", "sizing tuning"), ("tune", "tuning"), ("adjust", "tuning sizing"),
    ("headroom", "vdsat swing"), ("swing", "headroom"), ("mismatch", "offset matching dcmatch"),
    ("offset", "mismatch"), ("stability", "phase margin stb"), ("ringing", "phase margin peaking"),
    ("glitch", "charge injection clock feedthrough"), ("readback", "read results"), ("empty", "nil"),
    ("tia", "transimpedance photodiode"), ("sar", "successive approximation cdac"),
    ("dsm", "delta sigma modulator oversampling"), ("sc", "switched capacitor"),
    ("nmc", "nested miller multistage"), ("rnmc", "reversed nested miller damping"),
    ("vco", "oscillator tank kvco phase noise"), ("dcdc", "buck boost converter charge pump"),
    ("ls", "level shifter cross domain"), ("lvs", "equiv equivalence netlist"),
    ("s4p", "touchstone mixed mode sdd21"), ("morris", "elementary effects global sensitivity"),
    ("rfc", "recycling folded cascode"), ("fia", "floating inverter amplifier"),
    ("ringamp", "ring amplifier dead zone"), ("ccia", "chopper capacitively coupled instrumentation"),
    ("rrl", "ripple reduction loop"), ("nef", "noise efficiency factor neural"),
    ("fvf", "flipped voltage follower capless ldo"), ("lna", "low noise amplifier inductive degeneration"),
    ("monticelli", "class ab floating bias"), ("dt", "double tail dynamic comparator"),
    ("mlsd", "maximum likelihood sequence viterbi duobinary"), ("mlse", "maximum likelihood sequence viterbi duobinary"),
    ("sspll", "sub sampling pll jitter"), ("tiadc", "time interleaved sar adc"),
    ("qec", "quadrature error correction"), ("dcc", "duty cycle correction"),
    ("lpo", "linear pluggable optics"), ("cpo", "co packaged optics"),
    ("ucie", "chiplet die to die forwarded"), ("xtc", "crosstalk cancellation fext"),
    ("com", "channel operating margin"), ("mmpd", "mueller muller baud rate"),
    ("dtc", "digital to time converter constant slope"),
    ("mdll", "multiplying delay locked loop"), ("ilcm", "injection locked clock multiplier"),
    ("ftl", "frequency tracking loop"),
    ("qdll", "quadrature delay locked loop"), ("classf", "class f harmonic common mode resonance vco"),
    ("psij", "power supply induced jitter feedforward"),
]
# Chinese terms a user or model may type (the skill files themselves are English)
ZH = {
    "相位裕度": "phase margin", "增益裕度": "gain margin", "頻寬": "bandwidth", "带宽": "bandwidth", "帶寬": "bandwidth",
    "增益": "gain", "擺幅": "swing headroom", "摆幅": "swing headroom", "迴轉率": "slew rate", "壓擺率": "slew rate",
    "雜訊": "noise", "噪声": "noise", "噪聲": "noise", "失配": "mismatch", "匹配": "matching", "偏移": "offset",
    "抖動": "jitter", "抖动": "jitter", "眼圖": "eye", "眼图": "eye", "眼高": "eye height", "線性度": "linearity",
    "线性度": "linearity", "功耗": "power", "穩定": "stability phase margin", "稳定": "stability phase margin",
    "模擬": "simulation", "仿真": "simulation", "測試台": "testbench", "尺寸": "sizing", "調整": "tuning",
    "调整": "tuning", "取捨": "trade-off", "餘量": "margin", "裕量": "margin", "工作點": "operating point",
    "工作点": "operating point", "等化": "equalization", "誤碼率": "bit error ber", "误码率": "bit error ber",
    "差動": "differential", "差分": "differential", "單端": "single-ended", "单端": "single-ended",
    "蒙地卡羅": "monte carlo", "蒙特卡洛": "monte carlo", "溫度": "temperature", "温度": "temperature",
    "電流鏡": "current mirror", "电流镜": "current mirror", "比較器": "comparator", "比较器": "comparator",
    "鎖相迴路": "pll", "锁相环": "pll", "時脈": "clock", "时钟": "clock", "取樣": "sample", "采样": "sample",
    "補償": "compensation", "补偿": "compensation", "負載": "load", "负载": "load", "除錯": "debug", "調試": "debug",
    "振盪器": "oscillator vco", "壓控振盪器": "vco oscillator", "跨阻放大器": "transimpedance tia",
    "濾波器": "filter biquad switched capacitor", "電荷泵": "charge pump", "位準轉換": "level shifter",
    "電平轉換": "level shifter", "共模回授": "cmfb common mode feedback", "多級放大器": "multistage nmc rnmc",
    "類比數位轉換": "adc sar delta sigma", "排版": "schematic layout route", "走線": "route wire orthogonal",
    "靈敏度": "sensitivity morris", "良率": "yield monte carlo cpk", "等價": "equiv lvs hierarchy",
}
ASCII = {
    "↑": "up", "↓": "down", "→": "->", "←": "<-", "⇒": "=>", "≥": ">=", "≤": "<=", "≠": "!=", "≈": "~", "∝": "~",
    "·": "*", "×": "x", "÷": "/", "±": "+/-", "µ": "u", "μ": "u", "Ω": "Ohm", "π": "pi", "°": "deg", "√": "sqrt",
    "Σ": "sum", "Δ": "d", "∞": "inf", "²": "^2", "³": "^3", "–": "-", "—": "-", "…": "...", "‘": "'", "’": "'",
    "“": '"', "”": '"', "τ": "tau", "σ": "sigma", "λ": "lambda", "η": "eta", "β": "beta", "α": "alpha",
    "φ": "phi", "θ": "theta", "ω": "w", "ζ": "zeta", "γ": "gamma", "≫": ">>", "≪": "<<", "∥": "||", "ε": "eps",
    "−": "-", "‑": "-", "½": "1/2", "¼": "1/4", "✓": "ok", "≳": ">~", "≲": "<~", "δ": "delta", "∫": "integral",
    "§": "section ", "∈": " in ", "ü": "u", "•": "*", " ": " ",
    "⁰": "^0", "¹": "^1", "⁶": "^6", "⁻": "^-", "₀": "_0", "₁": "_1", "₋": "_-", "₊": "_+",
}


class Section:
    __slots__ = ("skill", "path", "category", "headings", "levels", "line", "text")

    def __init__(self, headings, levels, line, text):
        self.skill, self.path, self.category = "", "", ""
        self.headings, self.levels, self.line, self.text = tuple(headings), tuple(levels), line, text

    def label(self):
        """Heading path without the file title (the # heading), e.g. 'Device-by-device tuning > Tuning order'."""
        sub = [h for h, lv in zip(self.headings, self.levels) if lv > 1]
        return " > ".join(sub or self.headings[-1:])


Hit = namedtuple("Hit", "score section snippets")


def clean(heading):
    return re.sub(r"[*`_]", "", heading).strip()


def tokenize(text):
    out = []
    for t in re.findall(r"[a-z0-9]+", text.lower()):
        if len(t) > 3 and t.endswith("s") and not t.endswith(("ss", "us", "is")):
            t = t[:-1]
        out.append(t)
    return out


def split_sections(md):
    """Split Markdown into sections at #, ##, ### headings (headings inside code fences are ignored)."""
    lines = md.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":  # YAML frontmatter
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    sections, stack, body, in_fence = [], [], [], False
    cur = None

    def close():
        if cur is not None:
            cur.text = "\n".join(body).strip("\n")
            sections.append(cur)
        elif any(x.strip() for x in body):
            sections.append(Section(["(intro)"], [1], start + 1, "\n".join(body).strip("\n")))

    for i in range(start, len(lines)):
        line = lines[i]
        if FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else HEADING.match(line)
        if not m:
            body.append(line)
            continue
        close()
        level = len(m.group(1))
        stack = [(lv, h) for lv, h in stack if lv < level] + [(level, clean(m.group(2)))]
        cur = Section([h for _, h in stack], [lv for lv, _ in stack], i + 1, "")
        body = []
    close()
    return sections


def category_of(path):
    parts = path.split("/")
    if parts[0] == "references":
        return parts[1] if len(parts) > 2 else "references"
    return "skill" if len(parts) == 1 else parts[0]


def md_files(skill_dir):
    for d, dirs, files in os.walk(skill_dir):
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "__")) and x != "node_modules")
        for f in sorted(files):
            if f.lower().endswith(".md"):
                yield os.path.join(d, f)


def load_corpus(skill_dirs):
    corpus = []
    for skill_dir in skill_dirs:
        name = os.path.basename(os.path.normpath(skill_dir))
        for full in md_files(skill_dir):
            rel = os.path.relpath(full, skill_dir).replace("\\", "/")
            with open(full, encoding="utf-8") as fh:
                for s in split_sections(fh.read()):
                    s.skill, s.path, s.category = name, rel, category_of(rel)
                    corpus.append(s)
    return corpus


def sibling_skills(own=OWN_SKILL):
    """This skill first, then every sibling folder that holds a SKILL.md."""
    parent = os.path.dirname(os.path.normpath(own))
    others = sorted(os.path.join(parent, d) for d in os.listdir(parent)
                    if os.path.isfile(os.path.join(parent, d, "SKILL.md")))
    return [own] + [d for d in others if os.path.normcase(d) != os.path.normcase(os.path.normpath(own))]


def expand_query(query):
    """Return {token: weight}: the user's own tokens weigh 1, alias expansions weigh less."""
    text = query.lower()
    for zh, en in ZH.items():
        if zh in text:
            text += " " + en
    weights = {t: 1.0 for t in tokenize(text) if t not in STOP}
    present = set(weights)
    for abbr, phrase in ALIASES:
        words = tokenize(phrase)
        if abbr in present:
            for w in words:
                weights.setdefault(w, W_ALIAS)
        elif len(words) > 1 and all(w in present for w in words[:2]):
            weights.setdefault(abbr, W_ALIAS)
    return weights


def _doc_terms(s):
    tf = Counter(tokenize(s.text))
    length = sum(tf.values())
    for t in tokenize(s.headings[-1]):
        tf[t] += W_HEADING
    for t in set(tokenize(" ".join(s.headings[:-1]))):
        tf[t] += W_CONTEXT
    return tf, length + len(tokenize(s.headings[-1]))


def _file_identity(s):
    """Tokens of the file name and of its title: what the whole file is about."""
    stem = os.path.splitext(os.path.basename(s.path))[0]
    title = s.headings[0] if s.levels[0] == 1 else ""
    return frozenset(tokenize(stem + " " + title))


def _snippets(s, terms, limit=2, width=220):
    scored = []
    for n, line in enumerate(s.text.splitlines()):
        t = line.strip()
        if not t or FENCE.match(t) or re.fullmatch(r"[|:\- ]+", t):
            continue
        k = len(terms & set(tokenize(t)))
        if k:
            scored.append((-k, n, t))
    best = sorted(sorted(scored)[:limit], key=lambda x: x[1])
    return [t if len(t) <= width else t[:width - 3] + "..." for _, _, t in best]


def search(corpus, query, top=5, category=None):
    weights = expand_query(query)
    if category:
        corpus = [s for s in corpus if category in (s.category, f"{s.skill}/{s.category}", s.skill)]
    if not weights or not corpus:
        return []
    docs = [_doc_terms(s) for s in corpus]
    n = len(docs)
    avg = sum(length for _, length in docs) / n or 1.0
    df = Counter(t for tf, _ in docs for t in tf if t in weights)
    own = [t for t, w in weights.items() if w >= 1.0]
    identity = {}
    for s in corpus:
        identity.setdefault((s.skill, s.path), _file_identity(s))
    n_files = len(identity)
    file_df = Counter(t for ident in identity.values() for t in ident if t in weights)
    ranked = []
    for i, (tf, length) in enumerate(docs):
        score = 0.0
        ident = identity[(corpus[i].skill, corpus[i].path)]
        for t, w in weights.items():
            f = tf.get(t)
            if f:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += w * idf * f * (K1 + 1) / (f + K1 * (1 - B + B * length / avg))
        if score > 0:
            matched = sum(1 for t in own if t in tf or t in ident)
            score *= 0.4 + 0.6 * matched / max(1, len(own))
            score += W_FILE * sum(math.log(1 + (n_files - file_df[t] + 0.5) / (file_df[t] + 0.5))
                                  for t in own if t in ident)
            if corpus[i].category == "skill":
                score *= ROUTER_FACTOR
            ranked.append((-round(score, 6), i))
    hits, per_file = [], Counter()
    for neg, i in sorted(ranked):
        s = corpus[i]
        key = (s.skill, s.path)
        if per_file[key] >= MAX_PER_FILE:
            continue
        per_file[key] += 1
        hits.append(Hit(-neg, s, _snippets(s, set(weights))))
        if len(hits) >= top:
            break
    return hits


def to_ascii(text):
    return "".join(ASCII.get(ch, ch) for ch in text)


def emit(text=""):
    enc = getattr(sys.stdout, "encoding", None)
    if enc and enc.lower().replace("-", "") != "utf8":  # legacy console: keep every line printable
        text = to_ascii(text).encode(enc, "replace").decode(enc)
    print(text)


def show_cmd(s, primary):
    extra = "" if s.skill == primary else f" --skill {s.skill}"
    return f'python <skill>/scripts/skill_search.py show {s.path} --section "{s.headings[-1]}"{extra}'


def where(s, primary):
    return ("" if s.skill == primary else f"@{s.skill}: ") + f"{s.path} > {s.label()}"


def cmd_list(args, dirs):
    corpus = load_corpus(dirs)
    primary = os.path.basename(os.path.normpath(dirs[0]))
    groups = {}
    for s in corpus:
        files = groups.setdefault((s.skill, s.category), {})
        files.setdefault(s.path, s.headings[0])
    emit("Categories (use the exact name with: search QUERY --category NAME)")
    for (skill, cat), files in groups.items():
        name = cat if skill == primary else f"{skill}/{cat}"
        emit(f"\n[{name}]  {len(files)} file(s)")
        for path, title in files.items():
            emit(f"  {path}  -  {title}")
    return 0


def cmd_search(args, dirs):
    corpus = load_corpus(dirs)
    primary = os.path.basename(os.path.normpath(dirs[0]))
    query = " ".join(args.query)
    if args.category:
        valid = sorted({s.category for s in corpus} | {f"{s.skill}/{s.category}" for s in corpus} | {s.skill for s in corpus})
        if args.category not in valid:
            emit(f"Unknown category '{args.category}'. Valid names: " + ", ".join(valid))
            return 2
    hits = search(corpus, query, top=args.top, category=args.category)
    weights = expand_query(query)
    own = [t for t, w in weights.items() if w >= 1.0]
    added = [t for t, w in weights.items() if w < 1.0]
    emit("Query terms: " + " ".join(own) + (f"   (also matching: {' '.join(added)})" if added else ""))
    if not hits:
        emit("No section matches. Use other words (device name, spec name, block name), add --all to search the "
             "sibling skills, or run: python <skill>/scripts/skill_search.py list")
        return 1
    for rank, h in enumerate(hits, 1):
        emit(f"\n{rank}. {where(h.section, primary)}   [score {h.score:.2f}, line {h.section.line}]")
        for line in h.snippets:
            emit(f"      {line}")
    emit("\nRead one section (do this instead of opening the whole file):")
    emit("  " + show_cmd(hits[0].section, primary))
    for h in hits[:args.show]:
        emit(f"\n===== {where(h.section, primary)} =====")
        body = h.section.text.splitlines()
        for line in body[:args.max_lines or None]:
            emit(line)
        if args.max_lines and len(body) > args.max_lines:
            emit(f"... ({len(body) - args.max_lines} more lines; use --max-lines 0)")
    return 0


def cmd_show(args, dirs):
    root = dirs[0]
    if args.skill:
        match = [d for d in sibling_skills(dirs[0]) if os.path.basename(os.path.normpath(d)) == args.skill]
        if not match:
            emit(f"No sibling skill named '{args.skill}'.")
            return 2
        root = match[0]
    full = os.path.normpath(os.path.join(root, args.path))
    inside = os.path.normcase(full).startswith(os.path.normcase(os.path.normpath(root)) + os.sep)
    if os.path.isabs(args.path) or not inside or not os.path.isfile(full):
        emit(f"'{args.path}' is not a file of this skill. Run: python <skill>/scripts/skill_search.py list")
        return 2
    with open(full, encoding="utf-8") as fh:
        md = fh.read()
    lines, sections = md.splitlines(), split_sections(md)
    if not args.section:
        emit(f"Outline of {args.path} ({len(lines)} lines). Print one section with --section \"HEADING\".")
        for s in sections:
            emit(f"{'  ' * (s.levels[-1] - 1)}{s.headings[-1]}   ({len(s.text.splitlines())} lines)")
        return 0
    want = clean(args.section).lower()
    found = [s for s in sections if s.headings[-1].lower() == want] or \
            [s for s in sections if want in s.headings[-1].lower()]
    if not found:
        emit(f"No heading contains '{args.section}'. Headings in {args.path}:")
        for s in sections:
            emit(f"  {s.headings[-1]}")
        return 2
    s = found[0]
    later = [x.line for x in sections if x.line > s.line and x.levels[-1] <= s.levels[-1]]
    block = lines[s.line - 1:(later[0] - 1) if later else len(lines)]
    while block and not block[-1].strip():
        block.pop()
    for line in block[:args.max_lines or None]:
        emit(line)
    if args.max_lines and len(block) > args.max_lines:
        emit(f"... ({len(block) - args.max_lines} more lines; use --max-lines 0)")
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--skill-dir", action="append", default=argparse.SUPPRESS,
                        help="skill folder to search instead of this one (repeatable)")
    common.add_argument("--all", action="store_true", default=argparse.SUPPRESS,
                        help="also search every sibling skill folder that has a SKILL.md")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[common])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", parents=[common], help="categories, files and titles")
    p = sub.add_parser("search", parents=[common], help="rank sections for a question or keywords")
    p.add_argument("query", nargs="+", help="keywords: block name, device name, spec name, symptom")
    p.add_argument("--category", help="exact category name printed by `list` (e.g. blocks, serdes)")
    p.add_argument("--top", type=int, default=5, help="number of results (default 5)")
    p.add_argument("--show", type=int, default=0, metavar="N", help="also print the text of the first N results")
    p.add_argument("--max-lines", type=int, default=150, help="line limit per printed section (0 = no limit)")
    p = sub.add_parser("show", parents=[common], help="print the outline of a file, or one section of it")
    p.add_argument("path", help="skill-relative path, e.g. references/blocks/ldo.md")
    p.add_argument("--section", help="heading text (case-insensitive; part of the heading is enough)")
    p.add_argument("--skill", help="name of a sibling skill that holds the file")
    p.add_argument("--max-lines", type=int, default=150, help="line limit (0 = no limit)")
    args = ap.parse_args(argv)

    dirs = list(getattr(args, "skill_dir", None) or [OWN_SKILL])
    if getattr(args, "all", False):
        dirs = dirs + [d for d in sibling_skills(dirs[0])[1:] if d not in dirs]
    return {"list": cmd_list, "search": cmd_search, "show": cmd_show}[args.cmd](args, dirs)


if __name__ == "__main__":
    sys.exit(main())
