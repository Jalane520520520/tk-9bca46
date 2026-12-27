#!/usr/bin/env bash
# Repeat the MECHANICAL parts of the lint set-up on code that has changed since
# (merged branches). Run it from a clean tree, commit the result as ONE commit, and add
# the commit to .git-blame-ignore-revs. Plain commands only; nothing here is a custom tool.
# Finish with: bash scripts/check-commit.sh && bash scripts/check-push.sh
set -euo pipefail
cd "$(dirname "$0")/.."
B="${TOOLS_BIN:+$TOOLS_BIN/}"
PY="${PYTHON:-${B}python}"
"${B}ruff" format
"${B}ruff" check --fix --output-format=concise || true
"${B}ruff" check --add-noqa
"${B}ruff" format
"${B}ruff" check --add-noqa
"$PY" scripts/check_sizes.py spm_report --write-baseline scripts/sizes_baseline.json
"$PY" scripts/check_suppressions.py spm_report --write-baseline scripts/suppressions_baseline.json
bash scripts/sync-build-copy.sh
echo "done: now run scripts/check-commit.sh and scripts/check-push.sh and look at the diff"
