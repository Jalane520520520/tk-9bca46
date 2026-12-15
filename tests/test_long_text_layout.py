import datetime
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf
from docx import Document

from spm_report import render_report as rr
from spm_report.config import load_report
from spm_report.model import Machine, Reading
from spm_report.render_pdf import build_pdf

TITLE = "华北某某钢铁集团有限公司第二炼钢厂连铸车间二号生产线旋转机械设备振动测量与状态监测月度分析报告"
MACHINE = "第二炼钢厂连铸车间二号生产线结晶器液压振动台主驱动电机与减速箱联轴器总成（备用）二〇二六年大修后"
WRAPPING = (
    "二号生产线结晶器液压振动台主驱动电机联轴器端水平方向测点（大修后新增）"
)
LEFT, RIGHT = 1.7 * 72 / 2.54, 19.3 * 72 / 2.54


def readings(n=1, name="前轴承"):
    t = datetime.datetime(2026, 12, 1, 9, 0)
    return [
        Reading(f"{i:02d}", name, "速度 RMS", 1.0, "mm/sec", t)
        for i in range(n)
    ]


def ink_span(pdf, page=0):
    pm = pymupdf.open(str(pdf))[page].get_pixmap(
        dpi=72, colorspace=pymupdf.csGRAY
    )
    w, h, s = pm.width, pm.height, pm.samples
    xs = [x for x in range(w) if any(s[y * w + x] < 200 for y in range(h))]
    return xs[0], xs[-1] + 1


class PdfTextStaysInsidePage(unittest.TestCase):
    def make(self, machine_name, title):
        with tempfile.TemporaryDirectory() as d:
            out = build_pdf(
                [(Machine("M1", "M1", machine_name), readings())],
                load_report(),
                Path(d) / "r.pdf",
                items=["速度 RMS"],
                title=title,
            )
            return ink_span(out)

    def test_ordinary_report_is_inside(self):
        x0, x1 = self.make("风机", "旋转机械振动测量报告")
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)

    def test_long_title_is_inside(self):
        x0, x1 = self.make("风机", TITLE)
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)

    def test_long_machine_name_is_inside(self):
        x0, x1 = self.make(MACHINE, "旋转机械振动测量报告")
        self.assertGreaterEqual(x0, LEFT - 1)
        self.assertLessEqual(x1, RIGHT + 1)


class InfoLine(unittest.TestCase):
    def test_normal_line_keeps_the_size(self):
        self.assertEqual(
            rr.info_lines(rr.info_text(Machine("M1", "A-0001", "二号风机")))[0],
            10.5,
        )

    def test_long_line_shrinks_then_wraps(self):
        size, lines = rr.info_lines(rr.info_text(Machine("M1", "M1", MACHINE)))
        self.assertLess(size, 10.5)
        self.assertGreaterEqual(size, rr.INFO_MIN_PT)
        self.assertEqual(
            "".join(lines), rr.info_text(Machine("M1", "M1", MACHINE))
        )

    def test_word_uses_the_same_size(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.docx"
            rr.build_report(
                [(Machine("M1", "M1", MACHINE), readings())],
                load_report(),
                out,
                items=["速度 RMS"],
            )
            run = Document(str(out)).paragraphs[1].runs[0]
            self.assertEqual(
                run.font.size.pt,
                rr.info_lines(rr.info_text(Machine("M1", "M1", MACHINE)))[0],
            )


class WordSignaturePageMatchesPdf(unittest.TestCase):
    def test_page_counts_agree_from_1_to_60_rows(self):
        bad = []
        with tempfile.TemporaryDirectory() as d:  # noqa: PLR1702
            for label, name in (("short", "前轴承"), ("wrapping", WRAPPING)):
                for n in range(1, 61):
                    devices = [(Machine("M1", "M1", "风机"), readings(n, name))]
                    docx = rr.build_report(
                        devices,
                        load_report(),
                        Path(d) / "r.docx",
                        items=["速度 RMS"],
                    )
                    xml = (
                        zipfile.ZipFile(docx).read("word/document.xml").decode()
                    )
                    forced = bool(
                        re.search(r"<w:pageBreakBefore/><w:framePr", xml)
                    )
                    rows = rr.table_rows(devices[0][1], ["速度 RMS"])
                    counts, alone = rr.paginate_device(
                        len(rows),
                        len(load_report().limits),
                        True,
                        heights=rr.row_heights(rows),
                    )
                    pdf = len(
                        pymupdf.open(
                            str(
                                build_pdf(
                                    devices,
                                    load_report(),
                                    Path(d) / "r.pdf",
                                    items=["速度 RMS"],
                                )
                            )
                        )
                    )
                    if not (forced == alone and len(counts) + forced == pdf):
                        bad.append((label, n, forced, alone, pdf))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
