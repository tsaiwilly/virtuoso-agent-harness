# Third-party software

virtuoso-agent-harness itself is MIT-licensed (see [LICENSE](LICENSE)). This repository does not bundle third-party code. The tools below are fetched at install time from their own projects, under their own licences.

| Project | Licence | Source | How it is obtained |
|---|---|---|---|
| virtuoso-bridge-lite | MIT | https://github.com/Arcadia-1/virtuoso-bridge-lite | Installed from the upstream project into a virtual environment; not shipped here. The Windows console and `vbsetup` (`installer/`) install it at the pinned commit `672b451416b1ef3cc560db4196365075e94c8d4e` and verify the downloaded zip by SHA-256 before replacing anything |
| noVNC 1.5.0 | MPL-2.0 | https://github.com/novnc/noVNC | Downloaded by `skills/vnc-connect/setup_vnc.py`, which checks a SHA-256 of the archive contents before unpacking |
| websockify | LGPL-3.0 | https://github.com/novnc/websockify | Installed with pip into the Python that runs the installer the first time you start noVNC, or from your distribution's packages; not shipped here |

pip also installs the bridge client's own dependencies from PyPI into its virtual environment; see that project for their licences.

Cadence, Virtuoso and Spectre are trademarks of Cadence Design Systems, Inc. This project is not affiliated with or endorsed by Cadence.
