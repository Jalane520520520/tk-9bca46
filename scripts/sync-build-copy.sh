#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
rsync -a --delete --exclude '__pycache__' spm_report/ ci/app/spm_report/
for f in run_selfcheck.py tools/license_tool.py tools/make_license.py; do
  cp "$f" "ci/app/$f"
done
