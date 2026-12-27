#!/usr/bin/env bash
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

sudo apt-get update -qq
sudo apt-get install -y -qq fonts-wqy-zenhei

{
  echo "PYTHON=$RUNNER_TEMP/app/bin/python"
  echo "TOOLS_BIN=$RUNNER_TEMP/tools/bin"
  echo "SPM_HOOK_PYTHON=$RUNNER_TEMP/tools/bin/python"
  echo "SPM_TEST_DATABASE=local"
  echo "HYPOTHESIS_PROFILE=ci"
  echo "PYTHONUTF8=1"
} >> "$GITHUB_ENV"
