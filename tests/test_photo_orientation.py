"""A photo with an EXIF rotation flag prints upright; an unreadable one prints a message
(PR 11, ticket 18). Read with pypdfium2 (pinned), so the suite runs this file. Data: the
real Machine YM-7001A and its real Readings (tests/real_export.py).
"""

import dataclasses
import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

from spm_report import render_report as rr
from spm_report import web_preview
from spm_report.config import ReportConfig, load_report
from spm_report.render_pdf import build_pdf
from spm_report.render_report import ReportOptions
from tests import real_export
from tests.real_export import DATABASE, MACHINE

PLACEHOLDER = "无法读取，请重新上传"


def sideways_photo(path, orientation=6, size=(40, 30)):
    im = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = orientation
    im.save(path, "JPEG", exif=exif)


def one_device():
    src = real_export.real_source(tempfile.mkdtemp())
    machine = next(m for m in src.list_machines(DATABASE) if m.no == MACHINE)
    return [(machine, src.readings(DATABASE, machine))]


def pdf_images(pdf):
    """(left, bottom, right, top, pixel width, pixel height) of each picture on page 1."""
    page = pdfium.PdfDocument(str(pdf))[0]
    return [
        (*obj.get_bounds(), *obj.get_px_size())
        for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE])
    ]


class PhotoWithRotationFlag(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        sideways_photo(self.dir / f"{MACHINE}.jpg")
        self.cfg = dataclasses.replace(load_report(), picture_dir=self.dir)

    def test_preview_box_is_portrait(self):
        html = web_preview._picture_box(
            dataclasses.replace(one_device()[0][0], db="db1"),
            ReportConfig(picture_dir=self.dir),
        )
        w, h = (
            float(v)
            for v in re.search(
                r"width:([\d.]+)cm;height:([\d.]+)cm", html
            ).groups()
        )
        self.assertAlmostEqual(w / h, 30 / 40, places=2)

    def test_pdf_picture_is_portrait(self):
        out = build_pdf(
            one_device(),
            self.cfg,
            self.dir / "r.pdf",
            options=ReportOptions(items=["速度 RMS"]),
        )
        info = pdf_images(out)
        self.assertEqual(len(info), 1)
        x0, y0, x1, y1, width, height = info[0]
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), 30 / 40, places=2)
        self.assertLess(width, height)

    def test_word_picture_is_portrait(self):
        out = rr.build_report(one_device(), self.cfg, self.dir / "r.docx")
        with zipfile.ZipFile(out) as z:
            xml = z.read("word/document.xml").decode("utf-8")
            media = [n for n in z.namelist() if n.startswith("word/media/")]
            self.assertEqual(len(media), 1)
            with Image.open(io.BytesIO(z.read(media[0]))) as im:
                self.assertLess(im.width, im.height)
        cx, cy = (
            int(v)
            for v in re.search(
                r'<wp:extent cx="(\d+)" cy="(\d+)"', xml
            ).groups()
        )
        self.assertAlmostEqual(cx / cy, 30 / 40, places=2)

    def test_upright_copy_has_no_flag_and_normal_photos_are_left_alone(self):
        from spm_report.picture_read import PictureUnreadable, upright_picture

        with Image.open(
            io.BytesIO(upright_picture(self.dir / f"{MACHINE}.jpg"))
        ) as im:
            self.assertEqual(im.size, (30, 40))
            self.assertEqual(im.getexif().get(0x0112, 1), 1)
        Image.new("RGB", (40, 30)).save(self.dir / "plain.png")
        self.assertIsNone(upright_picture(self.dir / "plain.png"))
        with self.assertRaises(PictureUnreadable):
            upright_picture(self.dir / "missing.png")


class UnreadablePicture(unittest.TestCase):
    def test_pdf_is_still_made_with_the_word_placeholder(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / f"{MACHINE}.png").write_bytes(b"not a picture")
            cfg = dataclasses.replace(load_report(), picture_dir=d)
            pdf = build_pdf(
                one_device(),
                cfg,
                d / "r.pdf",
                options=ReportOptions(items=["速度 RMS"]),
            )
            text = (
                pdfium.PdfDocument(str(pdf))[0].get_textpage().get_text_range()
            )
            self.assertIn(f"［测点图 {MACHINE}.png {PLACEHOLDER}］", text)
            docx = rr.build_report(one_device(), cfg, d / "r.docx")
            with zipfile.ZipFile(docx) as z:
                self.assertIn(
                    f"［测点图 {MACHINE}.png {PLACEHOLDER}］",
                    z.read("word/document.xml").decode("utf-8"),
                )


if __name__ == "__main__":
    unittest.main()
