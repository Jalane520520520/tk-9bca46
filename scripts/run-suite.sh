#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts/pytest_plugins${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python}" -m pytest -q -p netguard -p nolic -p requireui "$@"
