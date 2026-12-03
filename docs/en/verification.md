# Verification status

English | [繁體中文](../zh-TW/verification.md)

What has been verified, by which automated tests, and what still needs a real run or a live Virtuoso. The tests are in `dev/tests/` and run with `python -X utf8 -m unittest discover -s dev/tests`; CI runs them on Ubuntu and Windows with Python 3.9 and 3.12 and on macOS with Python 3.12, checks the installer on Ubuntu and on a Rocky Linux 8 container, and the whole suite also passes on an Ubuntu 26.04 desktop.

## Status values

- `verified offline`: the automated tests pass without Virtuoso, a server or network access. Calls to ssh, the bridge or Virtuoso are replaced by fakes, and the behaviour does not depend on the operating system.
- `verified on Windows and Linux`: the behaviour depends on the operating system, and its tests pass on Windows and on Linux (an Ubuntu 26.04 desktop with a display; CI on Ubuntu has no display, so it skips them).
- `verified on Windows`: the behaviour depends on the operating system, and it has been checked on Windows only.
- `verified on Linux`: the behaviour is specific to Linux and macOS; its tests pass in CI on Ubuntu or in the CI's Rocky Linux 8 container, or it was checked on an Ubuntu 26.04 desktop.
- `needs a real run`: tested with fakes or in parts only; it still has to be run against a real SSH server, the real bridge client, PyPI, a real Linux desktop session, a real agent session or a published release.
- `needs a live Virtuoso`: it can only be confirmed with a running Virtuoso, and it has not yet been checked with this release and its pinned bridge client.

## Features

| Feature | Automated tests | Status |
|---|---|---|
| Skill structure: frontmatter, links, size budgets and portable paths (with `dev/check_skill.py`) | test_portability.py, test_portable.py | `verified offline` |
| Workspace rules template: size, sections 1 to 7, script names, placeholder-only project context | test_templates.py | `verified offline` |
| Offline calculators (`analog_calc.py`, `serdes_calc.py`, `spec_check.py`, `gmid_lut.py`) against analytic results | test_scripts.py, test_serdes.py, test_dac.py, test_step.py, test_tuning_tools.py, test_offline_tools.py | `verified offline` |
| Regression cases for common usage mistakes, on synthetic data | test_usage_regressions.py, test_usage_regressions_2.py | `verified offline` |
| Netlist reading (`netlist_anatomy.py`, `netlist_tool.py`) and the anatomy-card rules | test_anatomy.py, test_design_sim.py | `verified offline` |
| Knowledge coverage of the anatomy cards: every card has probe questions whose answer terms must stay in the named section | test_anatomy_coverage.py | `verified offline` |
| Section search and the `analog` MCP server over stdio | test_skill_search.py, test_skill_mcp.py | `verified offline` |
| The complete example commands in the skill documents run | test_doc_commands.py | `verified offline` |
| Python 3.9 syntax and annotations in `skills/`, `dev/`, `hooks/` and `tools/` (`installer/` runs on Python 3.9 in the CI matrix and the `installer-rocky8` job) | test_py39.py | `verified offline` |
| Design-flow tracker (`design_flow.py`): gate order, evidence files, stall and stop | test_design_flow.py | `verified offline` |
| Claude Code design-flow hook: brief at every message, `DRIFT` notice, refusal at the stop level, `run_python.sh` | test_claude_hook.py, test_plugin_manifest.py | `verified offline` |
| Hook state folder on a shared Linux host: one private folder per user, a foreign or open folder refused | test_claude_hook.py | `verified on Linux` |
| Claude Code plugin: marketplace add, install, MCP server and hook start | test_plugin_manifest.py, test_claude_hook.py (manifest and hook script only) | `needs a real run` |
| Claude Code plugin on native Windows: the `analog` MCP server starts through Git Bash when `where bash` lists it before the WSL `bash` | none | `needs a real run` |
| OpenCode design-flow plugin (`index.ts`), run live when Node.js 22.6 or newer is present | test_design_flow.py | `verified offline` |
| Physical-device audit counts `lvsIgnore` parasitic caps; `parcap` ignores existing `CPAR_*` caps | test_offline_tools.py, test_audit_dut.py | `verified offline` |
| Maestro corner writer (`setup_maestro_corners`): the SKILL it sends and the read-back check, against a fake bridge | test_design_flow.py | `verified offline` |
| Operating-point readback through Maestro outputs, against a fake bridge | test_design_sim_op.py | `verified offline` |
| Maestro corner setup (`setup_maestro_corners`) writing into a real Maestro view | test_design_flow.py (fake bridge only) | `needs a live Virtuoso` |
| `open_and_fit_schematic` reuses a schematic window that is already open | test_offline_tools.py (read-only default only) | `needs a live Virtuoso` |
| `CPAR_<net>` parasitic caps marked `lvsIgnore` pass a real LVS run | test_offline_tools.py (estimator and audit only) | `needs a live Virtuoso` |
| Time to the first token of a local inference server with the plugin installed | none | `needs a live Virtuoso` |
| Agent running on the Virtuoso host itself (bridge and Virtuoso on the same machine): the `virtuoso-bridge-setup` skill's route, `connect` and `install-bridge` with `--host localhost` through the machine's own SSH server, then `start` and the `load(...)` line in the user's CIW | none | `needs a live Virtuoso` |
| Schematic, symbol, Maestro and Spectre wrappers in `vb_helpers.py` with the pinned bridge client | test_design_sim_op.py, test_usage_regressions.py, test_offline_tools.py (fake bridge; the symbol test is skipped without the `virtuoso_bridge` package) | `needs a live Virtuoso` |
| noVNC live view of a Virtuoso session | test_connection_helpers.py (no network) | `needs a live Virtuoso` |
| Installer message catalogs with identical keys, and language detection | test_vbsetup_base.py | `verified offline` |
| Writes with backups (`.bak-<UTC time>-<8 hex>`), refusal of links and shared toolkit folders | test_vbsetup_base.py | `verified offline` |
| Read-only `.env` on Windows: the change is refused and nothing is left behind | test_vbsetup_base.py | `verified on Windows` |
| `.env` connections in the Windows console's format, and port pairs | test_vbsetup_envfile.py | `verified offline` |
| Command line: commands, flags, questions, exit codes and password rules | test_vbsetup_cli.py, test_vbsetup_flows.py | `verified offline` |
| Prerequisite check, distribution hints, run log and kit location | test_vbsetup_prereq.py | `verified offline` |
| The Tk package named for another Python on a real RHEL 8 host (`python39-tkinter` for `python3.9`) | test_vbsetup_prereq.py | `needs a real run` |
| Python older than 3.9 stops with the Python 3.9 hint (simulated version, Python 3.6 syntax) | test_vbsetup_base.py | `verified offline` |
| The same hint on a real Python 3.6 (RHEL 8 family) | test_vbsetup_base.py; CI job `installer-rocky8` | `verified on Linux` |
| SSH logic: options by OpenSSH version, host entry, key choice, fingerprint pins, jump-host refusal | test_vbsetup_ssh.py | `verified offline` |
| Real ssh, ssh-keygen and askpass against a server | test_vbsetup_ssh.py (fake runner only) | `needs a real run` |
| askpass path for OpenSSH older than 8.4 (new session and `DISPLAY`) | test_vbsetup_ssh.py | `needs a real run` |
| Bridge client: pinned commit, SHA-256 check, safe unzip, venv and pip steps, against a fake runner | test_vbsetup_bridge.py | `verified offline` |
| Real venv creation and pip install on Linux | test_vbsetup_bridge.py (fake runner only) | `needs a real run` |
| umask and file permissions: private files, no group write, private askpass folder, a toolkit folder that only the user's private group can write to (umask 0002) is accepted | test_vbsetup_base.py, test_vbsetup_ssh.py | `verified on Linux` |
| Real bridge output: `profile show`, the `load(...)` line, `[daemon] OK`, and `stop -p` while other tunnels run | test_vbsetup_bridge.py, test_vbsetup_cli.py (expected output only) | `needs a real run` |
| Clipboard on Linux: `start --copy` and the window's hand-off to wl-copy, xclip or xsel | test_vbsetup_cli.py, test_vbsetup_gui.py | `needs a real run` |
| The window: layout, button states, dialogs that default to No, password field cleared, fit at Tk scaling 2.0 | test_vbsetup_gui.py, test_vbsetup_gui_worker.py | `verified on Windows and Linux` |
| The window on a short screen (simulated 1024x768, 1280x800, 1600x900 and 1024x560): fits the usable height, the controls scroll, the message area keeps three lines and shows the newest one | test_vbsetup_gui.py | `verified on Windows and Linux` |
| The window on Linux: tkinter look and fonts on a high-DPI screen | test_vbsetup_gui.py | `needs a real run` |
| Starter prompts in both languages, with the same titles as the Windows console (with `dev/check_starters.py`) | test_vbsetup_starters.py | `verified offline` |
| Skills install: plan, question, backup to `<skills folder>.backup/<stamp>/`, workspace rules | test_install_skills.py | `verified offline` |
| noVNC helpers: address parsing, proxy on 127.0.0.1 only, no password taken, checked download | test_connection_helpers.py, test_vbsetup_gui.py | `verified offline` |
| noVNC on a system Python that the package manager owns (PEP 668: Debian 12, Ubuntu 23.04 and newer): the system-package hint (`python3-websockify`) instead of the pip advice | test_connection_helpers.py | `verified on Linux` |
| Release zip: committed files only, reproducible: the same commit and Python version give the same zip bytes | test_build_release.py | `verified offline` |
| Install from the release zip: unzip a published release, then `install_skills.py` and `python3 installer` from inside its folder | test_build_release.py (zip contents only), test_install_skills.py | `needs a real run` |
| Privacy scan of the repository | test_check_public.py | `verified offline` |
| READMEs and docs: paired outlines, cross links, statuses | test_readme.py, test_docs.py | `verified offline` |
| Windows console: staging, build and bundle check (`console-src/verify-bundle.ps1`, CI job `console`) | none | `verified on Windows` |
| Windows console: connecting to a real server and a live Virtuoso (ssh, the bridge, the CIW) | none: checked by repeated real use, not by an automated test; the console's source code is unchanged since those runs | `verified on Windows` |
| `console.exe` on a clean Windows (no Python, no OpenSSH installed yet; SmartScreen on first run) | none | `needs a real run` |
