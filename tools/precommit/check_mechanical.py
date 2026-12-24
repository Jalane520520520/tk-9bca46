"""The mechanical-mistake check (semgrep-mechanical.yml): one command for the hook and CI.

Usage, from the project folder: python3 tools/precommit/check_mechanical.py [file ...]

With files (the hook's staged files) it scans those; with none (scripts/check-commit.sh)
it scans PATHS. The project holds no finding of most rules, so every finding of those
counts. A rule in NOT_YET_CLEAN still has old findings in the project: of that rule only
findings new against HEAD are reported, so an old line waits until someone edits it;
editing it makes its finding new. In a repo with no commit nothing is old, so every
finding counts. Exit 0 only if nothing is reported.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RULES = "semgrep-mechanical.yml"
# Rules whose old findings are not cleaned yet; a rule leaves this list when
# `semgrep --config semgrep-mechanical.yml` reports none of it on PATHS.
NOT_YET_CLEAN = ("test-makes-up-data",)
PATHS = (
    "spm_report",
    "tests",
    "tools/precommit/tests",
    "report.ini",
    "settings.example.ini",
    "ci/app/report.ini",
    "ci/app/settings.example.ini",
)
# --disable-nosem: no comment can silence these rules.
FLAGS = (
    "--disable-nosem",
    "--metrics=off",
    "--disable-version-check",
    "--quiet",
    "--error",
)


def semgrep_exe():
    tools = os.environ.get("TOOLS_BIN", "")
    found = shutil.which(
        "semgrep", path=os.pathsep.join([tools, os.environ.get("PATH", "")])
    )
    if not found:
        raise SystemExit(
            "semgrep is not installed (requirements-check.txt; TOOLS_BIN)"
        )
    return found


def has_commit():
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "HEAD"],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def rule_ids():
    """The ids of the rules in RULES, in file order."""
    text = Path(RULES).read_text(encoding="utf-8")
    return re.findall(r"^\s*- id:\s*(\S+)", text, flags=re.MULTILINE)


def _excluded(rules):
    return [flag for rule in rules for flag in ("--exclude-rule", rule)]


def commands(files):
    """Two Semgrep runs: the clean rules on every line, NOT_YET_CLEAN on new lines only."""
    scan = [semgrep_exe(), "--config", RULES, *FLAGS]
    targets = list(files or PATHS)
    if not has_commit():
        return [[*scan, *targets]]
    every_line = [*scan, *_excluded(NOT_YET_CLEAN), *targets]
    clean = [rule for rule in rule_ids() if rule not in NOT_YET_CLEAN]
    new_lines = [
        *scan,
        *_excluded(clean),
        "--baseline-commit",
        "HEAD",
        *targets,
    ]
    return [every_line, new_lines]


def main(files):
    codes = [
        subprocess.run(command, check=False).returncode
        for command in commands(files)
    ]
    return max(codes)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
