#!/usr/bin/env bash
# The full suite as the push hook and CI run it. Loopback only; no database.
# Three TEST-ONLY plugins (scripts/pytest_plugins): netguard refuses every
# non-loopback connection; nolic opens the start-up install check for tests;
# requireui turns a missing browser or tkinter into a failure (REQUIRE_UI).
#
# Every test under pyproject.toml testpaths runs. There is no ignore or deselect
# list here (the 12-17 decision on skip lists); scripts tests/test_suite_script.py
# fails if one comes back, or if a package the tests import is not pinned.
# The hook's own tests (tools/precommit/tests) are a separate suite: they need
# the checking tools' interpreter (ruff, semgrep, node), so CI runs them in the
# Linux job with TOOLS_BIN python: python -m pytest tools/precommit/tests
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="scripts/pytest_plugins${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python}" -m pytest -q -p netguard -p nolic -p requireui "$@"
