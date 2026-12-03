# Installing Virtuoso AI Skills

English | [繁體中文](../zh-TW/install.md)

This page covers the four ways to install from the [README](../../README.md) in more detail, the `vbsetup` command line and window, the Windows console, the packages each Linux distribution needs, offline installs, noVNC, how to check that it works, what to do when something fails, and how to undo a change. Every `vbsetup` command and flag is also listed in [installer/README.md](../../installer/README.md). The example host is `eda.example.com` and the example account is `alice`.

## Terms used on this page

- **skill (agent skill)**: a folder with a `SKILL.md` that tells the agent how to do one job. Not the same as **SKILL**, Cadence's scripting language that Virtuoso runs.
- **CIW**: Virtuoso's Command Interpreter Window, where SKILL commands are typed.
- **bridge**: `virtuoso-bridge-lite`, a separate open-source project. Its client runs on your machine, opens an SSH tunnel and sends SKILL commands. Its daemon runs on the server under your account and hands them to the CIW where you pasted the `load("...")` line.
- **connection (profile)**: one server entry in `~/.virtuoso-bridge/.env` (host, account, port pair). Commands pick one with `-p NAME`.
- **MCP**: the Model Context Protocol, the standard way an agent calls local tools. The `analog` MCP server gives the agent knowledge search and the offline calculators.
- **hook**: a small program the agent runs at set moments (every message, before a write). The design-flow hook reminds the agent of the open design gate.
- **noVNC**: a VNC viewer that runs in your browser. Here it shows the server's Virtuoso desktop.

## Which way to choose

| Way | Where the agent runs | What it installs |
|---|---|---|
| 1. Claude Code plugin | Claude Code, on any system | The skills, the `analog` MCP server and the design-flow hook |
| 2. Release zip and `install_skills.py` | Any agent that reads `SKILL.md` folders (Claude Code, OpenCode, Codex) | The skills; optionally the OpenCode design-flow hook and the workspace rules (`AGENTS.md`) |
| 3. Windows console | Windows, with Virtuoso on a Linux server | Passwordless SSH, the bridge client, the skills for OpenCode, noVNC |
| 4. `vbsetup` (`python3 installer <command>`) | Linux or Windows (macOS: expected to work; tested in CI on macOS), with Virtuoso on a remote server | Passwordless SSH, the bridge client and `.env`, the skills, `AGENTS.md`, noVNC |

Ways 1 and 2 install only the agent side. To drive a Virtuoso that runs on another machine, the agent also needs the bridge client, which way 3 or way 4 installs. The steps are independent, so you can, for example, install the skills with way 1 and the bridge with `python3 installer install-bridge`.

When the agent runs on the Virtuoso host itself, install the skills (way 1 or 2), then run way 4 against the machine itself: `python3 installer connect --host localhost --user <you>`, `python3 installer install-bridge --host localhost --user <you>` and `python3 installer start`. Paste the printed `load("...")` line into your CIW. This needs an SSH server on that machine, and the route has not been verified yet (see [verification](verification.md)).

## 1. Claude Code plugin

```text
claude plugin marketplace add tsaiwilly/virtuoso-agent-harness
claude plugin install virtuoso-agent-harness@virtuoso-agent-harness
```

The plugin brings three things:

- The six skill folders under `skills/`.
- The `analog` MCP server, declared in `.claude-plugin/plugin.json`. It runs `skills/analog-design-methodology/scripts/skill_mcp_server.py`, which gives the agent knowledge search and the offline calculators as tools.
- The design-flow hook, wired in `hooks/hooks.json` (at session start, at every message, before a `Write`, and after tool calls).

The hook and the MCP server are started with `bash` through `hooks/run_python.sh`, so `bash` must be on PATH (on Windows, Git Bash). The script uses the first Python 3.9 or newer it finds: `python3`, then `python3.14` down to `python3.9`, then `python` and `py -3` (Git Bash, MSYS and Cygwin try `py -3`, `python` and `python3` first). When none is found, it prints one line to standard error, "virtuoso-agent-harness: Python 3.9 or newer was not found on PATH, so nothing was run.", and exits 0: the hook never blocks your message, and the `analog` MCP server does not start.

On Windows, Git Bash must come first. In Command Prompt run `where bash` (in PowerShell, `where.exe bash`; plain `where` there means something else and prints nothing): the list must show `C:\Program Files\Git\bin\bash.exe` before `C:\Windows\System32\bash.exe`, which starts WSL instead of Git Bash. If it does not, add `C:\Program Files\Git\bin` to the system PATH above `C:\Windows\System32` (Windows search: "Edit the system environment variables", then **Environment Variables…** and **Path** under **System variables**; the system PATH is searched before your user PATH, and changing it needs administrator rights), then restart Claude Code (status: [verification](verification.md)).

For the workspace rules, run `/setup-workspace` in a project (it is shown as `/virtuoso-agent-harness:setup-workspace`). It first shows the plan with `--dry-run`, asks, and only after a clear yes writes `AGENTS.md` and a `CLAUDE.md` that holds the line `@AGENTS.md`. An existing `AGENTS.md` is left as it is, and the rules go to `AGENTS.new.md` for you to merge.

To turn the hook off, disable the plugin (`/plugin disable virtuoso-agent-harness@virtuoso-agent-harness`) and install the skills with way 2 instead.

## 2. Release zip and install_skills.py

Download `virtuoso-agent-harness-skills-<version>.zip` from the [Releases page](https://github.com/tsaiwilly/virtuoso-agent-harness/releases) and unzip it. It unpacks into one folder, `virtuoso-agent-harness-skills-<version>/`, which holds `skills/`, `templates/`, `integrations/`, `installer/`, `tools/install_skills.py`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, the two READMEs, `docs/`, the two `CONTRIBUTING` files, `SECURITY.md` and `CHANGELOG.md`. Run the commands from inside that folder:

```text
python tools/install_skills.py skills --agent claude   --scope user
python tools/install_skills.py skills --agent opencode --scope project --project <your project> --with-hook
python tools/install_skills.py skills --agent codex    --scope project --project <your project>
python tools/install_skills.py rules  --project <your project>
```

On Linux and macOS use `python3` instead of `python` (on RHEL 8: `python3.9`). On Windows, type `py tools/install_skills.py …` (or `python tools/install_skills.py …`): with the default options of the python.org installer only `py` is on PATH, and `python` leads to the Microsoft Store instead.

To check the download, save `SHA256SUMS.txt` from the same release next to the zip and run `sha256sum -c --ignore-missing SHA256SUMS.txt`. Where `sha256sum` has no `--ignore-missing` (GNU coreutils older than 8.25, for example on RHEL 7), run `sha256sum <zip>` and compare its output with the zip's line in that file. On Windows or macOS, compare the output of `Get-FileHash <zip> -Algorithm SHA256` (PowerShell) or `shasum -a 256 <zip>` with the zip's line in that file; `Get-FileHash` prints the hash in capital letters, the same value as the lower-case one in the file.

Options of `skills`: `--agent {claude,opencode,codex}` (required), `--scope {user,project}` (default `user`), `--project DIR` (default: the current folder), `--dest DIR` (install into this folder instead), `--with-hook`, `--yes`, `--dry-run`. Options of `rules`: `--project DIR` (required), `--yes`, `--dry-run`.

Where the skills go:

| Agent | `--scope user` | `--scope project` |
|---|---|---|
| `claude` | `~/.claude/skills` | `<project>/.claude/skills` |
| `opencode` | `~/.config/opencode/skills` | `<project>/.opencode/skills` |
| `codex` | `~/.agents/skills` | `<project>/.agents/skills` |

What happens:

- The plan comes first: each skill is listed as `new` or `replace`. Nothing is written until you answer `y` (or `yes`); `--dry-run` prints the plan and stops, and `--yes` skips the question.
- A skill folder with the same name is moved, not deleted, to `<skills folder>.backup/<stamp>/`, outside the folder the agent scans. Other skills in the folder are not touched.
- `--with-hook` for `opencode` copies the design-flow hook to `plugins/design-flow/` next to the skills folder (for example `.opencode/plugins/design-flow/`); an existing copy is moved to `plugins.backup/<stamp>/design-flow`. For `claude` it prints the plugin commands instead, because the hook comes with the plugin. Codex has no hook; the skills work without it.
- `rules` writes `AGENTS.md`. When `AGENTS.md` already exists it is never overwritten: the rules go to `AGENTS.new.md` (replacing an earlier `AGENTS.new.md`). It also creates `CLAUDE.md` with the line `@AGENTS.md`, or appends that line to an existing `CLAUDE.md`, or does nothing when the line is already there.
- Afterwards, reload the agent's skills (OpenCode: `/reload`) or start a new session.

Exit codes: 0 done, 1 declined or failed, 2 usage error (for example a destination inside the kit's own `skills/` folder).

## 3. Windows: the C# console

The Windows console is a graphical installer for Windows. Take the EXE attached to a release on the [Releases page](https://github.com/tsaiwilly/virtuoso-agent-harness/releases), where it is named `console.exe`, or build it from `console-src/` with the steps in [console-src/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/console-src/README.md). `build.ps1` uses the .NET Framework 4 `csc.exe` that ships with Windows, and the built EXE gets the name given to its `-OutputPath`, for example `VirtuosoBridge控制台.exe`.

`console.exe` is not code-signed, so Windows SmartScreen may show "Windows protected your PC" the first time. Compare the file with `SHA256SUMS.txt` on the release page (`Get-FileHash console.exe -Algorithm SHA256` in PowerShell; it prints the hash in capital letters, the same value as the lower-case one in the file), then choose **More info → Run anyway**, or build the EXE yourself from `console-src/`.

The console's window is in Traditional Chinese; for an English window, use the `vbsetup` window (`py installer gui`, way 4). It:

- checks OpenSSH and Python 3.9 or newer at startup and, after asking, can install what is missing;
- takes the host, SSH port, account and a one-time password, tests SSH and sets up passwordless SSH (the password is not saved);
- installs `virtuoso-bridge-lite` at the same pinned commit as `vbsetup`, and manages several Virtuoso connections;
- copies the `load(...)` line and `RBStop()`, and runs status, doctor and `eval 1+2`;
- installs the skills for OpenCode, for one project or for the user, with an optional design-flow hook;
- starts noVNC and shows the 20 starter prompts.

The console and `vbsetup` read and write the same `.env` in `.virtuoso-bridge` in your home folder, so connections made in one show up in the other.

## 4. The vbsetup command line (Linux or another system, over SSH)

`vbsetup` needs Python 3.9 or newer (standard library only) and an OpenSSH client (`ssh`, `ssh-keygen`). It runs on Linux and Windows, and is expected to work on macOS (tested in CI on macOS). Run it from inside the unzipped release folder or from a clone. To clone instead: `git clone https://github.com/tsaiwilly/virtuoso-agent-harness.git`.

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

On Windows, type `py installer <command>` (or `python installer <command>`) instead of `python3 installer`.

What each step does:

1. `check` checks Python, the virtual-environment module and OpenSSH. When something is missing it prints the install command for your distribution (see the next sections); it never runs it.
2. `connect` sets up passwordless SSH. It lists its plan (which key, whether `~/.ssh/config` changes, the upload to the server) and asks first. It creates `~/.ssh/id_rsa` when there is no key; when `id_rsa` has a passphrase it uses `~/.ssh/id_rsa_vb` instead. When passwordless login does not work yet, it shows the host-key fingerprints recorded in `known_hosts` and asks you to compare them with the ones your administrator gave you. Only after a yes does it send the password, once, to append your public key to `~/.ssh/authorized_keys` on the server.
3. `install-bridge` installs the bridge client into `<toolkit>/virtuoso-bridge-lite/` (default toolkit: `~/virtuoso-toolkit`, or the folder recorded by an earlier install; `--toolkit DIR` picks another one). It downloads the pinned commit only after you agree, checks the zip's SHA-256, creates `.venv` there, installs the client into it with pip, and creates `~/.virtuoso-bridge/.env` for the default connection when there is none yet. With an existing `.env`, a new `--host` or `--user` updates that connection. It asks before creating or changing `.env`.
4. `install-skills` passes its options to `tools/install_skills.py skills` (way 2), and `rules` passes its options to `tools/install_skills.py rules`. Skip `install-skills` if you installed the Claude Code plugin (way 1): the plugin already brings the skills.
5. `start` starts the bridge and prints the `load("...")` line. Paste it only into your own Virtuoso CIW. `--copy` also puts it on the clipboard.

Then check the link with `python3 installer status`, `python3 installer doctor` or `python3 installer eval "1+2"` (see [Check that it works](#check-that-it-works)). Other commands: `stop`, `profile list|add|delete|default`, `vnc`, `gui` and `lang`.

Without a terminal (for example in a script), `connect` reads the password from the first line of standard input with `--password-stdin` and needs `--trust-fingerprint SHA256:...` to accept the host key. `--yes` skips the questions before writing, never the fingerprint check. Exit codes: 0 success, 1 failure or a declined question, 2 usage error.

Messages are in English or Traditional Chinese. `python3 installer lang zh-TW` (or `lang en`) sets the language and remembers it; the `VBSETUP_LANG` environment variable takes precedence over the saved choice.

## The vbsetup window

`python3 installer gui` opens the same steps in a window. It needs tkinter; without it the command prints how to install it and suggests the command line, which works without it.

The window has:

- a connection picker (from `.env`) with host, SSH port, account and a one-time password field; the prerequisite check runs when the window opens;
- the **Check prerequisites**, **Test SSH**, **Set up passwordless login** and **Install / update bridge** buttons, and **Start**, **Stop**, **Status**, **Diagnose** and **Test: eval 1+2**;
- after **Start**, the `load(...)` line with a **Copy** button, and **Copy RBStop()**;
- saved connections: **Add…**, **Delete**, **Set as default**;
- skills: **Install skills…** for an agent (user or project scope, with the optional design-flow hook), and **Create AGENTS.md…**;
- noVNC: enter `host:display` and click **Start noVNC**;
- **Starter prompts…**: pick one of the 20 starter prompts, fill in its `<...>` fields and copy it with **Copy this starter**;
- a language switch (English / 繁體中文), remembered, and the message log.

The window follows the same rules as the command line: every write is listed and asked first, and every yes/no question defaults to No. In the fingerprint dialog, Enter, Escape and closing the window all mean No. The password field is cleared as soon as it is read. The bridge is installed from the pinned download only; the local-zip install (`--zip`) exists only on the command line.

## Prerequisites by distribution

`check` and `gui` read `ID` and `ID_LIKE` in `/etc/os-release` and print one command for your package manager. These are the commands printed when the OpenSSH client or venv support is missing (and, for `gui`, tkinter):

| Package manager | Distributions recognised | Command printed |
|---|---|---|
| apt | Debian, Ubuntu | `sudo apt install openssh-client python3-venv python3-tk` |
| dnf | RHEL, Fedora, CentOS, Rocky, AlmaLinux | `sudo dnf install openssh-clients python3-tkinter` |
| zypper | SUSE | `sudo zypper install openssh python3-tk` |

On RHEL, CentOS, Rocky and AlmaLinux 8, 9 and 10, `python3-tkinter` belongs to the system `python3` (Python 3.6 on 8, 3.9 on 9, 3.12 on 10). When another Python runs the installer, the command names that Python's Tk package instead: `python39-tkinter` for `python3.9` on RHEL 8, or `python3.11-tkinter` for `python3.11`.

When the Python running the installer is older than 3.9, it prints instead:

| Package manager | Command printed |
|---|---|
| apt | `sudo apt install python3.9 python3.9-venv` |
| dnf | `sudo dnf install python39` |
| zypper | `sudo zypper install python39` |

Then run the installer with that interpreter: `python3.9 installer <command>`. On another distribution, the installer says to install an OpenSSH client, Python 3.9 or newer with venv support, and Tk with your package manager. On Windows, it points to the Windows console, or to installing Python 3.9 or newer and OpenSSH by hand. The installer never runs `sudo` itself.

## Offline installs with --zip

`install-bridge --zip FILE --sha256 HEX` installs the bridge client from a local archive instead of downloading it. Give both: the archive, and the SHA-256 you got from a trusted source. A hash that does not match, an archive that is not a bridge client source tree, or an archive with an unsafe path or link is refused, and nothing is replaced.

The `--zip` install still needs access to PyPI: pip installs the client's dependencies into the virtual environment, even when the source comes from the archive. A machine with no route to PyPI (or to a PyPI mirror that pip is set up to use) cannot finish `install-bridge`.

## noVNC: the first Start

noVNC shows the remote desktop of the Virtuoso session in your browser, through a proxy on this machine that listens on 127.0.0.1 only. In the window, enter the VNC address as `host:display` (for example `eda.example.com:12`; displays 0 to 99 mean port 5900 plus the display, larger numbers are a port) and click Start noVNC. From the command line, `python3 installer vnc` passes its options to `skills/vnc-connect/setup_vnc.py` (`python3 installer vnc --help` lists them).

The first click on Start noVNC (or the first `python3 installer vnc`) is your consent to two installs, which happen without a further question:

- `websockify`, when it is not installed yet, is installed with pip into the Python that runs the installer (a virtual environment, if you started the installer from one). When that Python has no pip, it is added with `ensurepip` first. On Debian 12, Ubuntu 23.04 and newer, and other systems whose package manager owns the system Python (PEP 668), pip and `ensurepip` refuse that Python; the output then names the system package to install, for example `sudo apt install python3-websockify`, and you click Start noVNC again afterwards (see the [FAQ](faq.md)).
- noVNC 1.5.0 is downloaded into `~/.virtuoso-bridge/noVNC-1.5.0`, unless a copy is found first. The archive's contents are checked against a fixed SHA-256 before anything is unpacked.

This can take a minute. When something cannot be installed, nothing is started and the output lists what is missing and how to add it by hand. Later clicks reuse what is installed. Type the VNC password only on the noVNC page in the browser; the installer never asks for it. A system VNC viewer can also connect to `host:59xx` directly.

## Check that it works

1. `python3 installer status` (on Windows, `py installer status`) shows your connection and the bridge state.
2. After you paste the `load("...")` line into your CIW, `python3 installer eval "1+2"` (on Windows, `py installer eval "1+2"`) shows the result, `3`.
3. In your agent, ask "Check the Virtuoso bridge connection and list my libraries"; the `virtuoso-control` skill runs the checks.
4. The offline tools need no bridge: from the unzipped release folder or a clone, run `python3 installer gui` (on Windows, `py installer gui`), open **Starter prompts…** and try one.

## When something fails

1. Read the last lines the command printed; most refusals name the fix.
2. Run `python3 installer doctor` (on Windows, `py installer doctor`).
3. Look in `~/.virtuoso-bridge/vbsetup.log` (on Windows, `%USERPROFILE%\.virtuoso-bridge\vbsetup.log`); it holds no passwords.
4. Check the [FAQ](faq.md).
5. If you are still stuck, open a [GitHub issue](https://github.com/tsaiwilly/virtuoso-agent-harness/issues) with the command, its output, your OS and your Python version, after replacing host names, account names and paths with `eda.example.com`, `alice` and `<path>`.

## Undoing a change

`vbsetup` and `install_skills.py` keep what they replace. To go back:

- **`~/.ssh/config` and `~/.virtuoso-bridge/.env`**: before a change, the old file is copied to `<file>.bak-<UTC time>-<8 hex>`, for example `.env.bak-20261202-093000-1a2b3c4d`. To undo, copy the backup over the file.
- **The bridge client**: a replaced client folder is kept as `virtuoso-bridge-lite.bak-<UTC time>-<8 hex>` next to it, and a virtual environment that had to be rebuilt as `.venv.bak-<UTC time>-<8 hex>`. To undo, move the backup back to its old name.
- **Skills**: replaced skills are in `<skills folder>.backup/<stamp>/<skill name>`, where `<stamp>` is the UTC time plus 8 hex digits (for example `~/.claude/skills.backup/20261202T093000Z-1a2b3c4d/`). To undo, move the folder back into the skills folder. A replaced OpenCode hook is in `plugins.backup/<stamp>/design-flow`.
- **`AGENTS.md`**: it is never overwritten, so there is nothing to restore; delete `AGENTS.new.md` when you have merged it.
- **The server's `authorized_keys`**: only one line with your public key was appended. Remove that line to undo it.

You can delete the backups once you no longer need them. How to remove everything is in the [FAQ](faq.md).
