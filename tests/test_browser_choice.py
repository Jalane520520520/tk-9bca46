import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.browser_support import browser_channel


class BrowserChoice(unittest.TestCase):
    def test_windows_uses_edge(self):
        self.assertEqual(browser_channel("win32", {}), "msedge")

    def test_a_mac_and_linux_use_chrome(self):
        for platform in ("darwin", "linux"):
            with self.subTest(platform):
                self.assertEqual(browser_channel(platform, {}), "chrome")

    def test_the_environment_can_name_another_browser(self):
        self.assertEqual(
            browser_channel("darwin", {"SPM_BROWSER": "msedge"}), "msedge"
        )
        self.assertEqual(
            browser_channel("win32", {"SPM_BROWSER": "chrome"}), "chrome"
        )

    def test_an_empty_setting_is_ignored(self):
        self.assertEqual(
            browser_channel("win32", {"SPM_BROWSER": ""}), "msedge"
        )


if __name__ == "__main__":
    unittest.main()
