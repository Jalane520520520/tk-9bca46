#!/usr/bin/env bash
# Before and after screenshots of the real app for a pull request: the same steps on
# the base branch (before) and on this working tree (after), saved as
# /tmp/evidence/before.png and /tmp/evidence/after.png, each at most 300 KB.
#
#   bash scripts/evidence.sh STEPS.py [NAME]
#
# STEPS.py says what a person does (tools/evidence/runner.py has the interface and
# tools/evidence/example_steps.py an example). NAME, when given, names the pair
# NAME-before.png / NAME-after.png, for a PR with several. The base is EVIDENCE_BASE
# (a commit: the implement workflow passes where the agent started), else
# origin/$BASE_REF (the review workflow sets it to the pull request's base branch).
# Needs PYTHON (the app's Python, as for scripts/run-suite.sh) and Google Chrome.
set -euo pipefail
steps="${1:?usage: bash scripts/evidence.sh STEPS.py [NAME]}"
# Before the cd below, so a STEPS path is from where the caller stands.
steps="$(cd "$(dirname "$steps")" && pwd)/$(basename "$steps")"
cd "$(dirname "$0")/.."
name="${2:+$2-}"
evidence_dir="${EVIDENCE_DIR:-/tmp/evidence}"
base="${EVIDENCE_BASE:-origin/${BASE_REF:?set EVIDENCE_BASE or BASE_REF: the base to photograph}}"
mkdir -p "$evidence_dir"

scratch="$(mktemp -d)"
before="$scratch/base"
git worktree add -q --detach "$before" "$base"
# Not test_*.py: a copy a kill leaves behind is not collected by the suite.
runner=tests/evidence_run.py
cleanup() {
    rm -f "$runner" "$before/$runner"
    git worktree remove --force "$before" || true
    rm -rf "$scratch"
}
trap cleanup EXIT

shoot() { # $1 = the tree, $2 = the picture
    cp tools/evidence/runner.py "$1/$runner"
    (cd "$1" && EVIDENCE_STEPS="$steps" EVIDENCE_SHOT="$2" \
        bash scripts/run-suite.sh -q -p no:xdist -p no:cacheprovider "$runner")
    rm -f "$1/$runner"
}
shoot "$before" "$evidence_dir/${name}before.png"
shoot "$PWD" "$evidence_dir/${name}after.png"
"${PYTHON:-python3}" tools/evidence/shrink.py "$evidence_dir/${name}before.png" "$evidence_dir/${name}after.png"
