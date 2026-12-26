"""A change to the app raises its version, with a CHANGELOG entry (ticket 69)."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_version_raise.py"
TAG_SCRIPT = ROOT / "scripts" / "tag-release.sh"
sys.path.insert(0, str(ROOT / "scripts"))
import check_version_raise  # noqa: E402


def git(folder, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=folder,
        check=True,
        capture_output=True,
    )


def write(folder, name, text):
    path = Path(folder) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def set_version(folder, version, has_changelog=True):
    write(folder, "spm_report/_version.py", f'__version__ = "{version}"\n')
    if has_changelog:
        write(folder, "CHANGELOG.md", f"# Changelog\n\n## {version}\n\n- x\n")


class VersionRaise(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        git(self.repo, "init", "-q")
        set_version(self.repo, "1.14.0")
        write(self.repo, "spm_report/web.py", "A = 1\n")
        write(self.repo, "ci/installer/SPMReport.iss", "; v\n")
        write(self.repo, "tests/test_a.py", "A = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")

    def tearDown(self):
        self.tmp.cleanup()

    def check(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", self.repo],
            capture_output=True,
            text=True,
        )

    def assert_red(self, says):
        got = self.check()
        self.assertEqual(got.returncode, 1, got.stdout + got.stderr)
        self.assertIn(says, got.stdout)

    def assert_green(self):
        got = self.check()
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)

    def test_an_app_change_with_the_version_unchanged_is_red(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        self.assert_red("is 1.14.0, not above 1.14.0")

    def test_an_app_change_with_the_version_lowered_is_red(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        set_version(self.repo, "1.13.9")
        self.assert_red("is 1.13.9, not above 1.14.0")

    def test_an_app_change_with_the_version_raised_is_green(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        set_version(self.repo, "1.14.1")
        self.assert_green()

    def test_versions_compare_as_numbers_not_text(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        set_version(self.repo, "1.9.0")
        self.assert_red("not above 1.14.0")
        set_version(self.repo, "1.100.0")
        self.assert_green()

    def test_a_raise_without_its_changelog_entry_is_red(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        set_version(self.repo, "1.15.0", has_changelog=False)
        self.assert_red("CHANGELOG.md has no '## 1.15.0' entry")

    def test_staged_changes_count_as_in_ci(self):
        write(self.repo, "spm_report/web.py", "A = 2\n")
        git(self.repo, "add", "-A")
        self.assert_red("not above 1.14.0")

    def test_a_new_app_file_counts_too(self):
        write(self.repo, "spm_report/new_page.py", "B = 1\n")
        self.assert_red("not above 1.14.0")

    def test_an_installer_change_needs_a_raise(self):
        write(self.repo, "ci/installer/SPMReport.iss", "; v2\n")
        self.assert_red("ci/installer/SPMReport.iss")

    def test_a_change_outside_the_app_needs_no_raise(self):
        write(self.repo, "tests/test_a.py", "A = 2\n")
        write(self.repo, "docs/notes.md", "x\n")
        write(self.repo, "tools/thing.py", "x = 1\n")
        self.assert_green()

    def test_a_repo_with_no_commit_has_nothing_to_raise_from(self):
        git(self.repo, "update-ref", "-d", "HEAD")
        self.assert_green()


class ThisRepo(unittest.TestCase):
    def test_check_commit_runs_the_version_check(self):
        text = (ROOT / "scripts" / "check-commit.sh").read_text("utf-8")
        self.assertIn("scripts/check_version_raise.py", text)

    def test_the_current_version_has_a_changelog_entry(self):
        text = (ROOT / check_version_raise.VERSION_FILE).read_text("utf-8")
        version = check_version_raise.parse_version(text)
        self.assertTrue(check_version_raise.has_changelog_entry(ROOT, version))


class TagRelease(unittest.TestCase):
    def test_the_version_at_a_commit_becomes_its_tag_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            origin = Path(tmp) / "origin.git"
            repo = Path(tmp) / "repo"
            git(tmp, "init", "-q", "--bare", str(origin))
            git(tmp, "clone", "-q", str(origin), str(repo))
            write(repo, "scripts/tag-release.sh", TAG_SCRIPT.read_text("utf-8"))
            set_version(repo, "1.14.0")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "1.14.0")
            first = self.tag(repo, "HEAD")
            self.assertEqual(first.returncode, 0, first.stderr)
            set_version(repo, "1.14.1")
            git(repo, "commit", "-q", "-am", "1.14.1")
            self.assertEqual(self.tag(repo, "HEAD").returncode, 0)
            self.assertEqual(self.tag(repo, "HEAD~1").returncode, 0)
            tags = subprocess.run(
                ["git", "ls-remote", "--tags", str(origin)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            self.assertIn("refs/tags/v1.14.0", tags)
            self.assertIn("refs/tags/v1.14.1", tags)
            git(repo, "commit", "-q", "--allow-empty", "-m", "same version")
            again = self.tag(repo, "HEAD")
            self.assertEqual(again.returncode, 1)
            self.assertIn("v1.14.1 is already on", again.stderr)

    def test_a_commit_must_be_named(self):
        got = subprocess.run(
            ["bash", str(TAG_SCRIPT)], capture_output=True, text=True
        )
        self.assertEqual(got.returncode, 2)
        self.assertIn("usage:", got.stderr)

    def tag(self, repo, commit):
        return subprocess.run(
            ["bash", "scripts/tag-release.sh", commit],
            cwd=repo,
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t",
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@t",
            },
        )
