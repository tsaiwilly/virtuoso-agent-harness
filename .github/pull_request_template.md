## What changed and why

<!-- One topic per pull request. -->

## Checks

Run from the repository root. Where `python` is missing or older than 3.9 (often on Linux and macOS), use `python3`.

- [ ] `python -X utf8 dev/check_skill.py`: 0 errors
- [ ] `python -X utf8 -m unittest discover -s dev/tests`: every test passes
- [ ] `python -X utf8 dev/check_public.py`: 0 findings
- [ ] `python -X utf8 dev/check_starters.py`: 0 mismatches

Their summary lines:

```text

```

## What I could not verify

<!-- For example, behaviour that needs a real run or a live Virtuoso. Update docs/en/verification.md and
docs/zh-TW/verification.md when a status changes. -->
