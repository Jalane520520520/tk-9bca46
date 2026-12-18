import datetime
import tempfile
import unittest
from pathlib import Path

from docx import Document

from spm_report import render_report as rr
from spm_report.config import load_report
from spm_report.model import Machine, Reading

LONG = "大雷" + "1324567890" * 6


def readings(n=1):
    t = datetime.datetime(2026, 8, 11, 14, 35)
    return [
        Reading(f"P-{i:02d}", "短名", "HDm", -18.7, "HDn", t) for i in range(n)
    ]


class TitleSizeTest(unittest.TestCase):
    def test_normal_title_stays_18(self):
        self.assertEqual(rr.title_size("旋转机械振动测量报告"), 18.0)

    def test_blank_title_stays_18(self):
        self.assertEqual(rr.title_size(""), 18.0)
        self.assertEqual(rr.title_size("   "), 18.0)

    def test_long_title_shrinks_to_one_line(self):
        pt = rr.title_size(LONG)
        self.assertLess(pt, 18.0)
        self.assertEqual(
            len(rr.wrap_text(LONG, rr.TITLE_FIT_W + rr.CELL_PAD, pt)), 1
        )

    def test_extreme_title_stops_at_floor(self):
        self.assertEqual(rr.title_size("大" * 300), rr.TITLE_MIN_PT)


class PreviewAndWordTest(unittest.TestCase):
    def setUp(self):
        from spm_report import ui_settings, web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = ui_settings.PATH
        ui_settings.PATH = Path(self.tmp.name) / "ui.json"
        self.addCleanup(setattr, ui_settings, "PATH", old)
        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        self.web = web
        self.form = {
            "db": ["BONM"],
            "machine": ["YM-7001"],
            "item": ["HDm"],
            "period": ["latest"],
        }

    def test_preview_uses_the_smaller_size(self):
        short = self.web.preview_data(
            dict(self.form, title=["旋转机械振动测量报告"])
        )["html"]
        self.assertIn("class=ttl style='font-size:18pt'", short)
        long_html = self.web.preview_data(dict(self.form, title=[LONG]))["html"]
        self.assertIn(
            f"class=ttl style='font-size:{rr.title_size(LONG):g}pt'", long_html
        )
        self.assertIn(LONG, long_html)

    def test_word_uses_the_same_size(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.docx"
            rr.build_report(
                [(Machine("M1", "M1", "设备"), readings())],
                load_report(),
                out,
                items=["HDm"],
                title=LONG,
            )
            run = Document(str(out)).paragraphs[0].runs[0]
            self.assertEqual(run.font.size.pt, rr.title_size(LONG))


if __name__ == "__main__":
    unittest.main()
