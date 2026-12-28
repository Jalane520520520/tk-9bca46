#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
B="${TOOLS_BIN:+$TOOLS_BIN/}"
PY="${PYTHON:-${B}python}"
"${B}ruff" format
"${B}ruff" check --fix --output-format=concise || true
"${B}ruff" check --add-noqa
"${B}ruff" format                  # the noqa comments can move a wrapped line
"${B}ruff" check --add-noqa
"$PY" scripts/check_sizes.py spm_report --write-baseline scripts/sizes_baseline.json
"$PY" scripts/check_suppressions.py spm_report --write-baseline scripts/suppressions_baseline.json
bash scripts/sync-build-copy.sh
echo "done: now run scripts/check-commit.sh and scripts/check-push.sh and look at the diff"
