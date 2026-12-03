# Maintaining the skills (no Virtuoso, no AI run needed)

Run every command from the folder that holds both `dev/` and `skills/`. Nothing depends on an absolute path.

## After every change

```text
python -X utf8 dev/normalize_links.py        # after you change links in references/ or templates/
python -X utf8 dev/check_skill.py
python -X utf8 -m unittest discover -s dev/tests
python -X utf8 dev/check_public.py
python -X utf8 dev/check_starters.py
```

Where `python` is missing or older than 3.9 (often on Linux and macOS), use `python3`.

- `normalize_links.py`: rewrites the display text of every internal link in `references/` and `templates/` to the skill-relative path (for example `references/blocks/ldo.md`).
- `check_skill.py`: frontmatter, links, orphan files, portability (no drive letters or home paths; every backticked path must exist), the required sections of design and anatomy cards and their order, file size budgets, and that every subcommand a document names exists. It covers `analog-design-methodology`, `virtuoso-design-sim` and `serdes-circuit-anatomy`. It also checks the size budget, the command options and the `vb.` names in the `SKILL.md` of `virtuoso-bridge-setup` and `virtuoso-control`, the size budget and outline of `templates/AGENTS.template.md`, and every file under `skills/` for non-portable paths.
- `dev/tests`: checks the calculators against analytic results; `test_doc_commands.py` runs every complete example command found in the documents.
- `check_public.py`: the privacy gate for a public release. Its rules are generic: private IP addresses, home-folder paths, private keys, e-mail addresses and citation markers (author lists, preprint ids, DOI links). Inside a git work tree it reads only the files git would commit; a `--root` that git ignores is read in full, and a run that finds no file to read fails. Two optional files, kept outside the repository, add your own private terms: `--names <file>` with one name per line, and `--patterns <file>` with one regular expression per line (any case; `#` starts a comment line). Both are UTF-8, with or without a byte order mark; a file that cannot be read stops the scan with an error. It only finds known shapes; it cannot prove nothing private is left.
- `check_starters.py`: `templates/starters.zh-TW.json` matches the Windows console's starter titles, and the two starter files share their ids and groups. It only reads the console source.
- `release_check.py`: runs the automatic pre-release checks in order (`check_skill.py`, the unit tests, `check_public.py`, `check_starters.py`, and a trial `build_release.py` into a temporary folder) and prints PASS or FAIL for each. The unit tests run with a temp folder of their own, and anything they leave there fails that step. `--names FILE` is passed on to the privacy scan and the build, and `--patterns FILE` to those two and to `check_skill.py`. `console-src/build.ps1` and `verify-bundle.ps1` take the same patterns file as `-PatternsFile`. It then checks the release version in its three places (see Releasing below) and fails when one of them names no version or when they differ. The trial build uses version `0.0.0-check`; `--version X` builds X and also fails when the three places name another version. The release workflow calls it with `--version` set to the tag's version, or, on a manual run, to the version in `plugin.json`.
- `build_release.py`: builds the reproducible skills zip from committed files only (`git ls-files`), with `docs/`, the CONTRIBUTING files, `SECURITY.md` and `CHANGELOG.md` so README links resolve, inside a top-level `virtuoso-agent-harness-skills-<version>/` folder with Unix modes. It refuses to build when files in the release scope have uncommitted changes, or while `check_public.py` has findings.

## Releasing

The version lives in three places, and all three must match: `.claude-plugin/plugin.json`, `__version__` in `installer/vbsetup/__init__.py`, and `SERVER_INFO` in `skills/analog-design-methodology/scripts/skill_mcp_server.py`.

1. Set the version in those three places, and add its section to `CHANGELOG.md`: a heading `## X.Y.Z – YYYY-MM-DD` followed by the notes. The draft release takes its notes from that section, and the release workflow fails without it.
2. Run `python -X utf8 dev/release_check.py --version X.Y.Z`, and wait for CI to pass on that commit.
3. To rehearse, run the release workflow by hand (Actions, then release, then Run workflow). It runs the same checks, cuts the notes and builds the skills zip and `console.exe` for the version in `plugin.json`, without creating a release.
4. Tag the commit `vX.Y.Z` and push the tag. The release workflow builds the skills zip and `console.exe`, writes `SHA256SUMS.txt` for both, and creates a draft release with the notes from `CHANGELOG.md`.
5. Review the draft (files, notes, `SHA256SUMS.txt`) and publish it by hand.

The tag must equal the version in the three places: `v0.1.0-rc1` fails while they say `0.1.0`. For a pre-release, set `0.1.0-rc1` in all three places and give it its own `CHANGELOG.md` section; a tag that contains `-` creates a draft marked as a pre-release.

## Section search (`skill_search.py`) and its quality test

- `scripts/skill_search.py` (standard library, offline) splits every `.md` into sections at `#`/`##`/`###` and ranks them with BM25; file-name and title hits get a bonus, SKILL.md (routing) is ranked down. Subcommands: `list`, `search`, `show`; `--all` also searches the sibling skills.
- Abbreviations and Chinese terms map to English in `ALIASES` and `ZH` at the top of the script (for example PM → phase margin).
- `GOLDEN` in `dev/tests/test_skill_search.py` is the retrieval test: each "query → expected file" must rank in the top three. When a model fails to find a card, add that query to `GOLDEN`, then adjust the card's headings or the alias table until it passes. Add at least one `GOLDEN` query for every new card.
- Use `###` (not bold text) for table sub-headings so `skill_search.py` finds them as sections.

## MCP tool server (`skill_mcp_server.py`)

Lets an agent call the skill knowledge and calculators as tools instead of composing shell commands. Standard library, offline.

| Tool | What it does |
|---|---|
| `skill_list` | categories, files, titles |
| `skill_search` | keyword search over sections; each hit carries ready-to-use `skill_read` arguments |
| `skill_read` | one section, or a file outline |
| `run_tool` | runs an offline tool by name from the `RUNNABLE` allow-list (scripts that need the bridge are not on it) |

```text
python -X utf8 <analog-design-methodology folder>/scripts/skill_mcp_server.py --selftest
python -X utf8 <analog-design-methodology folder>/scripts/skill_mcp_server.py --opencode-config
```

`--selftest` starts the server and calls every tool once (`SELFTEST PASS` or the failing item). `--opencode-config` prints the registration options. Protocol tests: `dev/tests/test_skill_mcp.py`. When you add an offline tool, add it to `RUNNABLE`.

## virtuoso-design-sim

- Scripts that call the bridge (`vb_helpers.py`, `create_and_run_maestro.py`, …) can only be verified on a machine with Virtuoso.
- The pure-Python tools (`netlist_tool.py`, `op_table.py`, `results_to_csv.py`, `wave_to_csv.py`, `run_variants.py --dry-run`) are tested offline by `dev/tests/test_design_sim*.py`; the error paths of `run_variants.py` run against a fake bridge (`TestRunVariantsFakeBridge`).
- Write no SKILL function, bridge API or Maestro option key into a document unless a script already uses it; otherwise say "verify first, then use, else fall back to standalone Spectre".

## Adding a design card (`analog-design-methodology`)

1. Copy `dev/block_card_template.md` to `references/blocks/<name>.md` (SerDes blocks go in `references/serdes/`) and fill all ten sections: When to use / Typical specs / Key equations / Sizing procedure / **Device-by-device tuning** (device table + Tuning order + Recipes) / Testbench / Sanity ranges / Debug table / Trade-offs / Worked example.
2. Add a row to the SKILL.md routing table (SerDes cards also to the index in `references/serdes/link_architecture.md`) and a `GOLDEN` query.
3. New formulas go into a subcommand of `analog_calc.py` or `serdes_calc.py`, with a test against an analytic result in `dev/tests`.
4. Run the checks above.

In the tuning table every row answers: what the device mainly sets, what a larger W (or value) does, the side effect, and when to stop. Mark whether the device is current-defined or voltage-defined (whether changing W changes the current).

## Adding an anatomy card (`serdes-circuit-anatomy`)

- Only role names, ratios, unit counts, connections and interactions; never library, cell, net or model names, absolute dimensions or paths. `check_skill.py` blocks device sizes with an absolute unit (use ratios and roles); with `--patterns <file>` it also blocks the expressions in your own patterns file. Names that no rule covers have to be searched for by hand.
- Eight fixed sections: Role in the link / Devices and connections / Critical nodes / **How the devices affect each other** / Controls / Build order for a new design / Checks and failure signs / Evidence level. Every signal device and every tunable device gets a row in "How the devices affect each other" (change → direct effect → side effect on other devices).
- "Evidence level" has at least three bullets. The shipped cards use **Standard** (textbook structure and connections), **Inferred** (function deduced from the structure) and **Measure first** (gain, sign, timing, margins). A card written from the user's own netlist uses **Observed** (connections and counts) as the first rung instead; `check_skill.py` accepts either.
- Patterns are numbered P1–P22 across `recurring_circuit_patterns.md` and `clock_generator_patterns.md`; numbers never repeat (a test checks it).
- Steps: read the circuit with `scripts/netlist_anatomy.py` → write the eight sections from what the tool reports → add a row to the SKILL.md block-card table and the chain map → add a query to `QUERIES` in `dev/tests/test_anatomy.py` and at least one probe to `PROBES` in `dev/tests/test_anatomy_coverage.py` → run the commands above.
- Knowledge coverage: each probe in `dev/tests/test_anatomy_coverage.py` names a question, the card and section that answer it, and the terms the answer needs. A rewrite that drops one of those terms fails the test. When you reword a card on purpose, update the probe's terms; never delete a probe to make the test pass.

## Review checklist for each card (no AI run)

- [ ] Every step has a concrete number or command; no "as appropriate" or "depending on the case"
- [ ] Every formula states where it applies (for example "single dominant pole")
- [ ] Every tuning row has a side effect and a stop condition; every debug row says what to check first, which parameter to change, and the cost
- [ ] Every number in an example can be recomputed with a script
- [ ] Every default can be overridden by the user's spec (`spec.json`)
- [ ] No machine-specific path; other skills' tools are named by skill (for example `virtuoso-design-sim`), not by path

## Fixing model mistakes

When a model gets something wrong in use, fix one place per mistake:
- wrong arithmetic → put it in a script
- skipped a step → add a gate in SKILL.md
- tuned the wrong device or direction → add a row to that card's tuning table or Recipes
- wrong judgment → add a row to the card's debug table or sanity ranges
