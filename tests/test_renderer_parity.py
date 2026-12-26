"""Word, PDF and the preview agree (ticket 53, standards row 9.1).

Each case goes through what the Operator uses: the preview
(`preview_data`) and the Generate button (`make_report`), then reads
the PDF with pypdfium2, which is pinned in uv.lock, so this file runs in the
suite. PR 10 (ticket 17) and PR 11 (ticket 18) wrote the first versions of
these checks with pymupdf (test_long_text_layout.py, test_photo_orientation.py); they
now read the PDF with pypdfium2 too and run in the suite.

Data: the Client's real export (tests/real_export.py), cut to the first n real points;
a long title, Machine name or point name changes only that name.
"""

import csv
import dataclasses
import html
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import pypdfium2 as pdfium
from docx import Document
from PIL import ImageOps

from spm_report import (
    config,
    page_plan,
    ui_settings,
    web_form,
    web_preview,
    web_state,
)
from spm_report.config import Settings, load_report
from spm_report.measurement_catalog import alarm_items
from spm_report.page_plan import WARN
from spm_report.render_word import picture_folder
from tests import real_export
from tests.real_export import DATABASE, MACHINE
from tests.web_support import make_report, preview_data

CM = 72 / 2.54
LEFT, RIGHT, TOP = 1.7 * CM, 19.3 * CM, 0.8 * CM
SHORT_TITLE = "旋转机械振动测量报告"
LONG_TITLE = "华北某某钢铁集团有限公司第二炼钢厂连铸车间二号生产线旋转机械设备振动测量与状态监测月度分析报告"
LONG_MACHINE = "第二炼钢厂连铸车间二号生产线结晶器液压振动台主驱动电机与减速箱联轴器总成（备用）"
WRAPPING_POINT = (
    "二号生产线结晶器液压振动台主驱动电机联轴器端水平方向测点（大修后新增）"
)
DAMAGED = f"［测点图 {MACHINE}.png 无法读取，请重新上传］"
LABELS = [i.label for i in alarm_items()]


def machine_with(points, point_name=None, machine_name=None):
    """The real export with YM-7001A cut to its first `points` real points; a long name
    replaces only the point or Machine name under test."""

    def edit(name, text):
        if name == "设备表.csv" and machine_name:
            return text.replace("分配箱", machine_name)
        if name != "测点表.csv":
            return text
        rows = list(csv.reader(io.StringIO(text)))
        mine = [r for r in rows[1:] if r[2].strip() == MACHINE][:points]
        others = [r for r in rows[1:] if r[2].strip() != MACHINE]
        for r in mine:
            r[3] = point_name or r[3]
        out = io.StringIO()
        csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n").writerows(
            [rows[0], *others, *mine]
        )
        return out.getvalue()

    return real_export.real_source(tempfile.mkdtemp(), edit)


def form(title=SHORT_TITLE, limits="{}", machines=(MACHINE,), items=1):
    return {
        "db": [DATABASE],
        "machine": list(machines),
        "item": LABELS[:items],
        "period": ["latest"],
        "th_all": ['{"": %s}' % limits],
        "title": [title],
    }


def ink_box(pdf_path, page=0):
    """Left, top, right, bottom of everything printed on a page, in points."""
    bitmap = pdfium.PdfDocument(str(pdf_path))[page].render(scale=1)
    dark = ImageOps.invert(bitmap.to_pil().convert("L")).point(
        lambda v: 255 if v > 55 else 0
    )
    return dark.getbbox()


def pdf_text(pdf_path):
    doc = pdfium.PdfDocument(str(pdf_path))
    return "".join(
        doc[i].get_textpage().get_text_range() for i in range(len(doc))
    )


class Parity(unittest.TestCase):
    USER = ("admin", "admin")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.pictures = self.dir / "pictures"
        cfg = dataclasses.replace(load_report(), picture_dir=self.pictures)
        patches = [
            mock.patch.object(ui_settings, "PATH", self.dir / "ui.json"),
            mock.patch.object(config, "load_report", lambda *a: cfg),
            mock.patch.object(web_state, "is_trial", lambda user: False),
            mock.patch.dict(
                web_state.STATE,
                {
                    "settings": Settings(
                        databases=[DATABASE], output_dir=self.dir
                    )
                },
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.n = 0

    def report(self, src, f, fmt="pdf"):
        """Preview and the generated file for the same form."""
        self.n += 1
        with mock.patch.dict(web_state.STATE, {"source": src}):
            preview = preview_data(f)
            got, problem = make_report(
                self.USER,
                dict(
                    f, fmt=[fmt], outdir=[str(self.dir)], fname=[f"r{self.n}"]
                ),
            )
        self.assertEqual(problem, "")
        return preview, got[0]


class PageCount(Parity):
    def pages(self, src, f):
        preview, pdf = self.report(src, f)
        return preview["total"], len(pdfium.PdfDocument(str(pdf)))

    def unequal(self, label, src, title, n):
        out = []
        for k in (1, 2, 4, 8):
            shown, printed = self.pages(src, form(title, items=k))
            if shown != printed:
                out.append((label, n, k, shown, printed))
        return out

    def test_short_and_long_reports_from_1_to_105_rows(self):
        """The first n of YM-7001A's 14 real points, with 1, 2, 4 or all 8 items."""
        bad = []
        for label, point, machine, title in [
            ("short", None, None, SHORT_TITLE),
            ("long", WRAPPING_POINT, LONG_MACHINE, LONG_TITLE),
        ]:
            for n in range(1, 15):
                bad += self.unequal(
                    label, machine_with(n, point, machine), title, n
                )
        self.assertEqual(
            bad, [], "(case, points, items, preview pages, PDF pages)"
        )

    def test_report_with_alarm_values_and_warning_marks(self):
        src = machine_with(14)
        f = form(
            limits='{"HDm": {"预警": 9}}', items=8
        )  # real HDm: 1.8 to 15.5
        shown, printed = self.pages(src, f)
        self.assertIn(WARN, self.report(src, f)[0]["html"])
        self.assertEqual(shown, printed)
        self.assertGreater(printed, 1)

    def test_two_machines(self):
        src = machine_with(14)
        shown, printed = self.pages(
            src, form(machines=("YM-7001", MACHINE), items=8)
        )
        self.assertEqual(shown, printed)


class TitleInsideTheMargin(Parity):
    def assert_inside(self, title):
        _, pdf = self.report(machine_with(1), form(title))
        x0, y0, x1, _ = ink_box(pdf)
        self.assertGreaterEqual(x0, LEFT, title)
        self.assertLessEqual(x1, RIGHT, title)
        self.assertGreaterEqual(y0, TOP, title)

    def test_ordinary_title(self):
        self.assert_inside(SHORT_TITLE)

    def test_long_chinese_title(self):
        self.assert_inside(LONG_TITLE)

    def test_long_title_without_spaces_in_latin_letters(self):
        self.assert_inside("CONDMASTER-VIBRATION-REPORT-" * 4)

    def test_title_longer_than_the_smallest_size_fits(self):
        self.assert_inside("大" * 150)


class DamagedPicture(Parity):
    def setUp(self):
        super().setUp()
        folder = picture_folder(self.pictures, DATABASE)
        folder.mkdir(parents=True)
        (folder / f"{MACHINE}.png").write_bytes(b"not a picture")

    def test_pdf_gives_the_word_message(self):
        _, pdf = self.report(machine_with(3), form())
        self.assertIn(DAMAGED, pdf_text(pdf))

    def test_word_gives_the_message(self):
        _, docx = self.report(machine_with(3), form(), fmt="docx")
        with zipfile.ZipFile(docx) as z:
            self.assertIn(DAMAGED, z.read("word/document.xml").decode("utf-8"))

    def test_preview_gives_the_word_message(self):
        preview, _ = self.report(machine_with(3), form())
        self.assertIn(DAMAGED, html.unescape(preview["html"]))


if __name__ == "__main__":
    unittest.main()


class OnePlanForEveryDrawing(Parity):
    """Word, the PDF, the preview and the page estimate all draw the one Report page
    plan, on the Client's recorded real export (ticket 71)."""

    def test_pages_alarm_lines_and_warning_marks_agree(self):
        src = real_export.real_source(tempfile.mkdtemp())
        # An HDm Alarm value under every Reading: every row gets a Warning mark.
        f = form(limits='{"HDm": {"预警": -1000, "停机": -999}}')
        with mock.patch.dict(web_state.STATE, {"source": src}):
            request = web_form.read_request(f)
            sel, problem = web_form.select(request)
            self.assertEqual(problem, "")
            plans = page_plan.plan_report(sel, config.load_report())
            estimate = web_form.estimate_text(request)["total"]
        preview, pdf = self.report(src, f, "pdf")
        _, docx = self.report(src, f, "docx")

        pages = sum(p.page_count for p in plans)
        self.assertEqual(
            [estimate, preview["total"], len(pdfium.PdfDocument(str(pdf)))],
            [pages] * 3,
        )
        lines = [line for p in plans for line in p.alarm_lines]
        marks = sum(
            cell.count(WARN) for p in plans for r in p.rows for cell in r
        )
        self.assertTrue(lines and marks, "the case must have both")
        doc = Document(str(docx))
        word = "".join(doc.element.body.itertext())
        word_cells = [
            c.text for t in doc.tables[1:] for r in t.rows[1:] for c in r.cells
        ]
        printed = pdf_text(pdf)
        shown = html.unescape(preview["html"])
        for line in lines:
            self.assertIn(line, word)
            self.assertIn(line, printed)
            self.assertIn(line, shown)
        self.assertEqual(sum(c.count(WARN) for c in word_cells), marks)
        self.assertEqual(preview["html"].count(web_preview.WARN_HTML), marks)
