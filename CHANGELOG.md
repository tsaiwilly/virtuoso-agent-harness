# Changelog

The notable changes of each release. The release workflow takes a release's notes from its section here.

## 0.1.0 – 2026-12-02

First public release.

- **Skills**: agent skills for analog, mixed-signal and SerDes design (connection, netlist anatomy, hand calculation, schematic build and simulation, sign-off) that drive Virtuoso and Spectre through virtuoso-bridge-lite, on the same machine or on a Linux server over SSH.
- **MCP server**: the `analog` server gives an agent the skills' knowledge search and offline calculators as tools.
- **Hooks**: the design-flow hook for Claude Code, and its OpenCode counterpart, brings the open design gate into the conversation at every message.
- **`vbsetup` installer**: sets up passwordless SSH, the bridge client, its connections and the agent skills, from the command line or in a window, in English or Traditional Chinese.
- **Windows console**: a Windows app (`console.exe`, in Traditional Chinese) for the same setup steps.
