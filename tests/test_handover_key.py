"""tools/check_handover_key.py: the hand-over check run on the machine that holds out/."""

import tempfile
import unittest
from pathlib import Path

from tools import check_handover_key, make_license


class HandoverKeyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def key(self, handover):
        path = self.out / handover / "key.pem"
        return path, make_license.new_key(path)

    def test_the_key_of_a_real_handover_folder_is_found(self):
        path, _ = self.key("交客户_v1.14")
        self.assertEqual(check_handover_key.handover_keys(self.out), [path])

    def test_a_key_of_the_apps_pair_is_not_reported(self):
        path, public_key = self.key("交客户_v1.14")
        self.assertEqual(
            check_handover_key.mismatched_keys([path], public_key), []
        )

    def test_a_key_of_another_pair_is_reported(self):
        path, _ = self.key("交客户_v1.14")
        self.assertEqual(
            check_handover_key.mismatched_keys([path], "another public key"),
            [path],
        )

    def test_folders_before_the_real_key_are_not_checked(self):
        self.key("交客户_v1.11")
        self.assertEqual(check_handover_key.handover_keys(self.out), [])

    def test_versions_compare_as_numbers_not_text(self):
        self.key("交客户_v1.2")
        path, _ = self.key("交客户_v1.14")
        self.assertEqual(check_handover_key.handover_keys(self.out), [path])

    def test_no_handover_folder_fails(self):
        self.assertEqual(check_handover_key.main([str(self.out)]), 1)

    def test_a_key_that_is_not_the_apps_fails(self):
        self.key("交客户_v1.14")
        self.assertEqual(check_handover_key.main([str(self.out)]), 1)


if __name__ == "__main__":
    unittest.main()
