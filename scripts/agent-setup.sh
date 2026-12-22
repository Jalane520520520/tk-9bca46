#!/usr/bin/env bash
# SPM's Python tools for the agent workflows (.github/workflows/agent-*.yml), on a
# GitHub Linux machine. Two environments from the pinned files checks.yml uses: the
# app's (PYTHON), with the test pins of the windows job (pytest-timeout, pytest-xdist
# and playwright too), because the agent runs the full suite, which the linux job does
# not; and the checking tools' (TOOLS_BIN). Python comes from .python-version through
# uv, not setup-python. Then the pre-commit hook, so the agent's commits are checked
# like ours.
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

# A Chinese font: every page of the app is Chinese, and without one Chrome draws empty
# boxes in the before/after screenshots (scripts/evidence.sh).
sudo apt-get update -qq
sudo apt-get install -y -qq fonts-wqy-zenhei

# The steps after this one, the agent's among them, see these.
{
  echo "PYTHON=$RUNNER_TEMP/app/bin/python"
  echo "TOOLS_BIN=$RUNNER_TEMP/tools/bin"
  echo "SPM_HOOK_PYTHON=$RUNNER_TEMP/tools/bin/python"
  echo "SPM_TEST_DATABASE=local"
  echo "HYPOTHESIS_PROFILE=ci"
  echo "PYTHONUTF8=1"
} >> "$GITHUB_ENV"
