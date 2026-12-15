import dataclasses
import datetime
import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf
from PIL import Image

from spm_report import render_report as rr
from spm_report import web
from spm_report.config import ReportConfig, load_report
from spm_report.model import Machine, Reading
from spm_report.render_pdf import build_pdf

PLACEHOLDER = "无法读取，请重新上传"


def sideways_photo(path, orientation=6, size=(40, 30)):
    im = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = orientation
    im.save(path, "JPEG", exif=exif)


def one_device():
    t = datetime.datetime(2026, 12, 1, 9, 0)
    return [
        (
            Machine("M1", "M1", "风机"),
            [Reading("01", "前", "速度 RMS", 1.0, "mm/sec", t)],
        )
    ]


class PhotoWithRotationFlag(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        sideways_photo(self.dir / "M1.jpg")
        self.cfg = dataclasses.replace(load_report(), picture_dir=self.dir)

    def test_preview_box_is_portrait(self):
        html = web._picture_box(
            Machine("1", "M1", "风机"),
            ReportConfig(picture_dir=self.dir),
            0,
            "db1",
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
            one_device(), self.cfg, self.dir / "r.pdf", items=["速度 RMS"]
        )
        info = pymupdf.open(str(out))[0].get_image_info()
        self.assertEqual(len(info), 1)
        x0, y0, x1, y1 = info[0]["bbox"]
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), 30 / 40, places=2)
        self.assertLess(info[0]["width"], info[0]["height"])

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
        from spm_report.render_word import upright_picture

        with Image.open(io.BytesIO(upright_picture(self.dir / "M1.jpg"))) as im:
            self.assertEqual(im.size, (30, 40))
            self.assertEqual(im.getexif().get(0x0112, 1), 1)
        Image.new("RGB", (40, 30)).save(self.dir / "plain.png")
        self.assertIsNone(upright_picture(self.dir / "plain.png"))
        self.assertIsNone(upright_picture(self.dir / "missing.png"))


class UnreadablePicture(unittest.TestCase):
    def test_pdf_is_still_made_with_the_word_placeholder(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "M1.png").write_bytes(b"not a picture")
            cfg = dataclasses.replace(load_report(), picture_dir=d)
            pdf = build_pdf(one_device(), cfg, d / "r.pdf", items=["速度 RMS"])
            text = pymupdf.open(str(pdf))[0].get_text()
            self.assertIn(f"［测点图 M1.png {PLACEHOLDER}］", text)
            docx = rr.build_report(one_device(), cfg, d / "r.docx")
            with zipfile.ZipFile(docx) as z:
                self.assertIn(
                    f"［测点图 M1.png {PLACEHOLDER}］",
                    z.read("word/document.xml").decode("utf-8"),
                )


if __name__ == "__main__":
    unittest.main()
