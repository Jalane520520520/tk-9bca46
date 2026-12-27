"""The mechanical-mistake check (semgrep-mechanical.yml): one command for the hook and CI.

Usage, from the project folder: python3 tools/precommit/check_mechanical.py [file ...]

With files (the hook's staged files) it scans those; with none (scripts/check-commit.sh)
it scans PATHS. Only findings that are new against HEAD are reported, so an old line
waits until someone edits it; editing it makes its finding new. In a repo with no
commit nothing is old, so every finding counts. Exit 0 only if nothing new is found.
"""

import os
import shutil
import subprocess
import sys

RULES = "semgrep-mechanical.yml"
PATHS = (
    "spm_report",
    "tests",
    "tools",
    "scripts",
    "semgrep-mechanical.yml",
    "semgrep-rules.yml",
    "ci/.github",
    "report.ini",
    "settings.example.ini",
    "ci/app/report.ini",
    "ci/app/settings.example.ini",
)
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


def command(files):
    baseline = ["--baseline-commit", "HEAD"] if has_commit() else []
    return [
        semgrep_exe(),
        "--config",
        RULES,
        *baseline,
        *FLAGS,
        *(files or [path for path in PATHS if os.path.exists(path)]),
    ]


def main(files):
    return subprocess.run(command(files), check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
