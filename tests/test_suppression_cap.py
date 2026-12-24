"""The count of suppression comments may fall but never rise."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "spm_report"
SCRIPT = ROOT / "scripts" / "check_suppressions.py"


def git(folder, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=folder,
        check=True,
        capture_output=True,
    )


class SuppressionCap(unittest.TestCase):
    def run_script(self, package, baseline, *flags):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(package), *flags, str(baseline)],
            capture_output=True,
            text=True,
            check=False,
        )

    def package_with(self, tmp, source):
        package = Path(tmp) / "pkg"
        package.mkdir()
        (package / "a.py").write_text(source, encoding="utf-8")
        baseline = Path(tmp) / "base.json"
        return package, baseline

    def test_the_package_has_no_more_suppressions_than_the_baseline(self):
        got = self.run_script(
            PACKAGE,
            ROOT / "scripts" / "suppressions_baseline.json",
            "--baseline",
        )
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)

    def test_a_new_noqa_fails_and_an_old_one_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "import os  # noqa: F401\n"
            )
            self.run_script(package, baseline, "--write-baseline")
            self.assertEqual(json.loads(baseline.read_text()), {"noqa:F401": 1})
            self.assertEqual(
                self.run_script(package, baseline, "--baseline").returncode, 0
            )
            (package / "a.py").write_text(
                "import os  # noqa: F401\nimport re  # noqa: F401, V104\n"
            )
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("noqa:F401: 2 found, baseline 1", got.stdout)
            self.assertIn("noqa:V104: 1 found, baseline 0", got.stdout)

    def test_a_pyright_ignore_and_a_bare_noqa_are_counted_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(tmp, "x = 1\n")
            self.run_script(package, baseline, "--write-baseline")
            (package / "a.py").write_text(
                "y = f()  # pyright: ignore[reportCallIssue]\nz = 2  # noqa\n"
            )
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("pyright: ignore: 1 found", got.stdout)
            self.assertIn("noqa: 1 found", got.stdout)

    def test_text_in_a_string_is_not_a_suppression(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(tmp, 's = "# noqa: F401"\n')
            self.run_script(package, baseline, "--write-baseline")
            self.assertEqual(json.loads(baseline.read_text()), {})

    def test_fewer_suppressions_than_the_baseline_fail_until_it_is_lowered(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "import os  # noqa: F401\n"
            )
            self.run_script(package, baseline, "--write-baseline")
            (package / "a.py").write_text("import os\n")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("lower noqa:F401 in the baseline to 0", got.stdout)

    def test_one_kind_rising_fails_even_when_the_total_falls(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp,
                "import os  # noqa: F401\nimport re  # noqa: F401\n"
                "import sys  # noqa: F401\n",
            )
            self.run_script(package, baseline, "--write-baseline")
            (package / "a.py").write_text("print(1)  # noqa: T201\n")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("noqa:T201: 1 found, baseline 0", got.stdout)

    def test_a_baseline_above_the_count_fails_so_no_slack_is_left_to_grow_into(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "import os  # noqa: F401\n"
            )
            baseline.write_text('{"noqa:F401": 2}', encoding="utf-8")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("lower noqa:F401 in the baseline to 1", got.stdout)

    def test_a_baseline_that_raises_a_kind_over_the_committed_one_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "print(1)  # noqa: T201\nprint(2)  # noqa: T201\n"
            )
            git(tmp, "init", "-q")
            baseline.write_text('{"noqa:T201": 1}', encoding="utf-8")
            git(tmp, "add", baseline.name)
            git(tmp, "commit", "-q", "-m", "baseline")
            baseline.write_text('{"noqa:T201": 2}', encoding="utf-8")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 1)
            self.assertIn("1 in the committed baseline", got.stdout)

    def test_a_baseline_that_only_falls_over_the_committed_one_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "print(1)  # noqa: T201\n"
            )
            git(tmp, "init", "-q")
            baseline.write_text('{"noqa:T201": 2}', encoding="utf-8")
            git(tmp, "add", baseline.name)
            git(tmp, "commit", "-q", "-m", "baseline")
            baseline.write_text('{"noqa:T201": 1}', encoding="utf-8")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 0, got.stdout)
