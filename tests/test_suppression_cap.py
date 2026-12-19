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


class SuppressionCap(unittest.TestCase):
    def run_script(self, package, baseline, *flags):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(package), *flags, str(baseline)],
            capture_output=True,
            text=True,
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

    def test_fewer_suppressions_pass_and_say_to_lower_the_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            package, baseline = self.package_with(
                tmp, "import os  # noqa: F401\n"
            )
            self.run_script(package, baseline, "--write-baseline")
            (package / "a.py").write_text("import os\n")
            got = self.run_script(package, baseline, "--baseline")
            self.assertEqual(got.returncode, 0)
            self.assertIn("lower it", got.stdout)
