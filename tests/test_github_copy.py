"""The GitHub repo's copy of the check files equals the project's (ticket 46 review).

The project folder in Galaxy is the one source of truth; a PR into the GitHub repo copies
these files over. scripts/check_github_copy.py names every file that is missing or differs.
"""

import shutil
import subprocess
import sys
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEAL / "scripts"))
import check_github_copy  # noqa: E402


def _clone_of(tmp_path):
    clone = tmp_path / "clone"
    for rel in check_github_copy.shared_files(DEAL):
        (clone / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DEAL / rel, clone / rel)
    return clone


def test_the_shared_files_include_the_check_files_and_the_recorded_rows():
    shared = check_github_copy.shared_files(DEAL)
    for rel in (
        "scripts/check-commit.sh",
        "scripts/check_state_writes.py",
        ".importlinter",
        "requirements-check.txt",
        ".github/workflows/checks.yml",
        "tools/precommit/staged.py",
        "tests/fixtures/sitedb_samples_2026-12-14/part_1.tsv",
    ):
        assert rel in shared


def test_an_equal_copy_passes(tmp_path):
    assert check_github_copy.differences(DEAL, _clone_of(tmp_path)) == []


def test_a_changed_or_missing_file_is_named(tmp_path):
    clone = _clone_of(tmp_path)
    (clone / ".importlinter").write_bytes(b"[importlinter]\n")
    (clone / "scripts" / "check_state_writes.py").unlink()
    assert check_github_copy.differences(DEAL, clone) == [
        "differs: .importlinter",
        "missing in GitHub copy: scripts/check_state_writes.py",
    ]


def test_the_script_exits_1_and_prints_them(tmp_path):
    clone = _clone_of(tmp_path)
    (clone / "requirements-check.txt").write_bytes(b"old\n")
    r = subprocess.run(
        [
            sys.executable,
            str(DEAL / "scripts" / "check_github_copy.py"),
            str(clone),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 1
    assert "differs: requirements-check.txt" in r.stdout
