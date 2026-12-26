"""Usage: python scripts/check_version_raise.py [--base REF] [--root REPO]

A change to the app raises its version (ticket 69). The app is spm_report/ and
what is built from it: ci/app/ (the build copy) and ci/installer/. When any of
them differs from REF (default HEAD; in CI, HEAD is the PR's base, set by
tools/precommit/stage_for_ci.sh), spm_report/_version.py must hold a version
above REF's, and CHANGELOG.md a heading `## X.Y.Z` for it. A change anywhere
else (tests, tools, docs) needs no raise. With no REF (a repo with no commit
yet), or no _version.py at REF, there is nothing to raise from and the check
passes.
"""

import argparse
import os
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP_PATHS = ("spm_report", "ci/app", "ci/installer")
VERSION_FILE = "spm_report/_version.py"
VERSION = re.compile(r'__version__ = "(\d+)\.(\d+)\.(\d+)"')


class VersionUnreadable(ValueError):
    """_version.py does not hold one MAJOR.MINOR.PATCH version."""


class GitFailed(RuntimeError):
    """A git command the check needs exited non-zero."""


def parse_version(text: str) -> tuple[int, int, int]:
    match = VERSION.search(text)
    if match is None:
        raise VersionUnreadable(f"no MAJOR.MINOR.PATCH version in {text!r}")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def dotted(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    drop = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    return subprocess.run(
        ["git", *args],
        cwd=root,
        env={k: v for k, v in os.environ.items() if k not in drop},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def changed_app_files(root: pathlib.Path, base: str) -> list[str]:
    """App files that differ from BASE in the working tree, new ones included."""
    tracked = git(root, "diff", "-z", "--name-only", base, "--", *APP_PATHS)
    if tracked.returncode != 0:
        raise GitFailed(tracked.stderr)
    untracked = git(
        root,
        "ls-files",
        "-z",
        "--others",
        "--exclude-standard",
        "--",
        *APP_PATHS,
    )
    if untracked.returncode != 0:
        raise GitFailed(untracked.stderr)
    names = tracked.stdout.split("\0") + untracked.stdout.split("\0")
    return sorted({name for name in names if name})


def has_changelog_entry(
    root: pathlib.Path, version: tuple[int, int, int]
) -> bool:
    changelog = root / "CHANGELOG.md"
    if not changelog.exists():
        return False
    heading = re.compile(rf"^## {re.escape(dotted(version))}$", re.M)
    return bool(heading.search(changelog.read_text(encoding="utf-8")))


def problems(root: pathlib.Path, base: str) -> list[str]:
    if git(
        root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"
    ).returncode:
        return []
    before_text = git(root, "show", f"{base}:{VERSION_FILE}")
    if before_text.returncode != 0:
        return []
    changed = changed_app_files(root, base)
    if not changed:
        return []
    before = parse_version(before_text.stdout)
    now = parse_version((root / VERSION_FILE).read_text(encoding="utf-8"))
    if now <= before:
        return [
            f"the app changed ({len(changed)} files, first {changed[0]}) but "
            f"{VERSION_FILE} is {dotted(now)}, not above {dotted(before)}: "
            "raise PATCH for a fix, MINOR for a feature, MAJOR for a break "
            "(settings file, database schema, licence format)"
        ]
    if not has_changelog_entry(root, now):
        return [f"CHANGELOG.md has no '## {dotted(now)}' entry"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    args = parser.parse_args()
    found = problems(args.root, args.base)
    print("\n".join(found) or "ok (version raised, or no app change)")  # noqa: T201
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
