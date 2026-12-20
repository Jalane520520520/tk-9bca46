"""Usage: python scripts/check_github_copy.py <checkout of the GitHub repo>

The project folder in Galaxy is the one source of truth for the check files; the GitHub
repo (Jalane520520520/deal_0929_SPM) holds copies, which a PR copies over. Run this on the
PR's checkout before opening or updating it: it names every shared file that is missing
from the copy or differs by a byte, and exits 1 if there is any.

Shared: the hook, CI and check configuration, and the recorded real Database rows the
tests fall back to in CI (tests/fixtures; private repo only, never the installer).
"""

import subprocess
import sys
from pathlib import Path

SHARED = (
    ".github/workflows/checks.yml",
    ".importlinter",
    ".prettierignore",
    ".prettierrc.json",
    "pyproject.toml",
    "requirements-check.txt",
    "semgrep-rules.yml",
    "semgrep-mechanical.yml",
    ".semgrepignore",
    "scripts/check-commit.sh",
    "scripts/check-push.sh",
    "scripts/check_github_copy.py",
    "scripts/check_sizes.py",
    "scripts/run-suite.sh",
    "scripts/sizes_baseline.json",
    "scripts/pytest_plugins",
    "tools/precommit",
    "tests/fixtures",
)


def shared_files(project):
    """Tracked files of the project under SHARED, as posix paths relative to it."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *SHARED],
        cwd=project,
        capture_output=True,
        check=True,
    ).stdout
    return sorted(p for p in out.decode().split("\0") if p)


def differences(project, copy):
    out = []
    for rel in shared_files(project):
        c = Path(copy) / rel
        if not c.is_file():
            out.append(f"missing in GitHub copy: {rel}")
        elif c.read_bytes() != (Path(project) / rel).read_bytes():
            out.append(f"differs: {rel}")
    return out


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(__doc__)
        return 2
    found = differences(Path(__file__).resolve().parents[1], Path(argv[1]))
    for line in found:
        sys.stdout.write(line + "\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
