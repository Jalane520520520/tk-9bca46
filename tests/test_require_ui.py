"""REQUIRE_UI=playwright turns a browser test that could not open Chrome into a failure.

CI sets it (ticket 52): a runner without Chrome must go red, not skip in silence.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]

CASE = """
import unittest
from tests.test_page_script import NO_CHROME


class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest(NO_CHROME.format("Executable doesn't exist"))

    def test_page(self):
        pass
"""


def run(require):
    with tempfile.TemporaryDirectory(dir=DEAL / "tests") as tmp:
        case = Path(tmp) / "test_case.py"
        case.write_text(CASE, encoding="utf-8")
        env = dict(os.environ, REQUIRE_UI=require)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(DEAL / "scripts" / "pytest_plugins"), str(DEAL)]
        )
        r = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "requireui",
                "-p",
                "no:cacheprovider",
                str(case),
            ],
            cwd=DEAL,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    return r.returncode, r.stdout


class RequireUi(unittest.TestCase):
    def test_no_chrome_fails_when_playwright_is_required(self):
        rc, out = run("playwright")
        self.assertNotEqual(rc, 0, out)
        self.assertRegex(
            out, r"1 (failed|error)"
        )  # a setUpClass skip turns into an error

    def test_no_chrome_is_a_skip_on_a_machine_that_does_not_require_it(self):
        rc, out = run("")
        self.assertEqual(rc, 0, out)
        self.assertIn("1 skipped", out)
