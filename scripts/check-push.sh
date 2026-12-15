#!/usr/bin/env bash
# The push-time checks, as plain commands: types, import boundaries, the full suite.
# Needs the tools of requirements-check.txt on PATH, or set TOOLS_BIN to their folder.
set -uo pipefail
cd "$(dirname "$0")/.."
B="${TOOLS_BIN:+$TOOLS_BIN/}"
rc=0
run() { echo "== $*"; "$@" || rc=1; }
run "${B}pyright"
run "${B}lint-imports"
run bash scripts/run-suite.sh
exit $rc
