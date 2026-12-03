# Architecture

English | [繁體中文](../zh-TW/architecture.md)

This page describes the parts of the repository, how a command travels from the agent to Virtuoso, and which files the installers write, when, and how they ask first. For installation steps, see [install](install.md).

## Components

| Top-level entry | What it holds |
|---|---|
| `skills/` | The six skill folders, the only source of the skills |
| `hooks/` | The Claude Code side of the design-flow hook, and `run_python.sh`, which also starts the MCP server |
| `commands/` | The plugin's `/setup-workspace` command |
| `.claude-plugin/` | The Claude Code plugin manifest (`plugin.json`, which also declares the `analog` MCP server) and the marketplace manifest (`marketplace.json`) |
| `integrations/` | The design-flow hook for OpenCode |
| `installer/` | `vbsetup`, the cross-platform setup tool (`python3 installer <command>`) |
| `tools/` | `install_skills.py`, which copies the skills into an agent's skills folder |
| `templates/` | The workspace rules template and the starter prompts |
| `console-src/` | The C# Windows console and its build scripts |
| `dev/` | Checks, tests and release tools (see [CONTRIBUTING](../../CONTRIBUTING.md)) |
| `docs/` | These pages, in English and Traditional Chinese |
| `index.html`, `assets/` | The overview page served by GitHub Pages, and the README images |
| `.github/` | The CI and draft-release workflows, the bug-report form, the pull request template and the Dependabot settings |
| `README`, `CONTRIBUTING`, `SECURITY.md`, `CHANGELOG.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md` | The project's documents, the licence and the third-party notices |
| `.gitattributes`, `.gitignore`, `.nojekyll` | Line endings, ignored files, and the marker that makes GitHub Pages serve `index.html` as it is |

`.claude-plugin/`, `commands/` and `hooks/` sit at the top because Claude Code looks for them at the root of a plugin.

**`skills/`**: six folders, the only source of the skills. Five hold a `SKILL.md` in the Agent Skills format: `virtuoso-bridge-setup`, `virtuoso-control`, `analog-design-methodology`, `serdes-circuit-anatomy` and `virtuoso-design-sim`. The sixth, `vnc-connect`, holds the SSH and noVNC helper scripts that the others call. The scripts use only the Python standard library (3.9 or newer). The knowledge cards and offline calculators run on the agent's machine and never touch Virtuoso. Writes to Virtuoso go only through the `vb_helpers.py` wrappers in `virtuoso-design-sim`, which read back and compare every write. `analog-design-methodology/scripts/skill_mcp_server.py` is the `analog` MCP server: it speaks MCP over stdio and offers `skill_list`, `skill_search`, `skill_read` and `run_tool`; `run_tool` runs only offline tools from its allow-list. The design-flow tracker `design_flow.py` keeps each design's state in a `design_state.md` file.

**`hooks/`**: the Claude Code side of the design-flow hook.

- `hooks.json` wires it to session start, every message, `Write` and other tool calls.
- `design_flow_hook.py` runs `design_flow.py brief` at every message and adds the answer (the open gate, how to close it, a stall or stop notice) to the conversation. It refreshes that text after every tracker run, including `run_tool` of the `analog` MCP server.
- It adds a `DRIFT` notice when many tool calls or new scripts in the design folder go by without the tracker, and at the stop level it refuses the `Write` of a new script in the design folder tree.
- Any error ends with exit 0 and no output, so the hook never blocks a message.
- Its state lives in `CLAUDE_PLUGIN_DATA`, otherwise in a temporary folder of the user. On Linux and macOS a temporary folder that is a link, belongs to someone else or is open to others is not used, and the hook then does nothing.
- `run_python.sh` picks a Python 3.9 or newer for the hook and the MCP server. When there is none, it prints one line to standard error and exits 0.

**`integrations/opencode/design-flow/`**: the same hook for OpenCode (`index.ts`). It puts the brief into the session instructions under the key `design-flow`. `install_skills.py --with-hook` copies it to `plugins/design-flow/` next to the OpenCode skills folder; deleting that folder turns it off.

**`installer/`**: `vbsetup`, the cross-platform setup tool, started as `python3 installer <command>`.

- `__main__.py` and `_pycheck.py` still parse on Python 3.6, so an old interpreter prints the "install Python 3.9" hint instead of a traceback.
- `vbsetup/core/` holds the logic and no user interface:
  - `prereq.py`: prerequisite checks and distribution hints;
  - `sshsetup.py`, with the standalone `askpass.py`: OpenSSH options, the `~/.ssh/config` host entry, key choice, host-key pins and the one-time key upload;
  - `bridge.py`: the pinned and hash-checked bridge client with its venv and pip steps;
  - `envfile.py`: text-level `.env` edits in the same format as the Windows console;
  - `fsutil.py`: writes with backups and the refusal of links and shared folders;
  - `messages.py`: message codes and language detection;
  - `logbook.py`: the run log;
  - `runner.py`: child processes (the tests replace it with a fake);
  - `kit.py`: the kit's location;
  - `starters.py`: the starter prompts.
- `vbsetup/flows.py` holds the setup steps that the command line and the window share. Each step checks its inputs, lists what it will do, asks through the front end, and only then changes anything.
- `vbsetup/cli.py` is the command line: argument parsing, usage errors (exit code 2), questions on the terminal, and the pass-through commands `install-skills`, `rules` and `vnc`.
- `vbsetup/gui.py`, `gui_dialogs.py`, `gui_tasks.py` and `gui_worker.py` are the tkinter window. A step runs on a background thread (`gui_worker.py`) and asks its questions on the window's thread. Only `gui.py` and `gui_dialogs.py` import tkinter, so the command line works without it.
- `vbsetup/i18n/en.json` and `zh-TW.json` hold every sentence the user sees, with identical keys.

**`tools/install_skills.py`**: copies the skills (and the OpenCode hook) into an agent's skills folder, and writes `AGENTS.md` into a project. The release zip, `vbsetup install-skills` and `rules`, the window, and the plugin's `/setup-workspace` command all use it.

**`templates/`**: `AGENTS.template.md` (the workspace rules, English only, at most 12,000 bytes) and the starter prompts, `starters.en.json` and `starters.zh-TW.json`.

**`console-src/`**: the C# Windows console, a graphical installer for Windows. `stage-skills.ps1`, `build.ps1` and `verify-bundle.ps1` stage, build and verify it; CI does the same on Windows. It reads and writes the same `.env` as `vbsetup`, and `dev/check_starters.py` checks that its starter prompts match `templates/`.

**`virtuoso-bridge-lite`**: an upstream MIT project, not part of this repository. The installers fetch it at the pinned commit `672b451416b1ef3cc560db4196365075e94c8d4e` and check the archive's SHA-256. Its client runs on the agent's machine in a virtual environment; its daemon runs on the Virtuoso host under your own account, without root.

## Data flow

A command that reads or changes the design travels like this:

```text
agent
  -> skill script (for example vb_helpers.py)
  -> bridge client       <toolkit>/virtuoso-bridge-lite/.venv, settings from ~/.virtuoso-bridge/.env
  -> SSH tunnel          local port VB_LOCAL_PORT to remote port VB_REMOTE_PORT, with your passwordless key
  -> bridge daemon       on the Virtuoso host, your account, no root
  -> your Virtuoso CIW   after you pasted the load("...") line into it
```

The answer comes back the same way. `python3 installer start` opens the tunnel and prints the `load("...")` line; the line starts the bridge's side in the CIW you paste it into (the "CIW daemon" that `status` checks). `RBStop()` in that CIW stops it again, and `python3 installer stop` closes the tunnel. Each named connection in `.env` has its own host, account and port pair, and is chosen with `-p NAME`.

Two other paths never reach Virtuoso:

- **Knowledge and calculations**: the agent calls the `analog` MCP server or runs the scripts directly. Everything stays on the agent's machine.
- **Live view**: the browser opens `http://127.0.0.1:<port>`, served by websockify on the agent's machine, which forwards to the VNC server at `host:59xx`. The VNC password is typed only on the noVNC page.

## Files the installers write

| File | Written by | When | How it asks |
|---|---|---|---|
| `~/.ssh/config` | `connect`, the window's Set up passwordless login | When the host entry is missing or lacks a setting it needs | Listed in the plan, asked before writing; the old file is backed up as `config.bak-<UTC time>-<8 hex>` |
| `~/.ssh/id_rsa` (or `id_rsa_vb`) and `.pub` | `connect` | When there is no usable key without a passphrase | Listed in the plan ("create a new SSH key") |
| `~/.ssh/authorized_keys` on the server | `connect` | When passwordless login does not work yet | Listed in the plan; the password is sent only after you confirm the host fingerprint; one line is appended, never a rewrite |
| `~/.ssh/known_hosts` | `ssh` itself, not the installer | On the first passwordless test, ssh records a new host key (OpenSSH 7.6 or newer; older versions refuse unknown keys) | Not asked: this is OpenSSH's `accept-new` behaviour |
| `~/.virtuoso-bridge/.env` | `install-bridge`; `profile add`, `profile delete`, `profile default` | Created when missing; changed when a connection is added, deleted, updated or made the default | A plan line and a question for each change; the old file is backed up as `.env.bak-<UTC time>-<8 hex>` |
| `<toolkit>/virtuoso-bridge-lite/` and its `.venv` | `install-bridge` | When the client source is missing, or the venv does not work | The download question names the pinned commit; a replaced folder or venv is kept as `.bak-<UTC time>-<8 hex>`. A `--zip` install asks no download question |
| `~/.virtuoso-bridge/toolkit_dir.txt` | `install-bridge` | After a successful install | Not asked: it records where the client is |
| `~/.virtuoso-bridge/vbsetup.json` | `lang`, the window's language switch | When you choose a language | Not asked: it holds only the language |
| `~/.virtuoso-bridge/vbsetup.log` | Every command and the window | On every message (no passwords, no bridge output) | Not asked; rotated to `vbsetup.log.1` above 1 MB |
| The agent's skills folder | `install-skills`, `install_skills.py skills`, the window's **Install skills…** | When you run it | The plan lists each skill as new or replace; replaced skills move to `<skills folder>.backup/<stamp>/` |
| `plugins/design-flow/` (OpenCode) | The same, with `--with-hook` or the hook checkbox | When you run it | Listed in the plan; a replaced hook moves to `plugins.backup/<stamp>/` |
| `AGENTS.md`, `AGENTS.new.md`, `CLAUDE.md` in a project | `rules`, `install_skills.py rules`, the window's **Create AGENTS.md…**, `/setup-workspace` | When you run it | The plan lists each file; an existing `AGENTS.md` is never overwritten |
| `~/.virtuoso-bridge/noVNC-1.5.0/`, websockify | `vnc`, the window's Start noVNC | The first time, when they are missing | Not asked again: the first Start is the consent (see [install](install.md)) |

`--yes` answers the questions above with yes. It never skips the host-fingerprint check: on a terminal you are still asked, and without one only `--trust-fingerprint` is accepted. In the window, every question defaults to No. No step runs `sudo`.

On Linux and macOS, the temporary files for the password upload are made in a private folder under `~/.virtuoso-bridge/` and removed afterwards. When `vbsetup` rewrites `~/.ssh/config` or `.env`, the file keeps its old mode without group or other write; a new `~/.ssh/config` gets 0600. No folder on the toolkit's path may be a link (on Linux and macOS, links at or above your home folder are allowed), and on Linux and macOS no folder on it may be one that other users can change.
