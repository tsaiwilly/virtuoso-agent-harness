# Contributing

English | [繁體中文](CONTRIBUTING.zh-TW.md)

Thank you for helping. This page covers the development setup, the checks to run before you send a change, the rules every change follows, how to add a language, and the pull request flow. Maintenance details for the skills (cards, section search, the MCP server) are in [dev/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/dev/README.md). Report security problems privately, as described in [SECURITY.md](SECURITY.md), not in an issue or a pull request.

## Development setup

- **A clone.** Work from a clone; the release zip has no `dev/` folder.
- **Python 3.9 or newer.** Everything uses the standard library only, so there is nothing to install. Run every command from the repository root.
- **Git.** The release-zip tests use it and are skipped without it.
- **bash** on PATH for the hook tests (on Windows, for example Git Bash); some of them are skipped without it.
- **Node.js 22 (22.6 or newer)**, only when you change the OpenCode plugin (`integrations/opencode/design-flow/index.ts`). With it, `test_design_flow.py` runs the plugin live; without it, only the plugin's static checks run.
- **Windows and the .NET Framework 4 `csc.exe`** that ships with it, only when you build the Windows console. The steps are in [console-src/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/console-src/README.md).

No Virtuoso, licence, PDK, server or network access is needed for the checks below.

## Checks before you send a change

Run all four, and fix what they report:

```text
python -X utf8 dev/check_skill.py
python -X utf8 -m unittest discover -s dev/tests
python -X utf8 dev/check_public.py
python -X utf8 dev/check_starters.py
```

Where `python` is missing or older than 3.9 (often on Linux and macOS), use `python3`.

| Check | Must show |
|---|---|
| `check_skill.py` | 0 errors |
| `unittest discover -s dev/tests` | every test passes; the only skips are the ones whose message names a missing platform feature or tool (for example POSIX-only tests on Windows, no display, no `git` or `bash`, or the `virtuoso_bridge` package that one symbol test needs) |
| `check_public.py` | 0 findings |
| `check_starters.py` | 0 mismatches |

After you edit links in a skill's `references/` or `templates/`, run `python dev/normalize_links.py` first. `check_public.py` applies generic rules only: private IP addresses, home-folder paths, private keys, e-mail addresses and citation markers. It only finds known shapes; it cannot prove that nothing private is left. To scan for your own private terms too, keep two files outside the repository and pass them: `--names <file>` with one name per line, and `--patterns <file>` with one regular expression per line. `check_skill.py` also takes `--patterns <file>`.

On every push to `main` and on every pull request, CI runs the skill check, the tests, the privacy scan and the starter-prompt check on Ubuntu and Windows with Python 3.9 and 3.12 and on macOS with Python 3.12, checks the installer on Ubuntu and on a Rocky Linux 8 container (where the system Python 3.6 must get the Python 3.9 hint), and builds and verifies the Windows console. Pushing a `v*` tag runs a separate release workflow: it re-runs the pre-release check, builds the zip and the console EXE, writes `SHA256SUMS.txt`, takes the release notes from `CHANGELOG.md`, and creates a draft release only (marked as a pre-release when the tag contains `-`); a maintainer reviews and publishes it by hand. Running the release workflow by hand is a dry run: it checks and builds the files and creates no release. The release steps are in [dev/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/dev/README.md#releasing).

## Rules

- **Skills are English only.** Files under `skills/` use English, except for these functional pieces of Chinese: the routing trigger words, the synonym table of `skill_search.py`, the regular expressions of `design_flow.py`, and the name of the Windows console's EXE. The workspace rules template, `templates/AGENTS.template.md`, is English only.
- **Size budgets.** Agents with a small context window must still fit the files: 12,000 bytes for a `SKILL.md`, 17,000 bytes for a design card in `references/blocks/` or `references/serdes/` of `analog-design-methodology`, 14,000 bytes for other documents, and 12,000 bytes for `AGENTS.template.md`. `check_skill.py` reports a file over budget as a warning in `analog-design-methodology`, `virtuoso-design-sim` and `serdes-circuit-anatomy`, and as an error for the `SKILL.md` of `virtuoso-bridge-setup` and `virtuoso-control` and for `AGENTS.template.md`. Stay within the budgets either way.
- **No site, foundry or company names.** Do not write the names of companies, labs, foundries, reference designs or private hosts, nor user paths, private addresses, keys or email addresses. Do not add citations, paper venues or source credits.
- **Use placeholders.** The example host is `eda.example.com`, the example account is `alice` (`/home/alice`), and other values are written as `<user>` or `<your project>`. Device names in tests and cards are generic, such as `nmos_core`.
- **Installer sentences are in the catalogs.** Every sentence `vbsetup` shows lives in `installer/vbsetup/i18n/en.json` and `zh-TW.json`; the code uses message codes only. The two files must have exactly the same keys.
- **Starter prompts match the console.** `templates/starters.zh-TW.json` must match the Windows console's starter titles, and the two starter files must share their ids and groups. `dev/check_starters.py` checks both; it only reads the console source.
- **Tests stay offline.** A test never uses the network, never runs a real ssh, and never touches the real home folder (set `HOME` and `USERPROFILE` to a temporary folder). Test data is synthetic, never taken from a PDK. New tests go in `dev/tests/`.
- **Python code.** Standard library only, Python 3.9 or newer, and every new module starts with `from __future__ import annotations`. Four files must still parse on Python 3.6 and have no such import: `installer/__main__.py`, `installer/_pycheck.py`, `installer/vbsetup/__init__.py` and `installer/vbsetup/__main__.py`.
- **Installer safety.** The installer lists its plan and asks before every write, every question defaults to No, it never stores a password, and it never runs `sudo`. A change must keep all of this.
- **Docs come in pairs.** The README, CONTRIBUTING and every file in `docs/` exist in English and in Traditional Chinese (Taiwan wording). Each pair has the same `##` sections and links to its counterpart in the first four lines; change both in the same pull request. `SECURITY.md` and `CHANGELOG.md` are English only. When a feature's verification status changes, update `docs/en/verification.md` and `docs/zh-TW/verification.md`.

## Adding a language

The installer, the starter prompts and the docs can take another language; the skills stay in English, and the model answers in the user's language anyway. For a language code `<lang>`:

1. **Installer messages.** Add `installer/vbsetup/i18n/<lang>.json` with exactly the keys of `en.json`. Add the code to `LANGS` in `installer/vbsetup/core/messages.py`, and teach `_normalize` and `detect_lang` there to recognise it from the environment. Do the same in `_lang` in `installer/_pycheck.py`, which must stay Python 3.6 syntax. Add the language to `LANG_CHOICES` in `installer/vbsetup/gui.py`, with a `gui.lang_*` label in every catalog.
2. **Starter prompts.** Add `templates/starters.<lang>.json` with the same ids and groups as the other two files, and extend `dev/check_starters.py` to compare it. If the language marks optional sections in its own way, add that marker to `installer/vbsetup/core/starters.py`.
3. **Docs.** Add `README.<lang>.md`, `CONTRIBUTING.<lang>.md` and `docs/<lang>/` with the same outline, link each pair at the top, and extend `dev/tests/test_readme.py` and `dev/tests/test_docs.py` to the new files.
4. Run the four checks.

## Pull requests

1. Fork the repository and create a branch from the default branch.
2. Keep one topic per pull request. Describe what changed and why.
3. Run the four checks and paste their summary lines into the description.
4. Say what you could not verify (for example, behaviour that needs a real run or a live Virtuoso), and update the verification pages when a status changes.
5. Do not commit built files: no console EXE, no `dist/`, no release zip.
6. Wait for CI to pass and for a maintainer's review.

Contributions are accepted under the repository's [MIT License](LICENSE).
