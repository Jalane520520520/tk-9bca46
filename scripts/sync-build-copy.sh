#!/usr/bin/env bash
# Re-copy the source files that ci/app keeps byte-identical copies of
# (tests/test_version_lock.py and tests/test_rename_1127.py compare them).
# ci/app/run_web.py exists only there and is not touched.
set -euo pipefail
cd "$(dirname "$0")/.."
rsync -a --delete --exclude '__pycache__' spm_report/ ci/app/spm_report/
for f in run_selfcheck.py tools/license_tool.py tools/make_license.py; do
  cp "$f" "ci/app/$f"
done
