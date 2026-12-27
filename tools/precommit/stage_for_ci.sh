#!/bin/sh
# Usage: sh tools/precommit/stage_for_ci.sh BASE
base=$1
if [ -z "$(printf '%s' "$base" | tr -d 0)" ]; then
    base=$(git merge-base origin/main HEAD 2>/dev/null) || base=
fi
if [ -n "$base" ]; then
    exec git reset -q --soft "$base"
fi
exec git update-ref -d HEAD
