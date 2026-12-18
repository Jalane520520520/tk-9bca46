#!/usr/bin/env bash
# The commit-time checks on the WHOLE project, as plain commands: format, lint, size ratchet,
# semgrep rule 1, vulture, style-lint test, and the 5,000-token size check.
# The git hook (tools/precommit, installed by tools/precommit/install.sh) runs the same checks
# on the STAGED files only, in parallel, and prints the seconds each took; package.json there
# names them. Two size checks, both must pass and they do not contradict: check_sizes.py counts
# lines (500 per file, 50 per function, with a list of accepted old offenders) in spm_report;
# tools/precommit/check_size.py counts tokens (5,000 per file) in every staged project file.
# semgrep stays here as the reference; the hook runs scripts/check_state_writes.py, the same rule
# without semgrep's 4 s start-up (test_check_state_writes.py compares the two).
# Needs the tools of requirements-check.txt on PATH, or set TOOLS_BIN to their folder.
# Exit 0 only if every check passes; every check runs even if an earlier one fails.
set -uo pipefail
cd "$(dirname "$0")/.."
B="${TOOLS_BIN:+$TOOLS_BIN/}"
PY="${PYTHON:-${B}python}"
rc=0
run() { echo "== $*"; "$@" || rc=1; }
run "${B}ruff" format --check
run "${B}ruff" check --output-format=concise
run "$PY" scripts/check_sizes.py spm_report --baseline scripts/sizes_baseline.json
run "${B}semgrep" --config semgrep-rules.yml --metrics=off --disable-version-check --quiet --error spm_report
run "${B}vulture" spm_report --min-confidence 80
run "$PY" -m pytest -q tests/test_style_lint.py
# Same rule as the course repo: the token check looks only at STAGED files, so an old big file
# is split on the day someone touches it. What is still over the limit:
#   python3 tools/precommit/check_size.py --tracked --list
run "$PY" tools/precommit/check_size.py
exit $rc
