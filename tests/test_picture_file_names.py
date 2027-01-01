import tempfile
import unittest
from pathlib import Path

from spm_report.render_word import find_picture, picture_folder, save_picture

LONG_NAME = "x" * 81


class PictureFileNamesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def saved_as(self, db, machine_no):
        out = save_picture(self.folder, db, machine_no, ".png", b"png")
        return out.relative_to(self.folder).as_posix()

    def test_pictures_already_uploaded_keep_their_file_names(self):
        for db, machine_no, expected in (
            ("db1", "M-1", "db-db1/M-1.png"),
            ("db1", "P-1/2", "db-db1/P-1%2F2.png"),
            ("a/b:..", "a/b:..", "db-a%2Fb%3A%2E%2E/a%2Fb%3A%2E%2E.png"),
            ("..", "..", "db-%2E%2E/%2E%2E.png"),
            ("db1", ".", "db-db1/%2E.png"),
            ("db1", LONG_NAME, "db-db1/06f2e33fb50c972f13b8.png"),
        ):
            with self.subTest(db=db, machine_no=machine_no):
                self.assertEqual(self.saved_as(db, machine_no), expected)

    def test_a_machine_number_with_path_characters_stays_in_its_database_folder(
        self,
    ):
        for machine_no in ("../../escape", "a/b", "a\\b", "..", "C:x"):
            with self.subTest(machine_no=machine_no):
                out = save_picture(
                    self.folder, "db1", machine_no, ".png", b"png"
                )
                self.assertEqual(out.parent, picture_folder(self.folder, "db1"))

    def test_a_saved_picture_is_found_under_its_encoded_name(self):
        for machine_no in ("P-1/2", "a/b:..", "..", LONG_NAME):
            with self.subTest(machine_no=machine_no):
                out = save_picture(
                    self.folder, "db1", machine_no, ".jpg", b"jpg"
                )
                self.assertEqual(
                    find_picture(self.folder, machine_no, "db1"), out
                )


if __name__ == "__main__":
    unittest.main()
