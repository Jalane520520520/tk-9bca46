"""A picture file is upright, as it is, or unreadable, and the caller can tell which
(standards H9, J14, J15; spec S8; ticket 18). Photos are made with Pillow; the
Machine is the real YM-7001A of the Client's export (tests/real_export.py)."""

import dataclasses
import http.client
import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from PIL import Image

from spm_report import render_layout
from spm_report.config import load_report
from spm_report.model import Machine
from spm_report.picture_read import (
    PictureUnreadable,
    picture_for_report,
    upright_picture,
)
from spm_report.render_word import (
    build,
    save_picture,
)
from tests.real_export import DATABASE, MACHINE
from tests.test_roundtrip import RoundTrip


def sideways(path, fmt="JPEG", orientation=6, size=(40, 30)):
    im = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = orientation
    im.save(path, fmt, exif=exif)
    return path


class UprightOrUnreadable(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_a_photo_that_is_upright_answers_nothing_to_do(self):
        Image.new("RGB", (40, 30)).save(self.dir / "plain.png")
        self.assertIsNone(upright_picture(self.dir / "plain.png"))

    def test_a_damaged_or_missing_file_is_an_error_not_nothing_to_do(self):
        (self.dir / "bad.png").write_bytes(b"not a picture")
        for name in ("bad.png", "missing.png"):
            with self.subTest(name), self.assertRaises(PictureUnreadable):
                upright_picture(self.dir / name)
            with self.subTest(name), self.assertRaises(PictureUnreadable):
                picture_for_report(self.dir / name)

    def test_the_bytes_and_their_kind_come_from_one_place(self):
        Image.new("RGB", (40, 30)).save(self.dir / "plain.png")
        got = picture_for_report(self.dir / "plain.png")
        self.assertEqual(got.data, (self.dir / "plain.png").read_bytes())
        self.assertEqual(got.media_type, "image/png")
        got = picture_for_report(sideways(self.dir / "p.jpg"))
        self.assertEqual(got.media_type, "image/jpeg")
        with Image.open(io.BytesIO(got.data)) as im:
            self.assertEqual(im.size, (30, 40))

    def test_a_turned_file_that_is_neither_jpeg_nor_png_says_png(self):
        got = picture_for_report(sideways(self.dir / "t.tif", "TIFF"))
        self.assertEqual(got.media_type, "image/png")
        with Image.open(io.BytesIO(got.data)) as im:
            self.assertEqual((im.format, im.size), ("PNG", (30, 40)))


class PictureRoute(RoundTrip):
    def get_picture(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request(
            "GET",
            f"/picture?m={MACHINE}&db={DATABASE}",
            headers={"Cookie": self.admin},
        )
        r = c.getresponse()
        out = (r.status, r.getheader("Content-Type"), r.read())
        c.close()
        return out

    def test_a_turned_tif_is_sent_as_the_png_it_became(self):
        tif = sideways(self.d / "src.tif", "TIFF")
        save_picture(
            self.d / "pics", DATABASE, MACHINE, ".tif", tif.read_bytes()
        )
        status, kind, body = self.get_picture()
        self.assertEqual((status, kind), (200, "image/png"))
        with Image.open(io.BytesIO(body)) as im:
            self.assertEqual((im.format, im.size), ("PNG", (30, 40)))

    def test_a_damaged_picture_is_no_picture(self):
        save_picture(
            self.d / "pics", DATABASE, MACHINE, ".png", b"not a picture"
        )
        self.assertEqual(self.get_picture()[0], 404)


class CommandLineWord(unittest.TestCase):
    """spm_report/cli.py builds Word through render_word.build (S8)."""

    def build(self, photo):
        d = Path(tempfile.mkdtemp())
        pics = d / "pics"
        pics.mkdir()
        photo(pics)
        cfg = dataclasses.replace(load_report(), picture_dir=pics)
        return build(Machine("1", MACHINE, "分配箱"), [], cfg, d / "r.docx")

    def test_a_photo_with_a_turn_flag_is_upright(self):
        out = self.build(lambda pics: sideways(pics / f"{MACHINE}.jpg"))
        with zipfile.ZipFile(out) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        cx, cy = (
            int(v)
            for v in re.search(
                r'<wp:extent cx="(\d+)" cy="(\d+)"', xml
            ).groups()
        )
        self.assertAlmostEqual(cx / cy, 30 / 40, places=2)

    def test_a_damaged_photo_gives_the_message_and_still_makes_the_file(self):
        out = self.build(
            lambda pics: (pics / f"{MACHINE}.png").write_bytes(b"not a picture")
        )
        text = "\n".join(p.text for p in Document(str(out)).paragraphs)
        cells = "".join(
            c.text
            for t in Document(str(out)).tables
            for r in t.rows
            for c in r.cells
        )
        self.assertIn(
            render_layout.picture_unreadable(f"{MACHINE}.png"), text + cells
        )


if __name__ == "__main__":
    unittest.main()
