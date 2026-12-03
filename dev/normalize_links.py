#!/usr/bin/env python3
"""Make every internal link inside references/ and templates/ show the skill-relative path as its text.

  [anything](../blocks/ldo.md)  ->  [references/blocks/ldo.md](../blocks/ldo.md)

The href stays a correct relative link (for Markdown viewers); the text is the path relative to the
skill folder, which is what an agent should open as <skill>/<text>. Run after adding or editing links:
  python dev/normalize_links.py
"""
import os
import re

SKILLS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills"))
LINK = re.compile(r"\[([^\]]*)\]\(([^)#\s]+)(#[^)]*)?\)")
changed = 0
for ROOT, sub in [(os.path.join(SKILLS, name), sub) for name in ("analog-design-methodology", "virtuoso-design-sim", "serdes-circuit-anatomy")
                  for sub in ("references", "templates")]:
    for d, _, files in os.walk(os.path.join(ROOT, sub)):
        for f in files:
            if not f.endswith(".md"):
                continue
            path = os.path.join(d, f)
            text = open(path, encoding="utf-8").read()

            def fix(m, d=d, root=ROOT):
                href = m.group(2)
                if href.startswith(("http://", "https://", "mailto:")):
                    return m.group(0)
                target = os.path.normpath(os.path.join(d, href))
                if not os.path.exists(target):
                    return m.group(0)
                rel = os.path.relpath(target, root).replace("\\", "/")
                return f"[{rel}]({href}{m.group(3) or ''})"

            new = LINK.sub(fix, text)
            if new != text:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                changed += 1
print(f"{changed} files updated")
