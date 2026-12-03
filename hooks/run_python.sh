#!/usr/bin/env bash
# Run a Python script with the first interpreter on PATH that is Python 3.9 or newer: python3, then python3.14 ...
# python3.9 (RHEL/Rocky 8 keep 3.6 as python3), then python and py -3 (Windows).
# Git Bash, MSYS and Cygwin try py -3, python and python3 first: python3 there is often the Microsoft Store stub.
# No such interpreter: one line on stderr and exit 0, so a hook never blocks the user.
cands=("python3" "python3.14" "python3.13" "python3.12" "python3.11" "python3.10" "python3.9" "python" "py -3")
case "$(uname -s 2>/dev/null)" in
  MINGW* | MSYS* | CYGWIN*) cands=("py -3" "python" "python3" "python3.14" "python3.13" "python3.12" "python3.11" "python3.10" "python3.9") ;;
esac
for cand in "${cands[@]}"; do
  # shellcheck disable=SC2086
  if $cand -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    # shellcheck disable=SC2086
    exec $cand "$@"
  fi
done
echo "virtuoso-agent-harness: Python 3.9 or newer was not found on PATH, so nothing was run." >&2
exit 0
