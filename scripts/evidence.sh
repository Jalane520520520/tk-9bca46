#!/usr/bin/env bash
set -euo pipefail
steps="${1:?usage: bash scripts/evidence.sh STEPS.py [NAME]}"
steps="$(cd "$(dirname "$steps")" && pwd)/$(basename "$steps")"
cd "$(dirname "$0")/.."
name="${2:+$2-}"
evidence_dir="${EVIDENCE_DIR:-/tmp/evidence}"
base="${EVIDENCE_BASE:-origin/${BASE_REF:?set EVIDENCE_BASE or BASE_REF: the base to photograph}}"
mkdir -p "$evidence_dir"

scratch="$(mktemp -d)"
before="$scratch/base"
git worktree add -q --detach "$before" "$base"
runner=tests/evidence_run.py
cleanup() {
    rm -f "$runner" "$before/$runner"
    git worktree remove --force "$before" || true
    rm -rf "$scratch"
}
trap cleanup EXIT

shoot() {
    local tree=$1 picture=$2
    cp tools/evidence/runner.py "$tree/$runner"
    (cd "$tree" && EVIDENCE_STEPS="$steps" EVIDENCE_SHOT="$picture" \
        bash scripts/run-suite.sh -q -p no:xdist -p no:cacheprovider "$runner")
    rm -f "$tree/$runner"
}
shoot "$before" "$evidence_dir/${name}before.png"
shoot "$PWD" "$evidence_dir/${name}after.png"
"${PYTHON:-python3}" tools/evidence/shrink.py "$evidence_dir/${name}before.png" "$evidence_dir/${name}after.png"
