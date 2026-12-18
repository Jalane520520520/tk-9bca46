import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_state_writes.py"


def run(source: str, name: str = "x.py") -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    return r.returncode, r.stdout


class StateWritesTest(unittest.TestCase):
    def assertReported(self, source: str) -> None:
        rc, out = run(source)
        self.assertEqual(rc, 1, source)
        self.assertIn("state-file-written-in-place", out)

    def test_open_for_write_is_reported(self):
        self.assertReported('open(p, "w").write("x")\n')

    def test_open_for_binary_write_with_more_arguments_is_reported(self):
        self.assertReported('open(p, "wb", buffering=0)\n')

    def test_write_text_and_write_bytes_are_reported(self):
        self.assertReported("p.write_text('x')\n")
        self.assertReported("p.write_bytes(b'x')\n")

    def test_every_mode_that_truncates_or_overwrites_is_reported(self):
        for mode in ("w+", "wt", "w+b", "r+", "rb+", "x", "xb"):
            self.assertReported(f'open(p, "{mode}")\n')

    def test_the_mode_given_by_keyword_is_reported(self):
        self.assertReported('open(p, mode="w")\n')
        self.assertReported('open(p, encoding="utf-8", mode="wb")\n')

    def test_a_path_opened_for_write_is_reported(self):
        self.assertReported('p.open("w")\n')
        self.assertReported('Path(x).open(mode="wb")\n')

    def test_io_and_codecs_open_for_write_are_reported(self):
        self.assertReported('io.open(p, "w")\n')
        self.assertReported('codecs.open(p, "w", "utf-8")\n')

    def test_os_open_with_a_write_flag_is_reported(self):
        self.assertReported("os.open(p, os.O_WRONLY | os.O_CREAT)\n")
        self.assertReported("os.open(p, os.O_RDWR)\n")

    def test_reading_and_appending_are_not_reported(self):
        src = (
            'open(p, "r")\nopen(p)\nopen(p, "a")\nopen(p, mode="rb")\n'
            'p.open("a+b")\np.open()\nos.open(p, os.O_RDONLY)\n'
        )
        self.assertEqual(run(src)[0], 0)

    def test_a_mode_that_is_not_written_out_is_reported(self):
        # the mode can only be judged when it is a literal; a name may hold "w"
        for source in (
            "open(p, mode)\n",
            "open(p, mode=m)\n",
            'open(p, f"{m}b")\n',
            "Path(p).open(mode=m)\n",
            "io.open(p, MODE)\n",
            "os.open(p, flags)\n",
        ):
            with self.subTest(source):
                self.assertReported(source)

    def test_open_under_another_name_is_reported(self):
        for source in (
            "from os import open as raw_open\nraw_open(p, os.O_WRONLY)\n",
            'from io import open as o\no(p, "w")\n',
            'from codecs import open\nopen(p, "w", "utf-8")\n',
            "import os as system\nsystem.open(p, system.O_TRUNC)\n",
            'import io as stream\nstream.open(p, "wb")\n',
        ):
            with self.subTest(source):
                self.assertReported(source)

    def test_reading_under_another_name_is_not_reported(self):
        for source in (
            'from io import open as o\no(p, "rb")\n',
            "import os as system\nsystem.open(p, system.O_RDONLY)\n",
            "open(p)\nopen(p, encoding=enc)\n",
            "Image.open(path)\nwebbrowser.open(url)\n",
        ):
            with self.subTest(source):
                self.assertEqual(run(source)[0], 0, source)

    def test_a_variable_named_tmp_is_no_way_round_the_helper(self):
        self.assertReported("tmp.write_text('x')\n")
        self.assertReported("tmp.write_bytes(b'x')\n")

    def test_a_nosemgrep_comment_no_longer_silences_it(self):
        self.assertReported(
            "# nosemgrep: state-file-written-in-place\np.write_text('x')\n"
        )
        self.assertReported(
            "p.write_text('x')  # nosemgrep: state-file-written-in-place\n"
        )

    def test_the_one_atomic_helper_may_write(self):
        src = 'f = open(tmp, "wb")\n'
        self.assertEqual(run(src, "spm_report/atomic.py")[0], 0)
        self.assertEqual(run(src, "other/atomic.py")[0], 1)

    def test_the_real_package_has_no_findings(self):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), str(ROOT / "spm_report")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r.returncode, 0, r.stdout)


class OneCheckTest(unittest.TestCase):
    """The rule lives in one place: this script. No second copy in semgrep."""

    def test_there_is_no_semgrep_copy_of_the_rule(self):
        self.assertFalse((ROOT / "semgrep-rules.yml").exists())
        for rel in (
            "scripts/check-commit.sh",
            "scripts/reapply.sh",
            ".github/workflows/checks.yml",
            "requirements-check.txt",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("semgrep", text, rel)

    def test_the_commit_checks_and_ci_run_this_script(self):
        for rel in (
            "scripts/check-commit.sh",
            ".github/workflows/checks.yml",
            "tools/precommit/package.json",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("scripts/check_state_writes.py", text, rel)
