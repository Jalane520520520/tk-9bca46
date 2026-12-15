#!/usr/bin/env bash
# The commit-time checks, as plain commands (no git hook is installed; the hook comes
# after web.py is split): format, lint, size ratchet, semgrep rule 1, vulture, style-lint test.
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
exit $rc
