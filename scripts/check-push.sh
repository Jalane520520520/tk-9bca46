#!/usr/bin/env bash
# The full checks, run by hand: types, import boundaries, the full suite. No hook runs
# them on push; CI runs the same steps on every pull request and every push to main.
# Needs the tools of requirements-check.txt on PATH, or set TOOLS_BIN to their folder.
# Runs from any directory. Prints one line
# per step with its seconds; a failing step also prints its log after its line.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
B="${TOOLS_BIN:+$TOOLS_BIN/}"
[ -z "${TOOLS_BIN:-}" ] || PATH="$TOOLS_BIN:$PATH"
rc=0
# The browser tests skip when Playwright or Chrome is missing; at push time that skip
# is a failure (ticket 52), so the typed-box checks cannot quietly stop running.
export REQUIRE_UI="${REQUIRE_UI:-playwright}"
now() { python3 -c 'import time; print(f"{time.time():.3f}")' 2>/dev/null || date +%s; }
run() {
    local name=$1 log t0 t1 secs
    shift
    log=$(mktemp "${TMPDIR:-/tmp}/spm-push-step.XXXXXX") || return 1
    echo "== $name"
    t0=$(now)
    "$@" >"$log" 2>&1
    local code=$?
    t1=$(now)
    secs=$(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", b - a }')
    if [ "$code" -eq 0 ]; then
        printf '  ok      %-8s %7s s\n' "$name" "$secs"
    else
        printf '  FAILED  %-8s %7s s\n' "$name" "$secs"
        echo "FAILED $name: $*"
        cat "$log"
        rc=1
    fi
    rm -f "$log"
}
run pyright "${B}pyright"
run imports "${B}lint-imports"
run suite bash scripts/run-suite.sh
exit $rc
