#!/usr/bin/env bash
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
run "$PY" scripts/check_suppressions.py spm_report --baseline scripts/suppressions_baseline.json
run "$PY" scripts/check_requirements_trace.py 需求.json --baseline scripts/requirements_trace_baseline.json
run "${B}semgrep" --config semgrep-rules.yml --disable-nosem --metrics=off --disable-version-check --quiet --error spm_report
run "$PY" tools/precommit/check_mechanical.py
run "${B}vulture" spm_report --min-confidence 80
run "$PY" -m pytest -q tests/test_style_lint.py
run "$PY" -m pytest -q tests/test_package_contents.py
run "$PY" tools/precommit/check_size.py
exit $rc
