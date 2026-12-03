# Security policy

This policy covers everything in this repository: the skills, the design-flow hooks, the OpenCode plugin, the `vbsetup` installer (`installer/`), `tools/install_skills.py` and the Windows console (`console-src/`).

## Supported versions

Only the latest release is supported. Security fixes go into the next release; older releases are not patched. Before you report a problem, please check that it still happens with the latest release.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: on the repository's page, open the **Security** tab and click **Report a vulnerability**. Do not open a public issue, pull request or discussion for a security problem, and do not post details anywhere else before a fix is released.

Please include:

- the release or commit, your operating system and your Python version;
- the command or window step involved, what happened and what you expected;
- the impact, and the shortest way to reproduce it.

Leave out real passwords, keys, host names, account names and design data. Use placeholders such as `eda.example.com` and `alice` instead. The maintainers aim to send a first response within 7 days, and follow up in the private report.

## How the installers handle your data

This section describes `vbsetup` (`python3 installer`, on the command line and in its window) and `tools/install_skills.py`. The Windows console has its own code for these steps: it also confirms the host fingerprint and does not store the password, but it does not refuse a jump host or a proxy command when it sends the password. For such hosts, register the key by hand, as the [FAQ](docs/en/faq.md#why-does-connect-refuse-to-send-the-password-through-a-jump-host) describes.

- **Passwords are never stored.** The SSH password is used once, only to add your public key to `~/.ssh/authorized_keys` on the server. It reaches `ssh` through a one-shot askpass environment variable, never through the command line or a file, and it is never logged. In the window, the password field is cleared as soon as it is read. The VNC password is typed only on the noVNC page in your browser; the installers never ask for it.
- **The host fingerprint is confirmed first.** Before the password is sent, you confirm the server's host-key fingerprint, taken from `known_hosts`, against the one your administrator gave you. `--yes` never skips this. Without a terminal, only a matching `--trust-fingerprint SHA256:...` is accepted; a fingerprint that matches no recorded key is refused, and with no recorded key no password is sent.
- **No password through a jump host.** The password connection is only made directly. When the SSH settings route the host through `ProxyJump` or `ProxyCommand`, the password is not sent and you register the key by hand. The password connection also turns off shared master connections and forwarding.
- **Every write is asked first.** The installers list their plan and ask before they write `~/.ssh/config`, the server's `authorized_keys`, `.env`, an agent's skills folder or `AGENTS.md`. `--yes` answers these questions on the command line; in the window every question defaults to No. Changed files are backed up first, the server's `authorized_keys` only gets one appended line, and an existing `AGENTS.md` is never overwritten.
- **Downloads are pinned and checked.** The bridge client, `virtuoso-bridge-lite`, is fetched at the pinned commit `672b451416b1ef3cc560db4196365075e94c8d4e`, and its zip is checked against a fixed SHA-256 before anything is replaced; on a mismatch the old client stays as it was. A bridge archive with unsafe paths or links is refused. noVNC 1.5.0 is checked against a fixed SHA-256 of its contents before it is unpacked.
- **No `sudo`.** Nothing runs `sudo`. When a prerequisite is missing, the installer only prints the command that would install it.
- **No shared install folders.** The bridge client is not installed through a symbolic link (on Linux and macOS, links at or above your home folder and the system's own links at the top of the file system, such as `/var` and `/tmp` on macOS, are allowed), nor, on Linux and macOS, inside a folder that other users can change.
- **The log holds no secrets.** `~/.virtuoso-bridge/vbsetup.log` records what the installer did, without passwords and without the bridge client's output.

## Out of scope

- **Virtuoso, Spectre and their licences.** Report problems in them to their vendor.
- **The upstream `virtuoso-bridge-lite` project**, including its client and its daemon on the server. Report problems in it to that project: https://github.com/Arcadia-1/virtuoso-bridge-lite
- **noVNC and websockify**, which are downloaded from their own projects. Report problems in them to those projects.

When you are not sure whether a problem belongs to this repository or to an upstream project, report it here privately and the maintainers will help route it.
