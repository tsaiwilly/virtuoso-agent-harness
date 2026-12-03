# Virtuoso AI Skills (virtuoso-agent-harness)

English | [繁體中文](README.zh-TW.md)

<p align="center">
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/"><img src="assets/banner.png" alt="Virtuoso AI Skills: turn analog design practice into an AI-readable toolbox" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/tsaiwilly/virtuoso-agent-harness/actions/workflows/ci.yml"><img src="https://github.com/tsaiwilly/virtuoso-agent-harness/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B%20(standard%20library%20only)-blue.svg" alt="Python 3.9+, standard library only">
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20OpenCode%20%7C%20Codex%20%7C%20local%20LLM-8A2BE2.svg" alt="Works with Claude Code, OpenCode, Codex and local LLMs">
</p>

<p align="center">
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/"><img src="assets/button-open-slides.png" alt="▶ Open the slides (English / 中文)" width="310"></a>
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/#zh"><img src="assets/button-open-slides-zh.png" alt="▶ 開啟中文投影片" width="310"></a>
</p>

<p align="center">Author: <b>Willy Tsai（蔡騰輝）</b> · tsaiwilly0911 [at] gmail [dot] com<br><sub>Personal / independent open-source research. Not affiliated with any employer or commercial organization.</sub></p>

**Turn analog design practice into an AI-readable toolbox.**

Virtuoso AI Skills teaches an AI coding agent to work in **Cadence Virtuoso and Spectre** the way a careful analog designer does: look things up instead of guessing, compute instead of doing mental math, and never call a result good until the evidence is on file.

It works with Claude Code, OpenCode, Codex and other agents that read `SKILL.md` folders, including a **local LLM on a Windows PC** that drives Virtuoso on a **Linux server over SSH**.

👉 **[Open the interactive overview](https://tsaiwilly.github.io/virtuoso-agent-harness/)**: an 18-slide deck and a 12-chapter tech report, in English and 中文.

## What it is

Six folders of agent skills: knowledge cards, offline calculators and safe Virtuoso wrappers. Install them where your agent runs, connect the agent to your Virtuoso, and ask in plain words, for example *"design a two-stage OTA with 60° phase margin into 5 pF"*. The agent then:

1. **Looks first.** It reads the real PDK device names, pins and CDF parameters, and the real SKILL syntax from the Cadence documentation on your server.
2. **Computes.** Sizing comes from gm/ID lookup tables built from your own PDK; every formula runs in Python, not in the model's head.
3. **Builds and simulates.** It draws the schematic, symbol and test bench, runs Spectre or Maestro over at least 17 PVT corners and Monte Carlo, and reads the results back as CSV.
4. **Proves it.** A design passes only when `spec_check.py` says PASS for every spec at every corner, and each of the 21 sign-off gates is closed by an evidence file.

**Who it is for:** analog, mixed-signal and SerDes designers who already have Virtuoso, Spectre and a PDK, and want an AI agent to run the tedious loops (sizing, sweeps, corners, plots) without trusting it blindly.

**What it is not:** it is not a Cadence product, it includes no PDK or Cadence software, and it does not take design decisions away from the engineer.

## Why: "0 errors" is not "correct"

A generic AI knows the textbook, but not your Virtuoso, your PDK or what a trustworthy simulation looks like.

A real example from the deck: Spectre finishes a stability (STB) run with **0 errors**, and a generic AI reads back a phase margin of **−89°**. The real margin is **+91°**: the measurement expression it copied is off by 180°. Nothing failed, so nothing warned. The skills exist to catch failures like this before anyone believes the number.

<p align="center"><img src="assets/slide-01-overview.png" alt="Slide 1: overview and the −89° phase-margin example, with and without the skills" width="100%"></p>

The same pattern appears across the whole flow: unknown interfaces, results that look fine but aren't, progress forgotten in long chats, and mental-math slips. Each has a silent trap, and each has a guard.

<p align="center"><img src="assets/slide-02-silent-traps.png" alt="Slide 2: four field gaps and six silent traps the skills guard against" width="100%"></p>

## What you get

- **Clear answers to vague requests.** Every turn runs the same four steps: find the next step, load the right card, run the tools, close the step with evidence. Unknowns are looked up, asked once (at most 3 questions) or marked `ASSUMED`; nothing is silently guessed.
- **Progress that survives long chats.** The design state lives in a file, `design_state.md`. A new chat, a new day or a different model continues from the same step. When work stalls, a two-stage brake (STALLED → STOP) hands control back to you.
- **gm/ID sizing instead of guessing.** Pick gm/ID, then look up W, L and I<sub>D</sub> in tables built from your PDK, with low-V<sub>DS</sub> columns so cascode gain is not overestimated.
- **A plan when a circuit is stuck.** Each candidate fix (a knob +20%) is simulated once, and the one that fixes the failing spec at the lowest cost wins.
- **Any netlist read in seconds.** A read-only parser reports hierarchy, mirror ratios, high-impedance nodes and which device affects which.
- **Clean schematics without touching your screen.** Devices go on a fixed grid, symbols get supplies on top and outputs on the right, and PNGs are exported in the background: no mouse grab, no locked window.
- **Parasitics before layout.** `parcap` adds estimated routing capacitors marked `lvsIgnore=t`: Spectre counts them, LVS ignores them, and performance holds up after extraction.
- **Honest sign-off.** Nine stages (S1–S9) with 21 evidence gates, at least 17 PVT corners and a real Monte Carlo yield. A 3-corner or 30-run shortcut is not accepted: 30 runs with 0 fails only proves about 90% yield.

| | |
|---|---|
| **6 skill folders** | Connection, live view, netlist anatomy, design method and calculators, schematic build and simulation |
| **98 documents** | Knowledge cards for five circuit families, plus playbooks for unusual cases |
| **30 scripts** | 29 in Python (about 16,000 lines, **standard library only**: no licence, PDK or numpy needed locally) and one C shell script |
| **21 evidence gates** | S1–S9 sign-off; each gate closes on a file, not on the model's memory |

Circuit families: amplifiers, power and references, data converters and filters, high-speed SerDes, and clocking and RF (PLL, CDR, VCO, LNA). On four test designs, the gm/ID hand calculation predicted DC gain within 1.5 dB of the first simulation.

<table>
  <tr>
    <td width="50%"><img src="assets/slide-09-gm-id.png" alt="Slide 9: gm/ID sizing"><br><sub><b>gm/ID sizing.</b> Pick gm/ID, then look up W, L and I<sub>D</sub> from PDK tables.</sub></td>
    <td width="50%"><img src="assets/slide-16-parasitic-cap.png" alt="Slide 16: pre-layout parasitic capacitance calculator"><br><sub><b>Pre-layout parasitics.</b> Per-device W / nf / L / m calculator that matches <code>parcap</code>.</sub></td>
  </tr>
</table>

<p align="center"><img src="assets/slide-17-signoff.png" alt="Slide 17: S1–S9 sign-off with 21 evidence sub-gates, 17 PVT corners and honest yield" width="100%"></p>

## Quick start

A working setup has two parts: **the skills**, where your agent runs, and **the bridge**, which lets the agent reach Virtuoso on your server. Pick the row that matches your setup:

| Your setup | Skills | Bridge |
|---|---|---|
| Claude Code, Virtuoso on a Linux server | way 1 | way 4 (or way 3 on Windows) |
| OpenCode on Windows, Virtuoso on a Linux server | way 3 does both | |
| Any agent on Linux or macOS, Virtuoso on a server | way 2, or `install-skills` in way 4 | way 4 |

Words such as skill, CIW, bridge and MCP are explained at the top of the [install guide](docs/en/install.md).

### 1. Claude Code plugin

Skills, MCP server and the design-flow hook in one step:

```text
claude plugin marketplace add tsaiwilly/virtuoso-agent-harness
claude plugin install virtuoso-agent-harness@virtuoso-agent-harness
```

For workspace rules, run `/setup-workspace` in your project (shown as `/virtuoso-agent-harness:setup-workspace`). It shows the plan and asks, then writes an `AGENTS.md` and a `CLAUDE.md` that imports it.

### 2. Release zip and `install_skills.py` (any agent)

Download `virtuoso-agent-harness-skills-<version>.zip` from the [Releases page](https://github.com/tsaiwilly/virtuoso-agent-harness/releases), unzip it (one folder, `virtuoso-agent-harness-skills-<version>/`) and run from inside that folder:

```text
python tools/install_skills.py skills --agent claude   --scope user
python tools/install_skills.py skills --agent opencode --scope project --project <your project> --with-hook
python tools/install_skills.py skills --agent codex    --scope project --project <your project>
python tools/install_skills.py rules  --project <your project>
```

On Linux and macOS use `python3` (on RHEL 8: `python3.9`). On Windows use `py` if `python` opens the Microsoft Store. The installer prints its plan and writes only after you answer `y` (`--dry-run` shows the plan only). A skill folder with the same name is replaced only after you agree, and the old one goes to `<skills folder>.backup/`. An existing `AGENTS.md` is never overwritten (the rules go to `AGENTS.new.md`).

### 3. Windows console (OpenCode, Virtuoso on a Linux server)

The console sets up passwordless SSH, installs the bridge client and the skills for OpenCode, and opens noVNC. Its window is in Traditional Chinese; for an English window use way 4 (`py installer gui`). Get the EXE from the [Releases page](https://github.com/tsaiwilly/virtuoso-agent-harness/releases) (it is not code-signed; the [install guide](docs/en/install.md) explains the SmartScreen warning and how to check the file) or build it from `console-src/`.

### 4. `python3 installer` (Linux, macOS or Windows, Virtuoso on a server)

Needs Python 3.9+ and an OpenSSH client, nothing else. Run it from the unzipped release folder or a clone (`git clone https://github.com/tsaiwilly/virtuoso-agent-harness.git`):

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

On Windows type `py installer <command>`. Skip `install-skills` if you installed the Claude Code plugin. `start` prints a `load("...")` line: paste it into your CIW.

The installer asks before it writes your SSH config, the server's `authorized_keys`, `.env`, the agent folder or `AGENTS.md` (unless you pass `--yes`), never stores a password and never runs `sudo`. `python3 installer gui` runs the same steps in a window. Every command and flag is in [installer/README.md](installer/README.md).

When the agent runs on the Virtuoso host itself, install the skills (way 1 or 2) and run way 4 against `localhost`. This needs an SSH server on that machine and has not been verified yet (see [verification](docs/en/verification.md)).

### Your first prompt

Start read-only. Ask the agent to load `virtuoso-control` and take an inventory: the Virtuoso version, whether Spectre is available, and the cells in your test library, changing nothing. Twenty ready-made prompts (first connection, new design, verification, getting unstuck, gm/ID tables, netlist breakdown) are in [`templates/starters.en.json`](templates/starters.en.json); the Windows console and the installer window offer them with one click.

More on all four ways, Linux packages, checks and how to undo a change: [install guide](docs/en/install.md) · [architecture](docs/en/architecture.md) (the files each step writes) · [FAQ](docs/en/faq.md) (jump hosts, fingerprints, several connections, removal).

## How it works

- **The model can run on your PC.** Knowledge lookup and all math go through a local MCP server whose `run_tool` exposes only 13 offline tools; none of them touch the design database.
- **Two separate paths.** Every write to Virtuoso goes through the `vb_helpers` wrappers, which read back and compare each write. The model never edits the database directly.
- **Math local, transistors remote.** Calculation, prediction and verdicts run in local Python in seconds. Only simulations that need PDK models run on the server's Spectre, and their results come back for local analysis.
- **Built for a small context window.** Four layers: rules (`AGENTS.md`, always loaded), knowledge (cards, loaded on demand), tools (scripts) and memory (files on disk). A turn loads only the card it needs, a few percent of the knowledge.
- **One way to say PASS.** Results leave through a single check, `spec_check.py`, with fixed status words: PASS, FAIL, INVALID (the test bench or simulation is broken: fix it before tuning), UNCHECKED and NOT RUN. Thin or excessive margins are flagged THIN or OVER, and specs nobody gave are tagged ASSUMED.

<p align="center"><img src="assets/slide-03-architecture.png" alt="Slide 3: system architecture, Windows PC with local LLM and offline MCP, Linux Cadence server over SSH" width="100%"></p>

<p align="center"><img src="assets/slide-11-local-vs-server.png" alt="Slide 11: what runs in local Python versus server Spectre, and one iteration's data flow" width="100%"></p>

## The six skill folders

Each is a folder under `skills/`.

| Layer | Skill | What the agent gets |
|---|---|---|
| ① Connection (Windows ↔ SSH) | `virtuoso-bridge-setup` | Sets up [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite), a no-root, ~110 KB remote service, and writes the project rules (`.env`, `AGENTS.md`) |
| | `virtuoso-control` | Checks the bridge, libraries and cells (including which CIW is bound) and looks up official SKILL syntax in the Cadence documentation on your server, so no API is invented |
| | `vnc-connect` | Helper scripts, no `SKILL.md`: open a live view of the Virtuoso desktop in your browser on request (noVNC via [websockify](https://github.com/novnc/websockify)). The password is typed only in the browser; the AI never sees it |
| ② Knowledge and progress (local, offline) | `serdes-circuit-anatomy` | Reads netlists and SerDes TX / RX / PLL blocks at transistor level: a read-only netlist X-ray, 18 block anatomy cards and 22 recurring circuit techniques |
| | `analog-design-methodology` | Design method and block cards (61 documents), offline calculators (`analog_calc.py`, `serdes_calc.py`, `gmid_lut.py`, `spec_check.py`), the progress tracker `design_flow.py` and the MCP server (`skill_mcp_server.py`) |
| ③ Build and simulate (Linux EDA host) | `virtuoso-design-sim` | Checks the real PDK CDF, builds schematics, symbols and test benches, adds `lvsIgnore=t` parasitic caps, writes 17 corners without pop-ups, runs Maestro and Spectre, and returns results as CSV |

Only `spec_check.py` can say PASS or FAIL. The tracker keeps the state in `design_state.md`, so work continues correctly after the chat is compacted or restarted.

<p align="center"><img src="assets/slide-08-six-skills.png" alt="Slide 8: how the six skills connect and which files they hand off" width="100%"></p>

## Works with the Virtuoso you already have

You don't need a newer Virtuoso to get an AI agent. The skills were developed on **ICADVM18.1 with Spectre 19.1**, a release with no built-in AI assistant.

- **Nothing installed into Cadence.** Everything uses standard SKILL that the release already has, sent by the [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) daemon under your own account, without root.
- **The server stays as it is.** The model and the calculators run on your PC; the server only needs its existing Virtuoso, Spectre, licences and PDK.
- **Older-release gaps are handled.** For example, Maestro results are read back another way when `maeExportOutputView` rejects `?testName`; symbols are made without `dbFindOpenCellViewByName`; and when `hiExportImage` is missing, the agent offers a [noVNC](https://github.com/novnc/noVNC) live view instead.
- **No cloud AI needed.** With a local model, design data does not go to an outside AI provider.

## Human in the loop and safety

<p align="center"><img src="assets/slide-18-human-in-the-loop.png" alt="Slide 18: what the AI runs versus what engineers decide, safety rules and prompt templates" width="100%"></p>

The AI runs the tedious loops: lookup tables, first hand calculations, sensitivity sweeps, corner and mismatch runs, and plots. You keep the decisions: system specs, supply range, worst-case acceptance, final topology, permission to edit existing cells, and the power / area / speed / margin trade-offs.

- PDK and reference libraries are read-only.
- Before any edit, the AI asks whether to change the cell in place or work on a copy, so no stray `_v2` / `_v3` cells pile up.
- The AI never clicks unknown dialogs blindly.
- SSH and VNC passwords never appear in chat or config files.
- If the same step fails twice, the AI stops and reports the raw error.

## What is verified

- **800+ automated tests**, run offline in CI on Windows, Ubuntu and macOS: the calculators against analytic results, the netlist reader, the progress tracker and hook, the knowledge-coverage probes for the anatomy cards, the installers and the docs.
- **Live use:** the skills were developed against ICADVM18.1 and Spectre 19.1, and the Windows console has been used against a real server and a live Virtuoso.
- **Still open:** the checks that need a live Virtuoso with this release's pinned bridge client (for example writing corners into a real Maestro view, or a real LVS run with the `lvsIgnore` caps).

Every feature and its status is listed in [verification](docs/en/verification.md).

## Requirements

- **Where the agent runs** (Windows, Linux or macOS): Python 3.9 or newer (standard library only) and an OpenSSH client. The Claude Code plugin also needs `bash` on PATH (on Windows, Git Bash).
- **The Virtuoso server** (Linux): an SSH login with your own account (no root), Python 3 for the bridge daemon, and your own Virtuoso and Spectre installation, licences and PDK.
- **A Virtuoso session you can type into:** the bridge attaches to the CIW where you paste the `load("...")` line, so you need your usual VNC or X session, or the noVNC page that way 3 or 4 opens.
- **`virtuoso-bridge-lite`** (MIT, https://github.com/Arcadia-1/virtuoso-bridge-lite): ways 3 and 4 download it at a pinned commit and check its SHA-256. This repository does not include it.
- Node.js only for running the OpenCode plugin tests.

## The design-flow hook

At every message the hook runs `design_flow.py brief` for the active design and adds the answer to the conversation: the open step, how to close it, and a stall or stop notice. It adds a `DRIFT` notice when many tool calls on the design go by without the tracker, and at the stop level it refuses to create new scripts in the design folder. A project without `design_state.md` is left alone.

- Claude Code: the hook comes with the plugin. To turn it off, disable the plugin (`/plugin disable virtuoso-agent-harness@virtuoso-agent-harness`) and install the skills with `install_skills.py` instead.
- OpenCode: `--with-hook` copies it to `plugins/design-flow/` next to the skills folder. Delete that folder to turn it off.

## About the overview page

`index.html` is one self-contained HTML file that also works offline. It makes no external requests and has no tracking.

<p align="center"><a href="https://tsaiwilly.github.io/virtuoso-agent-harness/"><img src="assets/overview-page.png" alt="The overview page: tech report mode on desktop and the Chinese deck on a phone" width="100%"></a></p>

- **Two modes:** an 18-slide deck and a 12-chapter tech report you can search with Ctrl+F.
- **Two languages:** English by default. Switch with the **中文 / EN** button or the **L** key; your slide or chapter is kept. Add `#zh` to the URL to open in Chinese.
- **Keys:** ← / → change slides, **M** switches deck and report, **O** opens the contents, **N** the speaker notes, **F** toggles fullscreen.
- Interactive calculators (gm/ID sizing, parasitic capacitance) use the same formulas as the real tools.

## FAQ

**Does my design data leave my network?** Not because of these skills: the knowledge, calculators and MCP server run on your PC, and the bridge talks only to your own server over SSH. With a local model nothing goes to an AI provider. With a cloud model, what the agent reads is sent to that provider, as with any coding agent.

**Do I need Claude?** No. Any agent that reads `SKILL.md` folders works: Claude Code, OpenCode, Codex and others. OpenCode can use a local model.

**Which process or PDK?** Any. The cards describe device roles and ratios, not absolute sizes; sizes come from gm/ID tables you build from your own PDK with `gmid_lut.py`. No PDK is included.

**Does it work without Virtuoso?** Partly. The knowledge cards, calculators, netlist reader, spec checker and progress tracker run offline in plain Python. Building schematics and running simulations need your Virtuoso and Spectre.

**Can it damage my libraries?** It treats PDK and reference libraries as read-only, writes only through wrappers that read back, and asks before it edits an existing cell. Still, start in a test library.

## Contributing

Questions, bug reports and ideas are welcome as GitHub issues or by email. To contribute code or knowledge cards, see [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately as described in [SECURITY.md](SECURITY.md), not in a public issue.

If the skills save you a debugging session, a ⭐ helps other analog designers find the project.

## Built on open source

The skills rely on these open-source projects. Many thanks to their authors.

| Project | What it does here | Licence |
|---|---|---|
| [**virtuoso-bridge-lite**](https://github.com/Arcadia-1/virtuoso-bridge-lite) ([site](https://virtuoso-bridge.tokenzhang.com/)) | Bridge between an LLM agent and Cadence Virtuoso: the client and the no-root bridge daemon on the Linux server, which carry vetted SKILL commands over SSH | MIT |
| [**noVNC**](https://github.com/novnc/noVNC) ([site](https://novnc.com)) | Browser-based VNC client for the optional live view of the Virtuoso desktop (v1.5.0) | MPL-2.0 (see its LICENSE) |
| [**websockify**](https://github.com/novnc/websockify) | WebSocket-to-TCP proxy that connects noVNC in the browser to the VNC server | LGPL-3.0 |

These projects are used under their own licences and are not part of this repository. Everything this kit installs or downloads is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Licence and trademarks

MIT, see [LICENSE](LICENSE).

**Personal / independent open-source research.** Virtuoso AI Skills is the author's own architecture research, published as open source. It is not affiliated with, sponsored by or endorsed by any employer or commercial organization.

Virtuoso AI Skills (virtuoso-agent-harness) is an independent agent harness designed to interoperate with Cadence® Virtuoso® and Spectre®. Cadence, Virtuoso and Spectre are registered trademarks of Cadence Design Systems, Inc. This project is not affiliated with, endorsed by, or sponsored by Cadence Design Systems. All other trademarks are the property of their respective owners.

## Author

<img src="assets/author.jpg" alt="Willy Tsai（蔡騰輝）" width="200">

**Willy Tsai（蔡騰輝）** is an analog / mixed-signal IC design engineer working on high-speed wireline SerDes (TX and RX front ends, equalization and clocking) and analog IP such as LDOs and bandgap references, through the whole cycle from definition and design to simulation and post-silicon validation. M.S. in Electrical Engineering, National Central University, Taiwan.

This project is the author's personal, independent open-source research. It is not affiliated with any employer or commercial organization.

- Email: tsaiwilly0911 [at] gmail [dot] com
