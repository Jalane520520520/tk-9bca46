"""Long titles, Machine names and point names stay inside the page (PR 10, ticket 17).

Read with pypdfium2 (pinned), so the suite runs this file. Data: the Client's real export
(tests/real_export.py); a test changes only the name under test.
"""

import dataclasses
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
from docx import Document
from PIL import ImageOps

from spm_report import render_layout
from spm_report import render_report as rr
from spm_report.config import load_report
from spm_report.render_pdf import build_pdf
from spm_report.render_report import ReportOptions
from tests import real_export
from tests.real_export import DATABASE

TITLE = "华北某某钢铁集团有限公司第二炼钢厂连铸车间二号生产线旋转机械设备振动测量与状态监测月度分析报告"
MACHINE = "第二炼钢厂连铸车间二号生产线结晶器液压振动台主驱动电机与减速箱联轴器总成（备用）二〇二六年大修后"
WRAPPING = (
    "二号生产线结晶器液压振动台主驱动电机联轴器端水平方向测点（大修后新增）"
)
LEFT, RIGHT = 1.7 * 72 / 2.54, 19.3 * 72 / 2.54


def _real():
    src = real_export.real_source(tempfile.mkdtemp())
    machine = next(m for m in src.list_machines(DATABASE) if m.no == "YM-7001A")
    return machine, src.readings(DATABASE, machine)


REAL_MACHINE, REAL_READINGS = _real()
ITEMS = [label for label, _ in rr.ITEMS]


def machine(name=None):
    """The real Machine YM-7001A; name= changes only its name."""
    return dataclasses.replace(REAL_MACHINE, name=name or REAL_MACHINE.name)


def readings(n=None, name=None):
    """The first n real Readings of YM-7001A; name= changes only the point names."""
    rows = REAL_READINGS[:n] if n else REAL_READINGS[:1]
    return [
        dataclasses.replace(r, point_name=name or r.point_name) for r in rows
    ]


def ink_span(pdf, page=0):
    """First and last column with ink at 72 dpi (grey under 200)."""
    bitmap = pdfium.PdfDocument(str(pdf))[page].render(scale=1)
    dark = ImageOps.invert(bitmap.to_pil().convert("L")).point(
        lambda v: 255 if v > 55 else 0
    )
    x0, _, x1, _ = dark.getbbox()
    return x0, x1


class PdfTextStaysInsidePage(unittest.TestCase):
    def make(self, machine_name, title):
        with tempfile.TemporaryDirectory() as d:
            out = build_pdf(
                [(machine(machine_name), readings())],
                load_report(),
                Path(d) / "r.pdf",
                options=ReportOptions(items=ITEMS, title=title),
            )
            return ink_span(out)

    def test_ordinary_report_is_inside(self):
        x0, x1 = self.make(None, "旋转机械振动测量报告")
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)

    def test_long_title_is_inside(self):
        x0, x1 = self.make(None, TITLE)
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)

    def test_long_machine_name_is_inside(self):
        x0, x1 = self.make(MACHINE, "旋转机械振动测量报告")
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)


class InfoLine(unittest.TestCase):
    def test_normal_line_keeps_the_size(self):
        self.assertEqual(
            render_layout.info_lines(render_layout.info_text(machine()))[0],
            10.5,
        )

    def test_long_line_shrinks_then_wraps(self):
        size, lines = render_layout.info_lines(
            render_layout.info_text(machine(MACHINE))
        )
        self.assertLess(size, 10.5)
        self.assertGreaterEqual(size, render_layout.INFO_MIN_PT)
        self.assertEqual(
            "".join(lines), render_layout.info_text(machine(MACHINE))
        )

    def test_word_uses_the_same_size(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.docx"
            rr.build_report(
                [(machine(MACHINE), readings())],
                load_report(),
                out,
                options=ReportOptions(items=ITEMS),
            )
            run = Document(str(out)).paragraphs[1].runs[0]
            self.assertEqual(
                run.font.size.pt,
                render_layout.info_lines(
                    render_layout.info_text(machine(MACHINE))
                )[0],
            )


class WordSignaturePageMatchesPdf(unittest.TestCase):
    def test_page_counts_agree_on_the_real_readings(self):
        bad = []
        with tempfile.TemporaryDirectory() as d:
            for label, name in (("short", None), ("wrapping", WRAPPING)):
                for n in range(1, len(REAL_READINGS) + 1, 4):
                    devices = [(machine(), readings(n, name))]
                    docx = rr.build_report(
                        devices,
                        load_report(),
                        Path(d) / "r.docx",
                        options=ReportOptions(items=ITEMS),
                    )
                    xml = (
                        zipfile.ZipFile(docx).read("word/document.xml").decode()
                    )
                    forced = bool(
                        re.search(r"<w:pageBreakBefore/><w:framePr", xml)
                    )
                    rows = rr.table_rows(devices[0][1], ITEMS)
                    counts, alone = render_layout.paginate_device(
                        len(rows),
                        len(load_report().limits),
                        True,
                        heights=render_layout.row_heights(rows),
                    )
                    pdf = len(
                        pdfium.PdfDocument(
                            str(
                                build_pdf(
                                    devices,
                                    load_report(),
                                    Path(d) / "r.pdf",
                                    options=ReportOptions(items=ITEMS),
                                )
                            )
                        )
                    )
                    if not (forced == alone and len(counts) + forced == pdf):
                        bad.append((label, n, forced, alone, pdf))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
