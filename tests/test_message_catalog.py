"""The message catalog, spm_report/messages.py: the Client sees the same words it held before
the text moved there, and its templates are filled by name."""

from __future__ import annotations

import string
import unittest

from spm_report import messages
from tests.live_app import LiveApp


class MovedTextReadsTheSame(LiveApp):
    def test_an_unknown_address_posted_when_signed_in_says_there_is_no_such_page(
        self,
    ):
        got = self.req("POST", "/nope", form={}, who="admin")
        self.assertEqual(got.status, 404)
        self.assertIn("没有这个页面", got.text)

    def test_a_missing_download_and_a_missing_picture_say_what_is_missing(self):
        for path, words in (
            ("/download?f=x.pdf", "找不到文件"),
            ("/picture?m=NOPE", "没有这张图"),
        ):
            with self.subTest(path):
                got = self.req("GET", path, who="op")
                self.assertEqual(got.status, 404)
                self.assertIn(words, got.text)


class Templates(unittest.TestCase):
    def test_every_value_in_a_message_is_filled_by_name(self):
        # A bare {} would be filled by position, so a reordered call would swap values.
        for name, text in vars(messages).items():
            if not name.isupper():
                continue
            with self.subTest(name):
                fields = [
                    field
                    for _, field, _, _ in string.Formatter().parse(text)
                    if field is not None
                ]
                self.assertTrue(
                    all(field.isidentifier() for field in fields), fields
                )


if __name__ == "__main__":
    unittest.main()
