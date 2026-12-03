#!/usr/bin/env python3
"""Structural checks for the skills (run after every edit, from the folder holding dev/ and skills/).

  python dev/check_skill.py [--patterns FILE]

For every checked skill
 1. frontmatter: name, description (<= 1024 chars, starts with "Use when")
 2. every Markdown link resolves; every .md file is reachable from SKILL.md
 3. portability: no machine-specific absolute path; links inside references/ and templates/ show the
    skill-relative path as text; every back-ticked `references/...`, `scripts/...`, `templates/...` path exists
 4. size budgets for small-context models
 5. every script named in the docs exists; every `<script>.py <subcommand>` named in the docs exists
analog-design-methodology
 6. every block card (references/blocks, references/serdes) has the required sections in order
serdes-circuit-anatomy
 7. every anatomy card (references/tx, rx, pll, common; not the chain maps) has the eight fixed sections in order
 8. privacy: no absolute device dimension (50n, 1.2u); with --patterns FILE (one regular expression per line, any
    case, # comments), no match of those expressions either
all checked skills again
 9. every `--flag` written after a script name in the docs is an option of that script (or of that subcommand)
10. every `vb.<name>` written in the docs is defined in vb_helpers.py
"""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agents_template import check_agents_template  # noqa: E402
from check_public import load_patterns  # noqa: E402
from portability import EXEMPT_FILES, nonportable  # noqa: E402

_ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
_ap.add_argument("--patterns", help="file with one regular expression per line, added to the privacy check (8)")
ARGS = _ap.parse_args()

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (cp950/cp936/...) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))

SKILLS_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills"))
BLOCK_SECTIONS = [
    "## When to use this topology",
    "## Typical specs and limits",
    "## Key equations",
    "## Sizing procedure",
    "## Device-by-device tuning",
    "## Testbench and measurements",
    "## Sanity ranges",
    "## Debug table",
    "## Trade-offs",
    "## Worked example",
]
SYSTEM_DOCS = {"link_architecture.md", "clocking_datapath_timing.md"}  # in serdes/, but not block cards
ANATOMY_SECTIONS = [
    "## Role in the link",
    "## Devices and connections",
    "## Critical nodes",
    "## How the devices affect each other",
    "## Controls",
    "## Build order for a new design",
    "## Checks and failure signs",
    "## Evidence level",
]
ANATOMY_MAPS = {"tx_chain_map.md", "rx_chain_map.md", "pll_chain_map.md"}  # whole-chain views, not block cards
# an absolute device dimension (number with an n or u suffix): anatomy cards use ratios and roles instead
ABSOLUTE_SIZE = re.compile(r"\b\d+(?:\.\d+)?[nu]\b")
try:
    PRIVATE = load_patterns(ARGS.patterns) if ARGS.patterns else ()
except ValueError as _e:
    sys.exit(f"error: {_e}")
LINK = re.compile(r"\[([^\]]*)\]\(([^)#\s]+)(?:#[^)]*)?\)")
DRIVE = r"(?<![A-Za-z])[A-Za-z]:[\\/](?![\\/])|/home/|/Users/|\\Users\\"
CONFIGS = {
    "analog-design-methodology": dict(
        # fully portable: no drive letters, home folders or environment-variable paths at all
        absolute=re.compile(DRIVE + r"|~/\.|%USERPROFILE%|%APPDATA%"),
        budget={"SKILL.md": 12_000, "card": 17_000, "default": 14_000},
        cards=True,
        cli=("analog_calc.py", "serdes_calc.py", "spec_check.py", "skill_search.py", "gmid_lut.py", "design_flow.py"),  # skill_mcp_server.py has flags only
    ),
    "virtuoso-design-sim": dict(
        # discovers the bridge toolkit through %USERPROFILE%\.virtuoso-bridge: allowed; drive letters are not
        absolute=re.compile(DRIVE),
        budget={"SKILL.md": 12_000, "card": 14_000, "default": 14_000},
        cards=False,
        cli=("netlist_tool.py", "results_to_csv.py", "schematic_layout_check.py", "canvas_import_audit.py", "symbol_gen.py"),
    ),
    "serdes-circuit-anatomy": dict(
        absolute=re.compile(DRIVE + r"|~/\.|%USERPROFILE%|%APPDATA%"),
        budget={"SKILL.md": 12_000, "card": 14_000, "default": 14_000},
        cards=False,
        anatomy=("tx", "rx", "pll", "common"),
        private=True,
        cli=("netlist_anatomy.py",),
    ),
}

errors, warnings = [], []


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


ALL_SCRIPTS = {}                # script file name -> path, over every skill (docs of one skill name tools of another)
for _d, _dirs, _fs in os.walk(SKILLS_DIR):
    _dirs[:] = [x for x in _dirs if x != "__pycache__"]
    if os.path.basename(_d) == "scripts":
        ALL_SCRIPTS.update({f: os.path.join(_d, f) for f in _fs if f.endswith(".py")})
_HELP = {}
EXAMPLE = re.compile(r"([\w]+\.py)((?:[ \t]+(?!python\b)[^\s`|;]+)*)")


def help_of(script, sub=None):
    """(return code, help text) of `script [sub] -h`."""
    key = (script, sub)
    if key not in _HELP:
        try:
            p = subprocess.run([sys.executable, ALL_SCRIPTS[script]] + ([sub] if sub else []) + ["-h"],
                               capture_output=True, timeout=60, **UTF8)
            _HELP[key] = (p.returncode, p.stdout + p.stderr)
        except subprocess.TimeoutExpired:
            _HELP[key] = (1, "")
    return _HELP[key]


def prefetch_help(texts):
    """Run, in parallel, every `-h` that unknown_flags will ask for on these texts; it then reads them from _HELP."""
    examples = [(m.group(1), m.group(2).split()) for t in texts for m in EXAMPLE.finditer(t)
                if m.group(1) in ALL_SCRIPTS and "--" in m.group(2)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(help_of, sorted({script for script, _ in examples})))
        subs = set()
        for script, tokens in examples:
            top = re.search(r"\{([a-z0-9,_-]+)\}", help_of(script)[1])
            if top and tokens[0] in top.group(1).split(","):
                subs.add((script, tokens[0]))
        list(pool.map(lambda key: help_of(*key), sorted(subs)))


def unknown_flags(line):
    """Options written after a script name in one documentation line that the script does not accept."""
    bad = []
    for m in EXAMPLE.finditer(line):
        script, rest = m.group(1), m.group(2)
        if script not in ALL_SCRIPTS or "--" not in rest:
            continue
        top = re.search(r"\{([a-z0-9,_-]+)\}", help_of(script)[1])
        tokens = rest.split()
        sub = tokens[0] if top and tokens[0] in top.group(1).split(",") else None
        rc, text = help_of(script, sub)
        if rc != 0:
            bad.append(f"`{script}{' ' + sub if sub else ''} -h` fails, so its options cannot be checked")
            continue
        known = set(re.findall(r"--[\w-]+", text))
        for tok in tokens:
            flag = re.match(r"--[A-Za-z][\w-]*", tok)
            if flag and flag.group(0) not in known:
                bad.append(f"`{script}{' ' + sub if sub else ''}` has no option {flag.group(0)}")
    return bad


def vb_names():
    path = ALL_SCRIPTS.get("vb_helpers.py")
    if not path:
        return None
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("vb_helpers_checked", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(dir(module))


VB_NAMES = vb_names()


def check(name, cfg):
    root = os.path.join(SKILLS_DIR, name)

    def rel(p):
        return os.path.relpath(p, root).replace("\\", "/")

    def err(msg):
        errors.append(f"[{name}] {msg}")

    def warn(msg):
        warnings.append(f"[{name}] {msg}")

    def files(*exts):
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for f in fs:
                if f.endswith(exts):
                    yield os.path.join(d, f)

    md_files = sorted(files(".md"))
    skill = os.path.join(root, "SKILL.md")
    text = read(skill)

    # 1. frontmatter
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        err("SKILL.md: missing YAML frontmatter")
    else:
        fm = m.group(1)
        nm = re.search(r"^name:\s*(.+)$", fm, re.M)
        desc = re.search(r'^description:\s*"?(.*?)"?$', fm, re.M)
        if not nm or nm.group(1).strip() != name:
            err(f"SKILL.md: name must be {name}")
        if not desc:
            err("SKILL.md: missing description")
        else:
            if len(desc.group(1)) > 1024:
                err(f"SKILL.md: description {len(desc.group(1))} chars > 1024")
            if not desc.group(1).startswith("Use when"):
                warn("SKILL.md: description should start with 'Use when'")

    # 2. links resolve, reachability
    reachable, frontier = set(), [skill]
    while frontier:
        cur = frontier.pop()
        if cur in reachable:
            continue
        reachable.add(cur)
        for label, target in LINK.findall(read(cur)):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            path = os.path.normpath(os.path.join(os.path.dirname(cur), target))
            if not os.path.exists(path):
                err(f"{rel(cur)}: broken link -> {target}")
                continue
            if cur != skill and label != rel(path):
                err(f"{rel(cur)}: link text must be the skill-relative path `{rel(path)}` (run dev/normalize_links.py)")
            if path.endswith(".md"):
                frontier.append(path)
    for f in md_files:
        if f not in reachable:
            err(f"{rel(f)}: not reachable by links from SKILL.md (orphan)")

    # 3. portability
    for f in files(".md", ".py", ".json"):
        for i, line_ in enumerate(read(f).splitlines(), 1):
            if cfg["absolute"].search(line_) and "http" not in line_:
                err(f"{rel(f)}:{i}: absolute or machine-specific path: {line_.strip()[:80]}")
    for f in md_files:
        for p in re.findall(r"`((?:references|scripts|templates)/[\w./-]+\.(?:md|py|json))`", read(f)):
            if not os.path.exists(os.path.join(root, p)):
                err(f"{rel(f)}: back-ticked path does not exist: {p}")

    # 4. size budgets
    for f in md_files:
        size = len(read(f).encode("utf-8"))
        r = rel(f)
        if f == skill:
            limit = cfg["budget"]["SKILL.md"]
        elif r.startswith(("references/blocks/", "references/serdes/")):
            limit = cfg["budget"]["card"]
        else:
            limit = cfg["budget"]["default"]
        if size > limit:
            warn(f"{r}: {size} bytes > budget {limit} (small-context models)")

    # 5. scripts and subcommands named in docs exist
    own_scripts = {os.path.basename(p) for p in files(".py")}
    for f in md_files:
        for s in set(re.findall(r"(?:<skill>[\\/])?scripts[\\/]([\w]+\.py)", read(f))):
            if s not in own_scripts and f"<analog-skill>/scripts/{s}" not in read(f):
                err(f"{rel(f)}: mentions scripts/{s}, which is not in this skill")
    subs = {}
    for script in cfg["cli"]:
        out = subprocess.run([sys.executable, os.path.join(root, "scripts", script), "-h"], capture_output=True, **UTF8).stdout
        m2 = re.search(r"\{([a-z0-9,_-]+)\}", out)
        subs[script] = set(m2.group(1).split(",")) if m2 else set()
    pattern = "(" + "|".join(re.escape(s) for s in cfg["cli"]) + r") ([a-z0-9]+)\b"
    for f in md_files:
        for script, cmd in re.findall(pattern, read(f)):
            if cmd not in subs[script]:
                err(f"{rel(f)}: `{script} {cmd}` is not a subcommand of {script}")

    # 6. block cards
    if cfg["cards"]:
        for folder in ("blocks", "serdes"):
            cards = os.path.join(root, "references", folder)
            for f in sorted(os.listdir(cards)):
                if f in SYSTEM_DOCS or not f.endswith(".md"):
                    continue
                body = read(os.path.join(cards, f))
                missing = [s for s in BLOCK_SECTIONS if s not in body]
                if missing:
                    err(f"{folder}/{f}: missing sections {missing}")
                pos = [body.find(s) for s in BLOCK_SECTIONS if s in body]
                if pos != sorted(pos):
                    warn(f"{folder}/{f}: sections out of template order")
                if "…`" in body or "...`" in body:
                    warn(f"{folder}/{f}: unfinished formula (ellipsis inside code span)")
                tune = body.split("## Device-by-device tuning", 1)[-1].split("## Testbench", 1)[0]
                for needed in ("**Tuning order", "**Recipes"):
                    if needed not in tune:
                        warn(f"{folder}/{f}: tuning section lacks '{needed}**'")
    # 7. anatomy cards
    for folder in cfg.get("anatomy", ()):
        cards = os.path.join(root, "references", folder)
        for f in sorted(os.listdir(cards)):
            if f in ANATOMY_MAPS or not f.endswith(".md"):
                continue
            body = read(os.path.join(cards, f))
            missing = [s for s in ANATOMY_SECTIONS if s not in body]
            if missing:
                err(f"{folder}/{f}: missing sections {missing}")
            pos = [body.find(s) for s in ANATOMY_SECTIONS if s in body]
            if pos != sorted(pos):
                warn(f"{folder}/{f}: sections out of order")
            # confidence ladder: shipped cards start with **Standard; a card written from the user's own netlist
            # with the method card starts with **Observed. Both still need **Inferred and **Measure.
            tail = body.split("## Evidence level", 1)[-1]
            if "**Standard" not in tail and "**Observed" not in tail:
                warn(f"{folder}/{f}: 'Evidence level' lacks a '**Standard...**' (or '**Observed...**') bullet")
            for needed in ("**Inferred", "**Measure"):
                if needed not in tail:
                    warn(f"{folder}/{f}: 'Evidence level' lacks a '{needed}...**' bullet")

    # 9. options in the examples exist; 10. vb.<name> exists
    for f in md_files:
        body = read(f)
        for i, line_ in enumerate(body.splitlines(), 1):
            for problem in unknown_flags(line_):
                err(f"{rel(f)}:{i}: {problem}")
        if VB_NAMES is not None:
            for name in sorted(set(re.findall(r"\bvb\.([A-Za-z_]\w*)", body)) - VB_NAMES - {"py"}):
                err(f"{rel(f)}: vb.{name} is not defined in vb_helpers.py")

    # 8. privacy shapes (markdown only: the tool's own help text uses invented example names). A device size is
    # shown; a match of the --patterns file is not, since it may be a private name.
    if cfg.get("private"):
        for f in md_files:
            for i, line_ in enumerate(read(f).splitlines(), 1):
                size = ABSOLUTE_SIZE.search(line_)
                if size:
                    err(f"{rel(f)}:{i}: absolute device size: use ratios and roles: '{size.group(0)}'")
                elif any(rx.search(line_) for rx in PRIVATE):
                    err(f"{rel(f)}:{i}: matches a private pattern")
    return len(md_files)


TEMPLATES_DIR = os.path.normpath(os.path.join(SKILLS_DIR, "..", "templates"))
EXTRAS = (
    ("templates", "AGENTS.template.md", None),          # size and outline: check_agents_template below
    ("virtuoso-bridge-setup", "SKILL.md", 12_000),
    ("virtuoso-control", "SKILL.md", 12_000),
)


def extra_path(extra_skill, extra_md):
    return os.path.join(TEMPLATES_DIR if extra_skill == "templates" else os.path.join(SKILLS_DIR, extra_skill), extra_md)


prefetch_help([read(os.path.join(d, f)) for n in CONFIGS for d, _, fs in os.walk(os.path.join(SKILLS_DIR, n))
               for f in fs if f.endswith(".md")]
              + [read(p) for p in (extra_path(s, m) for s, m, _ in EXTRAS) if os.path.isfile(p)])
total = sum(check(n, c) for n, c in CONFIGS.items())
for extra_skill, extra_md, limit in EXTRAS:
    p = extra_path(extra_skill, extra_md)
    if os.path.isfile(p):
        body = read(p)
        size = len(body.encode("utf-8"))
        if limit is not None and size > limit:
            errors.append(f"[{extra_skill}] {extra_md}: {size} bytes > budget {limit} (always-in-context / small-context models)")
        for i, line_ in enumerate(body.splitlines(), 1):
            for problem in unknown_flags(line_):
                errors.append(f"[{extra_skill}] {extra_md}:{i}: {problem}")
        if VB_NAMES is not None:
            for nm in sorted(set(re.findall(r"\bvb\.([A-Za-z_]\w*)", body)) - VB_NAMES - {"py"}):
                errors.append(f"[{extra_skill}] {extra_md}: vb.{nm} is not defined in vb_helpers.py")
for _d, _dirs, _fs in os.walk(SKILLS_DIR):
    _dirs[:] = sorted(x for x in _dirs if x != "__pycache__")
    for _f in sorted(_fs):
        if not _f.endswith((".md", ".py")) or _f in EXEMPT_FILES:
            continue
        _p = os.path.join(_d, _f)
        _parts = os.path.relpath(_p, SKILLS_DIR).replace("\\", "/").split("/", 1)
        if len(_parts) == 1:
            errors.append(f"skills/{_f}: file outside a skill folder")
            continue
        _skill, _rel = _parts
        for _i, _line in enumerate(read(_p).splitlines(), 1):
            for _m in nonportable(_line):
                errors.append(f"[{_skill}] {_rel}:{_i}: non-portable: {_m}")
_template = os.path.join(TEMPLATES_DIR, "AGENTS.template.md")
if os.path.isfile(_template):
    errors.extend(f"[templates] AGENTS.template.md: {m}" for m in check_agents_template(read(_template), SKILLS_DIR))
else:
    errors.append("[templates] AGENTS.template.md is missing")
for w in warnings:
    print("WARN ", w)
for e in errors:
    print("ERROR", e)
print(f"{total} md files in {len(CONFIGS)} skills, {len(errors)} errors, {len(warnings)} warnings")
sys.exit(1 if errors else 0)
