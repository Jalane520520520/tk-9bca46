"""CI runs the page's browser checks on Windows, in Edge (ticket 52, 12-18 change).

The client's app window is Edge WebView2, so the browser checks run on the Windows runner
with the Edge that is already there: no Chrome set-up, no browser download, and a missing
browser is a red run, not a skip. Only a Windows CI run proves the Edge part itself; this
test reads the workflow file.
"""

import re
import unittest
from pathlib import Path

from tests.test_ci_config import RUN_SUITE_OPTIONS_ONLY

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/checks.yml"


def jobs():
    """Job name -> its text, read from the two-space-indented keys under `jobs:`."""
    text = WORKFLOW.read_text(encoding="utf-8")
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([a-z][\w-]*):\n", body, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def runner(job):
    return re.search(r"^\s+runs-on:\s*(\S+)", job, flags=re.MULTILINE).group(1)


class BrowserChecksOnWindows(unittest.TestCase):
    def setUp(self):
        self.jobs = jobs()
        self.windows = [
            j for j in self.jobs.values() if runner(j).startswith("windows")
        ]

    def test_a_windows_job_installs_playwright_and_requires_it(self):
        self.assertTrue(self.windows, "no Windows job")
        for job in self.windows:
            self.assertRegex(job, r"\(pytest\|[^)]*\bplaywright\b[^)]*\)")
            self.assertRegex(job, r"REQUIRE_UI:\s*\S*\bplaywright\b")

    def test_the_windows_job_runs_the_browser_files(self):
        # The full suite (scripts/run-suite.sh with no file list) takes them in.
        for job in self.windows:
            self.assertRegex(job, RUN_SUITE_OPTIONS_ONLY)

    def test_no_linux_job_drives_a_browser(self):
        for name, job in self.jobs.items():
            if runner(job).startswith("ubuntu"):
                with self.subTest(name):
                    self.assertNotRegex(
                        job.lower(), r"playwright|chrome|test_e2e"
                    )

    def test_no_browser_is_downloaded_or_set_up(self):
        text = WORKFLOW.read_text(encoding="utf-8").lower()
        for banned in ("playwright install", "setup-chrome", "browser-actions"):
            with self.subTest(banned):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
