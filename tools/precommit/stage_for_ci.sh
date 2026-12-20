#!/bin/sh
# Usage: sh tools/precommit/stage_for_ci.sh BASE
# Makes what CI judges the "staged files", as a one-commit version of it would be staged
# locally: git reset --soft BASE (the PR's base, or the commit before the push).
# A branch's first push has no BASE (empty or all zeros). Then the base is where the branch
# left origin/main, so HEAD still exists and check_mechanical.py's baseline sees old lines
# as old. With no origin/main either, HEAD is deleted: every tracked file is new.
base=$1
if [ -z "$(printf '%s' "$base" | tr -d 0)" ]; then
    base=$(git merge-base origin/main HEAD 2>/dev/null) || base=
fi
if [ -n "$base" ]; then
    exec git reset -q --soft "$base"
fi
exec git update-ref -d HEAD
