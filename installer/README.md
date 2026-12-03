# vbsetup: the cross-platform installer

English | [繁體中文](README.zh-TW.md)

`vbsetup` sets up the Virtuoso bridge and the agent tools over SSH. It runs on Linux and Windows, and is expected to work on macOS (tested in CI on macOS). Run it from the repo root or inside the unzipped release folder (`virtuoso-agent-harness-skills-<version>/`):

```text
python3 installer <command> [options]
```

On Windows, type `py installer <command>` (or `python installer <command>`) instead of `python3 installer`.

Requirements: Python 3.9 or newer (standard library only) and an OpenSSH client (`ssh`, `ssh-keygen`). Tk (tkinter) is needed only by the window, `python3 installer gui`. On Windows you can also use the Windows console in `console-src/`; both read and write the same `.env`.

If `python3` is older than 3.9 (for example an older system Python), the installer stops and prints the command that installs Python 3.9 on your distribution. Then run it with that interpreter: `python3.9 installer <command>`.

Shortest flow:

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

Every command accepts `-h`. Messages follow `python3 installer lang`.

## Commands

### check

Checks Python, the virtual-environment module and OpenSSH. When something is missing it prints the install command for your distribution; it never runs it.

```text
python3 installer check
```

### connect

Sets up passwordless SSH to the Virtuoso host: creates a key if needed, adds a `Host` block to `~/.ssh/config`, and uploads the public key to the server's `authorized_keys`.

- `--host HOST`, `--user USER` (both required), `--port N` (default 22)
- `--password-stdin`: read the SSH password from the first line of standard input
- `--trust-fingerprint SHA256:...`: accept the host key with exactly this fingerprint (required when there is no terminal)
- `--yes`: do not ask before writing (the host fingerprint is still checked)

If the connection goes through a jump host or a proxy command (`ProxyJump` or `ProxyCommand` in your SSH config), `connect` does not send the password. Register the key by hand instead: append the public key that `connect` names (for example `~/.ssh/id_rsa.pub`) to `~/.ssh/authorized_keys` on the server, then run `connect` again.

```text
python3 installer connect --host eda.example.com --user alice
```

### install-bridge

Installs or updates the bridge client (`virtuoso-bridge-lite`) and the `.env` file.

- `--host HOST`, `--user USER`: needed when `.env` does not exist yet; otherwise they update the connection
- `-p, --profile NAME`: named connection (the default connection when left out)
- `--toolkit DIR`: folder that holds `virtuoso-bridge-lite`
- `--zip FILE` and `--sha256 HEX`: install from a local archive instead of downloading (give both)
- `--yes`

Installing the client needs access to PyPI, because pip installs its dependencies, even with `--zip`.

The toolkit folder must not be one that other users can change: on Linux and macOS, `install-bridge` refuses a folder, or any folder above it, that belongs to someone else or is group- or world-writable without the sticky bit. Group write is fine when the group is your own private group: your primary group, named after you, with no other listed member (Ubuntu and Debian make one per user, and their umask 0002 makes your new folders group-writable). It also refuses to install through a symbolic link; on Linux and macOS, links at or above your home folder (such as a home folder on NFS) are fine.

```text
python3 installer install-bridge --host eda.example.com --user alice
```

### profile

Lists, adds, deletes or chooses the connections in `.env`.

- `profile list`
- `profile add NAME --host HOST --user USER [--yes]`
- `profile delete NAME [--yes]` (stops that connection first; `default` cannot be deleted)
- `profile default NAME|default [--yes]`: the connection used when `-p` is left out

```text
python3 installer profile add lab2 --host eda.example.com --user alice
```

### start

Starts the bridge and prints the `load("...")` line for your own Virtuoso CIW.

- `-p, --profile NAME`
- `--copy`: also copy the `load(...)` line to the clipboard

```text
python3 installer start --copy
```

### stop

Stops the SSH tunnel. Option: `-p, --profile NAME`.

```text
python3 installer stop
```

### status

Shows the local settings and the bridge status. Option: `-p, --profile NAME`.

```text
python3 installer status
```

### doctor

Runs the prerequisite check and the bridge health check. Option: `-p, --profile NAME`.

```text
python3 installer doctor
```

### eval

Runs one SKILL expression through the bridge. Option: `-p, --profile NAME`.

```text
python3 installer eval "1+2"
```

### install-skills

Copies the skills into an agent's skills folder. It passes its options to `tools/install_skills.py skills`: `--agent {claude,opencode,codex}`, `--scope {user,project}`, `--project DIR`, `--dest DIR`, `--with-hook`, `--yes`, `--dry-run`. With `--scope user` the skills go to the agent's user folder: `~/.claude/skills`, `~/.config/opencode/skills` or `~/.agents/skills` (Codex).

```text
python3 installer install-skills --agent claude --scope user
```

### rules

Writes `AGENTS.md` into a project. It passes its options to `tools/install_skills.py rules`: `--project DIR` (required), `--yes`, `--dry-run`. An existing `AGENTS.md` is never overwritten.

```text
python3 installer rules --project /path/to/project
```

### vnc

Sets up the noVNC remote desktop. It passes its options to `skills/vnc-connect/setup_vnc.py`; the password is typed only in the browser.

```text
python3 installer vnc --help
```

### gui

Opens the same steps in a window (`python3 installer gui`).

```text
python3 installer gui
```

The window has:

- A connection picker (from `.env`) with host, port, account and one-time password fields; it runs the prerequisite check at startup.
- The **Check prerequisites**, **Test SSH**, **Set up passwordless login** and **Install / update bridge** buttons, and the **Start**, **Stop**, **Status**, **Diagnose** and **Test: eval 1+2** buttons. The bridge is installed from the pinned download only; the local-zip install (`--zip`) exists only on the command line.
- After **Start**, the `load(...)` line with a **Copy** button (paste it only into your own CIW) and **Copy RBStop()**.
- Saved connections: **Add…**, **Delete**, **Set as default**.
- Skills: **Install skills…** for an agent (user or project scope, with the optional design-flow hook), and **Create AGENTS.md…**. When `AGENTS.md` already exists, the rules go to `AGENTS.new.md` for you to merge by hand.
- noVNC: enter `host:display` and click **Start noVNC**; the hint says a system VNC viewer can also connect to `host:59xx`.
- **Starter prompts…** opens the 20 starter prompts: pick one, edit it, and copy it with **Copy this starter**, which warns about unfilled `<...>` fields.
- A language switch (English / 繁體中文), remembered, and a run log.

It needs tkinter. When Python has none, `installer gui` prints how to install it (`python3-tk` on Debian, Ubuntu and openSUSE, `python3-tkinter` on Fedora and RHEL; for another Python on RHEL 8 to 10 that Python's package, such as `python39-tkinter`) and suggests the command-line commands above, which work without it.

### lang

Shows or sets the language (`en` or `zh-TW`).

```text
python3 installer lang zh-TW
```

## Safety rules

- The password is never stored or logged. It reaches `ssh` only through a one-shot askpass environment variable, never through the command line or a file.
- Before a password is sent, you must confirm the host fingerprint taken from `known_hosts`. `--yes` never skips this. Without a terminal (for example with piped input) the question is not asked: pass `--trust-fingerprint SHA256:...`, or no password is sent. A `--trust-fingerprint` that matches none of the recorded keys is refused. With no pinned host key, no password is sent.
- The password is never sent through a jump host or a proxy command; register the key by hand instead (see `connect`).
- Nothing runs `sudo`. `check` only prints the install command for your distribution.
- The tool lists its plan and asks before writing `~/.ssh/config`, the server's `authorized_keys`, `.env`, the agent folder or `AGENTS.md`. `--yes` skips these questions.
- `~/.ssh/config` and `.env` are backed up before they change, as `<file>.bak-<UTC time>-<8 hex>`. The server's `authorized_keys` only gets one appended line with your public key.
- The bridge client is installed at a pinned commit, `672b451416b1ef3cc560db4196365075e94c8d4e`. Its zip is verified by SHA-256 before anything is replaced; on a mismatch the old client is left as it was.
- The window follows the same rules: every write is listed and asked first, and every yes/no question defaults to No. In the fingerprint dialog, Enter, Escape and closing the window all mean No. The password field is cleared as soon as it is read.
- For the default connection, `start`, `stop`, `status`, `doctor` and `eval` first confirm that the bridge CLI resolves the default profile. If it does not, they refuse to run.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | failure, or you declined a question |
| 2 | usage error (bad or missing argument) |

## Files

All under `~/.virtuoso-bridge/` in your home folder:

- `.env`: the connections, shared with the Windows console
- `toolkit_dir.txt`: where `virtuoso-bridge-lite` lives
- `vbsetup.json`: the language setting
- `vbsetup.log`: what the tool did (no passwords); at 1 MB it is rotated to `vbsetup.log.1`
