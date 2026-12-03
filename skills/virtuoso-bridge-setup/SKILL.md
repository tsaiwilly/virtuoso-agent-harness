---
name: virtuoso-bridge-setup
description: "Set up virtuoso-bridge-lite (Remote) from Windows, Linux or macOS for an ordinary Linux Cadence server account without admin/root privileges, or for an agent on the Virtuoso host itself. Guides SSH key setup with legacy SSH algorithm support, client installation, .env configuration, daemon deployment to /tmp, and CIW verification."
---

# Virtuoso Bridge Lite (Remote) Setup Skill

Use this skill when a user wants to install or configure `virtuoso-bridge-lite` on Windows, Linux or macOS to control Cadence Virtuoso running on a remote Linux server (e.g., `eda.example.com`) using an ordinary user account (no root/admin needed). When the agent runs on the Virtuoso host itself, see "Agent on the Virtuoso host" below.

## Core Principles & Constraints

1. **No hardcoded credentials**: Always ask the user for their remote IP/hostname, SSH port (default `22`), and SSH username. Never store passwords in files.
2. **No admin/root required on server**:
   - The remote daemon uses only Python 3 stdlib (~110 KB) and lives in `/tmp/virtuoso_bridge_<user>/...` (default) or `~/.virtuoso-bridge`.
   - **Never** install bridge files inside a shared project tree (the installer refuses a toolkit folder when it, or any folder above it, is owned by another account or writable by others, such as a mode-777 directory owned by another account; group write by the user's own private group is fine).
   - Virtuoso continues running in the user's own project directory; the bridge attaches to the live CIW via `load("...")`.
3. **Consent before server writes**: Before creating or appending `~/.ssh/authorized_keys` on the server, explain that it writes to their own home directory and get user confirmation.
4. **CIW safety**: Never touch another user's Virtuoso CIW or X11 display. Have the user paste the printed `load("...")` line into their own Virtuoso CIW.

## Option A: Launch the Installer (Recommended for Users)

- **Standalone Windows EXE (the console)**:
  Double-click the console EXE. The release attaches it as `console.exe`; a local build from `console-src/` carries the name given to `build.ps1 -OutputPath`, for example `VirtuosoBridge控制台.exe`. The distribution's separate `console-src/` directory is the build source; this Skill does not ship a duplicate console implementation.
  - Checks OpenSSH and Python 3.9+ on startup and can auto-install missing prerequisites (`Add-WindowsCapability` for OpenSSH, `winget` / official `python.org` per-user installer for Python 3.12).
  - Lets the user enter IP/Port/Username/one-time Password, test & set up passwordless SSH (via `SSH_ASKPASS` without saving the password to disk), install `virtuoso-bridge-lite`, manage multiple Virtuoso connections, copy `load(...)` / `RBStop()`, run `status`/`doctor`/`eval 1+2`, and install the portable `virtuoso-bridge-setup` & `virtuoso-control` OpenCode skills (recording `<toolkit_dir>` privately in `toolkit_dir.txt` under `.virtuoso-bridge` in the home folder, Windows `%USERPROFILE%\` or Linux `~/`, without baking user paths into `SKILL.md`).

  - "Install OpenCode Skills" includes a checkbox (checked by default) to install the design-flow turn hook (`integrations/opencode/design-flow/index.ts` in the repo, bundled as `opencode-plugin/design-flow/index.ts` → `plugins/design-flow/` beside `skills/`, in `.opencode/` or `~/.config/opencode/`). At every user message it runs `design_flow.py brief` and puts the deterministic open-gate / stall block into session instructions (`design-flow`), refusing new scripts in the design tree at `STOP`. Uncheck the box to skip installing it, or delete `plugins/design-flow/` at any time to disable it.

- **Any system (Windows, Linux, macOS): the `vbsetup` command line.** It is the one command-line installer; there is no other setup script. `<kit>` is the folder that holds `installer/` (the unzipped release or a clone of the repo; it is not inside `<skills>`). Run the commands from `<kit>`, or give its path as here:
  ```bash
  python3 <kit>/installer check                       # prerequisites; prints the install command, never runs sudo
  python3 <kit>/installer connect --host <host> --user <user>
  python3 <kit>/installer install-bridge --host <host> --user <user>
  python3 <kit>/installer install-skills --agent claude --scope user
  python3 <kit>/installer start                       # prints the load("...") line for the user's CIW
  ```
  Window version of the same steps (needs tkinter; without it the command prints the install hint): `python3 <kit>/installer gui`. It asks before every write, and every yes/no question defaults to No.

  Other commands: `profile list|add|delete|default`, `stop`, `status`, `doctor`, `eval`, `rules`, `vnc`, `lang`; `<kit>/installer/README.md` lists every flag. It lists its plan and asks before writing `~/.ssh/config`, the server's `authorized_keys`, `.env`, the agent folder or `AGENTS.md` (`--yes` skips these questions, never the host-fingerprint check; without a terminal use `--trust-fingerprint SHA256:...`). It never stores the password and installs the bridge at a pinned commit, checked by SHA-256. Exit codes: 0 done, 1 failed or declined, 2 usage error.

## Option B: Step-by-Step Guided Setup by Agent

Use these steps when driving the setup directly as an agent (OpenCode, Claude Code or another). `<kit>` is the folder that holds `installer/`, as defined in Option A.

1. **Collect target info**: Ask the user for:
   - Remote server IP / hostname
   - SSH username
   - SSH port (default `22`)
   - Whether they already have passwordless SSH set up (if not, clarify that uploading their public key requires one-time SSH authentication and user consent).
2. **Read-only server preflight** (if SSH access is available):
   - Note that some servers use `/bin/csh` as login shell; pipe bash scripts (`tr -d '\r' | bash -s`) rather than relying on bash syntax in csh.
   - Confirm `python3` exists on PATH (e.g., `/usr/bin/python3`), `/tmp` is writable, and the user's Virtuoso process is running in their intended project directory.
3. **Local SSH key & config**:
   - Ensure `~/.ssh/id_rsa` exists with an empty passphrase (important on PowerShell: never pass unescaped `""` to `ssh-keygen` directly in PowerShell 5.1; use `'""'` or Python `subprocess`).
   - Verify with `ssh-keygen -y -P '""' -f "$env:USERPROFILE\.ssh\id_rsa"`.
   - Add the legacy-compatible `Host <remote_ip>` block to `~/.ssh/config`.
   - After user consent, ensure `~/.ssh/authorized_keys` on the server contains the public key (`chmod 700 ~/.ssh`, `chmod 600 ~/.ssh/authorized_keys`), then verify `"" | ssh -o BatchMode=yes <remote_ip> "hostname"` exits `0`.
4. **Install `virtuoso-bridge-lite`**:
   - Prefer `python3 <kit>/installer install-bridge --host <host> --user <user>`: it fetches the bridge at a pinned commit and checks its SHA-256. Never download a moving branch archive.
   - `install-bridge` also creates the client `.venv`, installs the package into it and creates `.env` when it is missing (it runs `virtuoso-bridge init` itself), so do not repeat those steps by hand. `--toolkit <dir>` picks the folder; the default is `~/virtuoso-toolkit`, or the folder recorded by an earlier install. The client lands in `<toolkit>/virtuoso-bridge-lite/.venv` (Windows `.venv\Scripts\`, Linux `.venv/bin/`).
5. **Diagnose and start** (the installer runs the bridge from that `.venv`; pass `-p <profile>` for a named connection):
   - Run `python3 <kit>/installer doctor` (read-only).
   - Run `python3 <kit>/installer start`.
6. **CIW load & final verification**:
   - Give the user the exact `load("/tmp/virtuoso_bridge_<user>/.../virtuoso_setup.il")` line to paste into their own Virtuoso CIW.
   - Wait for the user to confirm they ran it in CIW, then verify:
     - `python3 <kit>/installer status`
     - `python3 <kit>/installer eval '1+2'` (expect `"3"`)
     - `python3 <kit>/installer eval 'getWorkingDir()'` (confirm expected project directory)
     - `python3 <kit>/installer doctor`

## Agent on the Virtuoso host (unverified)

Use this when the agent runs on the same Linux machine as Virtuoso. **This route has not been verified**: the installer's steps are written for a remote server, and a local mode of the upstream bridge that works without SSH has not been confirmed. So use the same installer through SSH to the machine itself, and tell the user it is unverified:

1. The machine needs an SSH server that accepts the user's key. Run `python3 <kit>/installer connect --host localhost --user <own user>` to set up the key (it lists its plan and asks first, as for a remote server). If no SSH server listens on the machine, stop and tell the user: installing one needs an administrator.
2. Run `python3 <kit>/installer install-bridge --host localhost --user <own user>`.
3. Run `python3 <kit>/installer start` and give the user the printed `load("...")` line to paste into their own CIW.
4. After the user confirms, verify with `python3 <kit>/installer status` and `python3 <kit>/installer eval '1+2'` (expect `"3"`).

If a step fails, show its output to the user and stop; do not work around it by editing the bridge's files or `.env` by hand.
