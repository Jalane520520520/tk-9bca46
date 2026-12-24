#!/usr/bin/env bash
# The commit-time checks on the WHOLE project, as plain commands: format, lint, size ratchet,
# suppression count (no new noqa or pyright ignore), requirements trace (every done item in 需求.json has a check; old ones in a shrink-only list),
# no in-place writes (Semgrep, state-writes), vulture, style-lint test, package-contents test, and the
# 5,000-token size check.
# The git hook (tools/precommit, installed by tools/precommit/install.sh) runs the same checks
# on the STAGED files only, in parallel, and prints the seconds each took; package.json there
# names them. Two size checks, both must pass and they do not contradict: check_sizes.py counts
# lines (500 per file, 50 per function, with a list of accepted old offenders) in spm_report;
# tools/precommit/check_size.py counts tokens (5,000 per file) in every staged project file.
# semgrep-rules.yml is the one copy of the no-in-place-writes rule (ticket 51), run by Semgrep
# here, in the hook and in CI, always with --disable-nosem so no comment can silence it.
# There is no second copy of it.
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
# The Registry's Python rules (ticket 58), fetched by name at run time, so this needs the
# network. Never --config auto: that sends project data out to pick the rules. One rule off:
# render_word._safe uses SHA-1 only to shorten a long picture-folder name, not to sign
# anything, and a new hash would rename every Database's existing picture folder.
run "${B}semgrep" --config p/python --disable-nosem --metrics=off --disable-version-check --quiet --error \
    --exclude-rule python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1 spm_report
# Mechanical mistakes (semgrep-mechanical.yml): only what is new since HEAD is reported.
# In CI, HEAD is the PR's base here (tools/precommit/stage_for_ci.sh), so this judges the
# whole PR. The script holds the scanned paths and the Semgrep flags for the hook too.
run "$PY" tools/precommit/check_mechanical.py
run "${B}vulture"  # paths and settings: pyproject.toml [tool.vulture]
run "$PY" -m pytest -q tests/test_style_lint.py
run "$PY" -m pytest -q tests/test_package_contents.py
# Same rule as the course repo: the token check looks only at STAGED files, so an old big file
# is split on the day someone touches it. What is still over the limit:
#   python3 tools/precommit/check_size.py --tracked --list
run "$PY" tools/precommit/check_size.py
exit $rc
