"""The no-in-place-writes rule (ticket 51) is one Semgrep rule, semgrep-rules.yml.

Each test writes a small Python file, runs Semgrep on it exactly as the hook and CI
do (same rule file, --disable-nosem), and reads the exit code and the rule id.
Run: python3 -m unittest discover -s tools/precommit/tests -p "test_state_writes_rule.py"
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import PROJECT

RULE_ID = "state-file-written-in-place"
SEMGREP = ["--metrics=off", "--disable-version-check", "--quiet", "--error"]


def semgrep_exe():
    tools = os.environ.get("TOOLS_BIN", "")
    found = shutil.which(
        "semgrep", path=os.pathsep.join([tools, os.environ["PATH"]])
    )
    assert found, "semgrep is not installed (requirements-check.txt; TOOLS_BIN)"
    return found


def run(source, name="x.py"):
    """(exit code, output) of the rule on one file named `name` inside a scratch folder."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        r = subprocess.run(
            [
                semgrep_exe(),
                "--config",
                str(PROJECT / "semgrep-rules.yml"),
                "--disable-nosem",
                *SEMGREP,
                name,
            ],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
        )
    return r.returncode, r.stdout + r.stderr


class RuleTest(unittest.TestCase):
    def assertReported(self, source):
        rc, out = run(source)
        self.assertEqual(rc, 1, f"{source!r}\n{out}")
        self.assertIn(RULE_ID, out)

    def test_open_for_write_is_reported(self):
        self.assertReported('open(p, "w").write("x")\n')

    def assertClean(self, source):
        rc, out = run(source)
        self.assertEqual(rc, 0, f"{source!r}\n{out}")

    def test_open_for_binary_write_with_more_arguments_is_reported(self):
        self.assertReported('open(p, "wb", buffering=0)\n')

    def test_every_mode_that_truncates_or_overwrites_is_reported(self):
        modes = ("w+", "wt", "w+b", "r+", "rb+", "x", "xb")
        for m in modes:
            with self.subTest(m):
                self.assertReported(f'open(p, "{m}")\n')

    def test_the_mode_given_by_keyword_is_reported(self):
        self.assertReported('open(p, mode="w")\n')
        self.assertReported('open(p, encoding="utf-8", mode="wb")\n')

    def test_reading_and_appending_are_not_reported(self):
        self.assertClean(
            'open(p, "r")\nopen(p)\nopen(p, "a")\nopen(p, mode="rb")\n'
            'open(p, "a+b")\nopen(p, encoding="utf-8")\n'
        )

    def test_a_path_opened_for_write_is_reported(self):
        self.assertReported('p.open("w")\n')
        self.assertReported('Path(x).open(mode="wb")\n')

    def test_io_and_codecs_open_for_write_are_reported(self):
        self.assertReported('io.open(p, "w")\n')
        self.assertReported('codecs.open(p, "w", "utf-8")\n')

    def test_reading_a_path_or_opening_a_picture_is_not_reported(self):
        self.assertClean(
            'p.open("a+b")\np.open()\nImage.open(path)\nwebbrowser.open(url)\n'
            'Image.open("wx.png")\nio.open(p, "rb")\ncodecs.open(p, "r", "utf-8")\n'
        )

    def test_os_open_with_a_write_flag_is_reported(self):
        self.assertReported("os.open(p, os.O_WRONLY | os.O_CREAT)\n")
        self.assertReported("os.open(p, os.O_RDWR)\n")
        self.assertReported("os.open(p, os.O_CREAT | os.O_TRUNC)\n")
        self.assertReported("os.open(p, flags=os.O_WRONLY)\n")

    def test_os_open_for_reading_or_appending_is_not_reported(self):
        self.assertClean("os.open(p, os.O_RDONLY)\nos.open(p, os.O_APPEND)\n")

    def test_write_text_and_write_bytes_are_reported(self):
        self.assertReported("p.write_text('x')\n")
        self.assertReported("p.write_bytes(b'x')\n")
        self.assertReported("Path(x).write_text(s, encoding='utf-8')\n")

    def test_a_variable_named_tmp_is_no_way_round_the_helper(self):
        self.assertReported("tmp.write_text('x')\n")
        self.assertReported("tmp.write_bytes(b'x')\n")

    def test_a_mode_that_is_not_written_out_is_reported(self):
        # a mode can only be judged when it is a literal; a name may hold "w"
        for source in (
            "open(p, mode)\n",
            "open(p, mode=m)\n",
            'open(p, f"{m}b")\n',
            "Path(p).open(mode=m)\n",
            "io.open(p, MODE)\n",
            "codecs.open(p, MODE)\n",
            "os.open(p, flags)\n",
            "os.open(p, flags=get_flags())\n",
        ):
            with self.subTest(source):
                self.assertReported(source)

    def test_a_first_argument_that_is_not_a_mode_is_not_reported(self):
        self.assertClean(
            "Image.open(path)\nwebbrowser.open(url)\nopen(p, encoding=enc)\n"
            "os.open(p, os.O_RDONLY | os.O_CLOEXEC)\nos.open(p, os.O_APPEND)\n"
        )

    def test_open_under_another_name_is_reported(self):
        for source in (
            "from os import open as raw_open\nraw_open(p, os.O_WRONLY)\n",
            'from io import open as o\no(p, "w")\n',
            'from codecs import open\nopen(p, "w", "utf-8")\n',
            "import os as system\nsystem.open(p, system.O_TRUNC)\n",
            'import io as stream\nstream.open(p, "wb")\n',
            'import codecs as c\nc.open(p, "w")\n',
        ):
            with self.subTest(source):
                self.assertReported(source)

    def test_reading_under_another_name_is_not_reported(self):
        for source in (
            'from io import open as o\no(p, "rb")\n',
            "import os as system\nsystem.open(p, system.O_RDONLY)\n",
            'import io as stream\nstream.open(p, "r")\n',
        ):
            with self.subTest(source):
                self.assertClean(source)

    def test_a_nosemgrep_comment_does_not_silence_it(self):
        self.assertReported(
            "# nosemgrep: state-file-written-in-place\np.write_text('x')\n"
        )
        self.assertReported(
            "p.write_text('x')  # nosemgrep: state-file-written-in-place\n"
        )
        self.assertReported("p.write_text('x')  # nosemgrep\n")

    def test_only_the_one_atomic_helper_may_write(self):
        src = 'f = open(tmp, "wb")\n'
        self.assertEqual(run(src, "spm_report/atomic.py")[0], 0)
        self.assertEqual(run(src, "other/atomic.py")[0], 1)
        self.assertEqual(run(src, "spm_report/other.py")[0], 1)
        self.assertEqual(run(src, "tools/spm_report/atomic.py")[0], 1)


class OneCheckTest(unittest.TestCase):
    """One check, and it is Semgrep: no hand-built script beside the rule file."""

    def test_the_hand_built_script_and_its_tests_are_gone(self):
        self.assertFalse(
            (PROJECT / "scripts" / "check_state_writes.py").exists()
        )
        self.assertFalse(
            (PROJECT / "tests" / "test_check_state_writes.py").exists()
        )
        for rel in ("scripts/reapply.sh", "scripts/check_github_copy.py"):
            text = (PROJECT / rel).read_text(encoding="utf-8")
            self.assertNotIn("check_state_writes", text, rel)

    def test_the_hook_and_the_whole_project_check_run_the_rule_with_nosem_disabled(
        self,
    ):
        for rel in ("scripts/check-commit.sh", "tools/precommit/package.json"):
            text = (PROJECT / rel).read_text(encoding="utf-8")
            with self.subTest(rel):
                self.assertIn("semgrep", text)
                self.assertIn("--config semgrep-rules.yml", text)
                self.assertIn("--disable-nosem", text)
                self.assertNotIn("check_state_writes", text)

    def test_ci_runs_the_whole_project_check_and_installs_semgrep(self):
        ci = (PROJECT / ".github" / "workflows" / "checks.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("bash scripts/check-commit.sh", ci)
        self.assertNotIn("check_state_writes", ci)
        pins = (PROJECT / "requirements-check.txt").read_text(encoding="utf-8")
        self.assertRegex(pins, r"(?m)^semgrep==\d+\.\d+\.\d+$")


class RealPackageTest(unittest.TestCase):
    def test_no_write_in_the_package_is_outside_the_helper(self):
        r = subprocess.run(
            [
                semgrep_exe(),
                "--config",
                "semgrep-rules.yml",
                "--disable-nosem",
                *SEMGREP,
                "spm_report",
            ],
            cwd=PROJECT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
