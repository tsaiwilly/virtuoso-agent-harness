# Frequently asked questions

English | [繁體中文](../zh-TW/faq.md)

Questions about installing and running `vbsetup` (`python3 installer <command>`), the window (`python3 installer gui`) and the skills. The installation steps are in [install](install.md), the files each step writes in [architecture](architecture.md), and what has been verified in [verification](verification.md).

## Why does connect refuse to send the password through a jump host?

`connect` sends the password only on a direct connection that `ssh -G` confirms. When the effective SSH settings for the host contain `ProxyJump` or `ProxyCommand`, or `ssh -G` cannot read them, it stops before asking for the password:

```text
The connection to eda.example.com goes through a jump host or proxy command (ProxyJump or ProxyCommand in your SSH config), or its effective settings could not be read, so the password is not sent.
```

The password connection pins the server's host key and turns off proxies, shared master connections and forwarding. A jump host or a proxy command would add a hop that this pin does not cover, so the installer fails closed.

Register the key by hand instead:

1. Note the public key file that the message names: `~/.ssh/id_rsa.pub`, or `~/.ssh/id_rsa_vb.pub` when your `id_rsa` has a passphrase.
2. Log in to the server the way you normally do (through the jump host).
3. Append the single line of that file to `~/.ssh/authorized_keys` on the server. If the folder or file is missing, create them with mode 700 for `~/.ssh` and 600 for `authorized_keys`, the same modes the installer would use.
4. Run `python3 installer connect --host eda.example.com --user alice` again (in the window, click Test SSH). When passwordless login works, no password is needed.

The jump host itself stays in your SSH config: the installer's host entry does not change `ProxyJump` or `ProxyCommand` lines. The Windows console does not make this check before it sends the password, so for a host behind a jump host, register the key by hand there too.

## The host fingerprint does not match. What now?

Before the password is sent, `connect` lists the host keys recorded in `~/.ssh/known_hosts` for the server (for example `ssh-ed25519 SHA256:...`) and asks whether they match the fingerprint your administrator gave you. If you answer no, nothing is sent: "The host fingerprints were not confirmed. The password was not sent."

With `--trust-fingerprint SHA256:...`, a value that matches none of the recorded keys is refused ("The fingerprint given with --trust-fingerprint matches none of the recorded host keys"), the recorded keys are listed, and the command exits with 1. The option accepts the `SHA256:...` part alone or the whole listed entry.

Do not continue until the fingerprints match:

- Ask your administrator for the server's host-key fingerprints. On the server they can be shown with `ssh-keygen -lf` on the host key files.
- If the server's key really changed (for example after a reinstall), remove the old entry with `ssh-keygen -R eda.example.com` (for another port: `ssh-keygen -R "[eda.example.com]:2222"`), connect once in your own terminal, compare the fingerprint that ssh shows, and run `connect` again.

Two related messages: "No host key could be pinned" means `known_hosts` has no entry for the server; create it in your own terminal after comparing the fingerprint. A certificate or revoked marker in `known_hosts` also stops the upload; verify the host in your own terminal and register the key by hand.

## RHEL 8 says Python 3.6 is too old

On RHEL 8 (and Rocky or Alma 8), `python3` is usually Python 3.6. The installer stops at once, without a traceback, and prints:

```text
Python 3.6 is too old; Python 3.9 or newer is required.
Install Python 3.9 with: sudo dnf install python39. Then run the installer with it: python3.9 installer <command>
```

Install it, then start every command with `python3.9 installer`. The system `python3` stays as it is. The Claude Code hook finds `python3.9` by itself, because `run_python.sh` also tries `python3.14` down to `python3.9`.

## python3 installer gui says tkinter is missing

Without tkinter, `python3 installer gui` prints "Missing prerequisite: tkinter.", the install command for your distribution, and "The setup window needs tkinter. Every step also works from the command line: python3 installer --help". It exits with 1. The package is `python3-tk` on Debian, Ubuntu and openSUSE, and `python3-tkinter` on Fedora and RHEL; the printed command also names the other prerequisites.

The package must belong to the Python that runs the installer. On RHEL, CentOS, Rocky and AlmaLinux 8 to 10 the printed command already names it: with `python3.9` on RHEL 8 it is `sudo dnf install openssh-clients python39-tkinter`. On other distributions, when you run the installer with a Python other than the system `python3`, install the tkinter package of that Python; check your distribution's package list (status of the RHEL 8 package: [verification](verification.md)).

When tkinter is there but no display is (for example an SSH session without X forwarding), the window cannot open, and the installer says so and points to the command line, which does every step.

## The window looks too small or too large on a high-DPI screen

The window sizes itself to what its content needs at the current Tk scaling, up to the usable part of the screen (the screen less room for panels, a taskbar and the title bar), and it never becomes smaller than its content. On a short screen the message area gives way first, down to three lines, and then the controls above it scroll, with a scrollbar and the mouse wheel; the message area stays in view. Text wraps at a width in screen units, so it follows the scaling. The installer sets no scaling of its own; Tk takes it from the display.

The layout has been checked on Windows at a Tk scaling of 2.0 in both languages, and on short screens on Windows and Linux (status of the other cases: [verification](verification.md)). If the window does not fit, every step also works from the command line.

## How do I use several Virtuoso connections?

`.env` holds the default (unnamed) connection and any number of named ones:

```text
python3 installer profile add lab2 --host eda.example.com --user alice
python3 installer start -p lab2
```

- `profile add` picks a free local and remote port pair in the 65000-65499 range and asks before writing. A name has 1 to 24 letters, digits or underscores, is not `default`, and is matched without regard to case.
- `-p NAME` selects the connection for `start`, `stop`, `status`, `doctor`, `eval` and `install-bridge`. Paste the `load(...)` line from `start -p lab2` into that Virtuoso's CIW.
- To move one CIW to another Virtuoso, first paste `RBStop()` into the CIW you were using, then paste the new `load(...)` line.
- `profile list` shows every connection; `*` marks the default in `.env`. `profile delete NAME` stops that connection's tunnel first, then removes it; the default connection cannot be deleted.
- `install-bridge -p NAME` needs an existing `.env`. On a fresh machine, set up the default connection first and add named ones afterwards.

In the window, the connection picker, **Add…**, **Delete** and **Set as default** do the same, and the buttons act on the picked connection. After **Set as default**, pick that connection in the list to run it: the entry named `default` (the connection without a name) refuses to run while `.env` names another default.

## What happens when VB_PROFILE points to another connection?

`python3 installer profile default lab2` writes `VB_PROFILE=lab2` into `.env`; `profile default default` removes it again. From their next step on, agent jobs that run the bridge without `-p` use that connection (an environment variable or a venv setting can still take precedence). Let running jobs finish before you change it.

The installer's own `start`, `stop`, `status`, `doctor` and `eval` without `-p` always mean the unnamed connection. Before they run, they ask the bridge client which connection it resolves (`profile show`), and they refuse when it is not the unnamed one:

```text
The default connection could not be confirmed, so the command was not run (the bridge CLI may be too old for 'profile show', or VB_PROFILE points to another connection).
```

Use `-p lab2` for the named connection, or run `profile default default`, or clear `VB_PROFILE` in `.env`, the environment or the venv. If the bridge client is too old for `profile show`, update it first. `profile list` warns when `VB_PROFILE` names a connection that is not in the file, and the window's starter prompts warn when `VB_PROFILE` makes another connection the default than the one you picked.

## Why does stop -p return 1 while other tunnels are running?

`python3 installer stop -p NAME` runs the bridge client's `stop` for that connection and reports a failure when the client exits with a non-zero code. The pinned client is expected to exit with 1 from `stop -p NAME` while tunnels of other connections are still running; the Windows console behaves the same (status: [verification](verification.md)). The installer then prints "The bridge 'stop' command failed (exit code 1)." and returns 1.

`profile delete NAME` stops the tunnel first. When that stop fails, it ends with "The tunnel of 'NAME' could not be confirmed as stopped, so its settings were not deleted." and `.env` is unchanged.

The exit code alone does not tell you whether the tunnel is still up; `python3 installer status -p NAME` does. To delete a connection, stop the tunnels of the other connections first, so that its tunnel is the last one, then run `profile delete NAME` again.

## .env is read-only

On Windows, when `~/.virtuoso-bridge/.env` has the read-only attribute, a change to it fails with "<path> is read-only. Make it writable and try again." The file stays as it was, and no temporary or backup file is left in the folder. Clear the attribute (in the file's Properties, or with `attrib -r` on the file) and run the command again.

On Linux and macOS, the file's own write bit does not stop the rewrite, because the folder's permissions decide: the change goes through and the file keeps its read-only mode. A test covers this, and it passes in CI on Ubuntu.

An `.env` that is not UTF-8 is not read or changed: re-save it as UTF-8 without changing its contents, and try again.

## Where is the log?

In `~/.virtuoso-bridge/vbsetup.log` (on Windows, in `.virtuoso-bridge` in your user folder). Each line has the UTC time, the level and the message in English, whichever language you see. Passwords and the bridge client's own output are never written to it. Above 1 MB the log is renamed to `vbsetup.log.1`, so one older file is kept. The window's Messages pane shows the same messages plus the bridge output. `install_skills.py`, also when run through `install-skills` or `rules`, prints to the terminal only.

## How do I remove everything?

1. In your CIW, paste `RBStop()`. Then run `python3 installer stop`, and `stop -p NAME` for each named connection.
2. Skills: delete the six folders (`analog-design-methodology`, `serdes-circuit-anatomy`, `virtuoso-bridge-setup`, `virtuoso-control`, `virtuoso-design-sim`, `vnc-connect`) from the agent's skills folder, and `<skills folder>.backup/` if you no longer need it. OpenCode hook: delete `plugins/design-flow/` (and `plugins.backup/`).
3. Claude Code plugin: disable it with `/plugin disable virtuoso-agent-harness@virtuoso-agent-harness`, or remove it with Claude Code's own plugin commands.
4. Workspace rules: remove `AGENTS.md`, `AGENTS.new.md` and the `@AGENTS.md` line in `CLAUDE.md` by hand; they may hold your own edits.
5. Bridge client: delete `<toolkit>/virtuoso-bridge-lite/` and any `virtuoso-bridge-lite.bak-*` folders. The toolkit folder is `~/virtuoso-toolkit` unless `~/.virtuoso-bridge/toolkit_dir.txt` names another one.
6. `~/.virtuoso-bridge/`: it holds `.env` and its backups, `toolkit_dir.txt`, `vbsetup.json`, the logs and `noVNC-1.5.0/`. The Windows console uses the same `.env`, so deleting it removes the console's connections too.
7. websockify: `python3 -m pip uninstall websockify`, with the Python that installed it.
8. SSH: the host entry in `~/.ssh/config` (and the `config.bak-*` files), the key if you made it only for this (`~/.ssh/id_rsa` or `~/.ssh/id_rsa_vb`; other tools may use `id_rsa`), and the line with that public key in `~/.ssh/authorized_keys` on the server.

The files that the bridge client keeps on the server belong to `virtuoso-bridge-lite`; see its own documentation.

## On Linux, is the copied text still on the clipboard after I close the window?

Yes, when `wl-copy`, `xclip` or `xsel` is installed; otherwise paste it before you close the window.

- **The window**: on Linux, Tk's own clipboard empties when the window closes, unless a clipboard manager takes it over. So the window also hands the text to `wl-copy`, `xclip` or `xsel`: it tries those found on PATH in that order, and the first one that takes the text keeps it after the window closes. Without any of them, or when all of them fail, the window says: "Paste it before you close this window". On Windows and macOS the copied text stays after the window closes.
- **The command line**: `python3 installer start --copy` tries `wl-copy`, then `xclip -selection clipboard`, then `xsel --clipboard --input` (`pbcopy` on macOS, `clip` on Windows). When none works, it says "No clipboard tool worked; copy the load(...) line above by hand."

Status on a real Linux desktop (X11 or Wayland): [verification](verification.md).

## The analog tools or the design-flow notices do not appear in Claude Code

The plugin starts the `analog` MCP server and the design-flow hook with `bash`, through `hooks/run_python.sh`. Check both:

- `bash` is on PATH. On Windows, Git Bash must come first: in Command Prompt, `where bash` (in PowerShell, `where.exe bash`) must list `C:\Program Files\Git\bin\bash.exe` before `C:\Windows\System32\bash.exe`. [Install](install.md) says how to fix the order.
- A Python 3.9 or newer is on PATH: `python3 --version` (on Windows, `py -3 --version`). When the script finds none, it prints "virtuoso-agent-harness: Python 3.9 or newer was not found on PATH, so nothing was run." to standard error and exits 0, so nothing is blocked and nothing is started.

In Claude Code, `/mcp` shows the state of the `analog` server. After you fix PATH, restart Claude Code. The design-flow notices appear only in a project with an active design, that is, one with a `design_state.md` file.

## How do I register the analog MCP server for an agent other than Claude Code?

The Claude Code plugin declares the `analog` server in `.claude-plugin/plugin.json`, so Claude Code starts it by itself. `install_skills.py` and `vbsetup` copy the skills but do not register the server with any agent.

The server is `skill_mcp_server.py` in `analog-design-methodology/scripts/`, inside the skills folder you installed. It uses only the Python standard library, needs no network, and speaks MCP over stdio (one JSON-RPC message per line). Its command line is a Python 3.9 or newer interpreter followed by the script path, with no arguments:

```text
python3 <skills folder>/analog-design-methodology/scripts/skill_mcp_server.py
```

Register that command as a local (stdio) MCP server named `analog` in your agent's MCP settings; the exact format depends on the agent, so follow its documentation. The agent then starts the server itself. Two options help:

- `--selftest` starts the server, calls every tool once and prints `SELFTEST PASS` or the item that failed.
- `--opencode-config` prints registration options for OpenCode with this machine's paths (`--name` changes the server name it prints; the default is `analog`).

The server offers four tools: `skill_list`, `skill_search`, `skill_read` and `run_tool` (offline tools from an allow-list only).

## Start noVNC says the system's package manager owns this Python

On Debian 12, Ubuntu 23.04 and newer (including 24.04 LTS), and other systems that mark their Python as externally managed (PEP 668), pip refuses to install into the system `python3` ("externally-managed-environment"), and when pip is missing, `ensurepip` is disabled for that Python. The automatic websockify install fails there, and the pip and wheel-folder advice would fail too, so the output names the system package instead:

```text
fix:   this Python is managed by the system's package manager (PEP 668), so pip may not install into it.
       Install the system package: sudo apt install python3-websockify
```

Run that command (on Fedora and the RHEL family it is `sudo dnf install python3-websockify`; on other systems, install websockify with your package manager), then click Start noVNC again or run `python3 installer vnc` again. The installer never runs `sudo` itself and never forces pip with `--break-system-packages`. A virtual environment is not affected: when you start the installer from one, pip installs websockify into it (status: [verification](verification.md)).

## Can I install without internet access?

Partly:

- **The skills**: the release zip and `install_skills.py` need no network.
- **The bridge client**: `install-bridge --zip FILE --sha256 HEX` takes the source from a local archive, but pip still installs the client's dependencies from PyPI, so the machine needs access to PyPI.
- **noVNC and websockify**: when the automatic install fails, the output says how to add them by hand. For websockify: on another PC run `pip download websockify -d wheels`, copy the folder, then run `<python> -m pip install --no-index --find-links wheels websockify` with the Python that runs the installer. Where the package manager owns that Python (see the previous question), install `python3-websockify` from your distribution's packages instead. For noVNC: download the 1.5.0 zip with a browser and extract it so that `~/.virtuoso-bridge/noVNC-1.5.0/vnc.html` exists.

## install-bridge stops with a hash mismatch

`install-bridge` downloads the bridge client at the pinned commit and checks the archive against a fixed SHA-256. When they differ, it stops with "The bridge client archive does not match the pinned SHA-256. Nothing was replaced.", and the installed client stays as it was.

The archive is the one GitHub generates for that commit. If GitHub ever generates it again with other bytes, the hash no longer matches, although the source is the same; a mismatch can also mean that something on the way, such as a proxy, changed the download. Do not work around the check. Either get the archive from a trusted copy and install it with `python3 installer install-bridge --zip FILE --sha256 HEX`, giving the SHA-256 you got from the same trusted source (see [install](install.md)), or update to a release of this kit that carries the new hash.
