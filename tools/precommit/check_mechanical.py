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
    ".sandcastle",
    "semgrep-mechanical.yml",
    "semgrep-rules.yml",
    ".github/workflows",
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
