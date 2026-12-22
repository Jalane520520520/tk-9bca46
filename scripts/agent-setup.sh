#!/usr/bin/env bash
# SPM's Python tools for the agent workflows (.github/workflows/agent-*.yml), on a
# GitHub Linux machine. The same two environments, from the same pinned files, as the
# linux job in checks.yml: the app's (PYTHON) and the checking tools' (TOOLS_BIN).
# Then the pre-commit hook, so the agent's commits are checked like ours.
set -euo pipefail
cd "$(dirname "$0")/.."
version="$(cat .python-version)"
pipx install uv==0.12.7

uv venv --python "$version" "$RUNNER_TEMP/app"
uv pip install --python "$RUNNER_TEMP/app/bin/python" --require-hashes -r requirements.txt
grep -E '^(pytest|pytest-cov|pytest-timeout|pytest-xdist|hypothesis|coverage|pypdf|playwright)(==|$)' requirements-check.txt > "$RUNNER_TEMP/test-pins.txt"
uv pip install --python "$RUNNER_TEMP/app/bin/python" -r "$RUNNER_TEMP/test-pins.txt"

uv venv --python "$version" "$RUNNER_TEMP/tools"
uv pip install --python "$RUNNER_TEMP/tools/bin/python" -r requirements-check.txt
npm ci --prefix tools/precommit

sh tools/precommit/install.sh

# The steps after this one, the agent's among them, see these.
{
  echo "PYTHON=$RUNNER_TEMP/app/bin/python"
  echo "TOOLS_BIN=$RUNNER_TEMP/tools/bin"
  echo "SPM_HOOK_PYTHON=$RUNNER_TEMP/tools/bin/python"
  echo "SPM_TEST_DATABASE=local"
  echo "HYPOTHESIS_PROFILE=ci"
  echo "PYTHONUTF8=1"
} >> "$GITHUB_ENV"
