---
description: Add the virtuoso-agent-harness workspace rules (AGENTS.md, and a CLAUDE.md that imports it) to this project, after asking
---
Set up the virtuoso-agent-harness workspace rules in the current project folder. Write nothing before the user agrees.

The installer is `${CLAUDE_PLUGIN_ROOT}/tools/install_skills.py`. Run it through `${CLAUDE_PLUGIN_ROOT}/hooks/run_python.sh`, which picks a Python 3.9+ interpreter (`python3`, `python3.9`, `python`, `py -3`).

1. Show the plan without writing anything:
   `bash "${CLAUDE_PLUGIN_ROOT}/hooks/run_python.sh" "${CLAUDE_PLUGIN_ROOT}/tools/install_skills.py" rules --project "<current folder>" --dry-run`
   Tell the user, for each file, what will happen:
   - `AGENTS.md`: created new, or (it already exists) the rules are saved beside it as `AGENTS.new.md` (replacing an earlier `AGENTS.new.md`) and the existing file is left untouched.
   - `CLAUDE.md`: created with the single line `@AGENTS.md`, or that line is appended to the existing file, or nothing (the line is already there).
2. Ask the user whether to go ahead. Only after a clear yes, run:
   `bash "${CLAUDE_PLUGIN_ROOT}/hooks/run_python.sh" "${CLAUDE_PLUGIN_ROOT}/tools/install_skills.py" rules --project "<current folder>" --yes`
3. Report what was written. If `AGENTS.new.md` was written, tell the user to merge it into their `AGENTS.md` themselves.

The rules are in English; replies still follow the language the user writes in. Declining is fine: the skills work without these rules.
