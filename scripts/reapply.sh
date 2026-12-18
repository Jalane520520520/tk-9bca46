#!/usr/bin/env bash
# Repeat the MECHANICAL parts of the lint set-up on code that has changed since
# (merged branches). Run it from a clean tree, commit the result as ONE commit, and add
# the commit to .git-blame-ignore-revs. Plain commands only; nothing here is a custom tool.
#
#   1. ruff format                 whole package, tests, tools, scripts
#   2. ruff check --fix            safe fixes (imports, f-strings, ...)
#   3. ruff check --add-noqa       marks every finding left, with its rule, line by line
#   4. size baseline               accepts today's long files/functions, nothing new
#   5. semgrep nosemgrep marks     one comment line above each hit of rule 1
#   6. ci/app copy                 sync-build-copy.sh
#
# NOT mechanical (done by hand in the original commits, redo if the lines come back):
#   renamed ambiguous names (E741), `raise ... from err` (B904), the pyright annotations
#   and `# pyright: ignore[rule]` lines, and the three tests that read source text.
# Finish with: bash scripts/check-commit.sh && bash scripts/check-push.sh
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
"${B}semgrep" --config semgrep-rules.yml --metrics=off --disable-version-check --quiet spm_report --json 2>/dev/null |
  "$PY" -c '
import collections, json, sys
by = collections.defaultdict(list)
for r in json.load(sys.stdin)["results"]:
    by[r["path"]].append(r["start"]["line"])
for path, lines in by.items():
    text = open(path, encoding="utf-8").read().split("\n")
    for n in sorted(lines, reverse=True):
        line = text[n - 1]
        text.insert(n - 1, line[: len(line) - len(line.lstrip())] + "# nosemgrep: state-file-written-in-place")
    open(path, "w", encoding="utf-8").write("\n".join(text))
'
"$PY" scripts/check_sizes.py spm_report --write-baseline scripts/sizes_baseline.json   # the marks add lines
bash scripts/sync-build-copy.sh
echo "done: now run scripts/check-commit.sh and scripts/check-push.sh and look at the diff"
