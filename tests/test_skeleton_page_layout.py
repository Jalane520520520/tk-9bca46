import tempfile
import unittest
from pathlib import Path

from spm_report.render_report import ReportOptions


class PageEstimateTest(unittest.TestCase):
    def test_matches_word_measurements(self):
        from spm_report.render_report import estimate_device_pages

        measured = [
            (150, 0, 3),
            (150, 2, 3),
            (30, 1, 1),
            (24, 0, 1),
            (42, 1, 2),
            (48, 1, 2),
            (10, 1, 1),
            (37, 0, 1),
            (38, 0, 2),
            (36, 1, 1),
            (37, 1, 2),
            (29, 2, 1),
            (30, 2, 2),
        ]
        for n, limits, pages in measured:
            self.assertEqual(
                estimate_device_pages(n, limits, last=True), pages, (n, limits)
            )
        self.assertEqual(estimate_device_pages(38, 0), 1)
        self.assertEqual(estimate_device_pages(0, 0, last=True), 1)

    def test_real_reports_match_word(self):
        import dataclasses
        import datetime as dt

        from spm_report.config import load_report
        from spm_report.render_report import (
            DEFAULT_ITEMS,
            ITEMS,
            estimate_report_pages,
        )
        from spm_report.report_request import Period
        from spm_report.sources.csvdump import CsvSource
        from spm_report.web_form import in_period

        s = CsvSource()
        ms = {m.no: m for m in s.list_machines("BONM")}
        cfg = dataclasses.replace(
            load_report(), picture_dir=Path("/nonexistent")
        )
        every_item = [lb for lb, _ in ITEMS]
        th1 = {"速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2}}
        th2 = dict(th1, HDm={"正常": -30, "预警": -25, "停机": -20})
        three = ["YM-7001", "YM-7001A", "PG-7006"]

        def total(nos, items, period, th):
            devs = [
                (
                    ms[n],
                    in_period(
                        s.readings("BONM", ms[n]),
                        Period(*(period or (None, None))),
                    ),
                )
                for n in nos
            ]
            return sum(
                n
                for _, n in estimate_report_pages(
                    devs,
                    cfg,
                    options=ReportOptions(
                        items=items,
                        decimals=2,
                        thresholds=th,
                        shows_every_reading=period is not None,
                    ),
                )
            )

        self.assertEqual(total(three, DEFAULT_ITEMS, None, th1), 4)
        self.assertEqual(total(["YM-7001"], every_item, None, th1), 2)
        self.assertEqual(total(three, every_item, None, th2), 7)
        self.assertEqual(
            total(
                three,
                every_item,
                (dt.date(2000, 1, 1), dt.date(2026, 12, 31)),
                th1,
            ),
            7,
        )

    def test_window_shows_estimate_and_warning(self):
        from spm_report import render_layout, web_form, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        form = {
            "db": ["BONM"],
            "machine": ["YM-7001", "YM-7001A", "PG-7006"],
            "item": ["HDm", "HDc", "速度 RMS", "HDrp"],
        }
        got = web_form.estimate_text(form)
        self.assertEqual(got["total"], 4)
        self.assertIn("预计 4 页", got["text"])
        self.assertIn("YM-7001A 2 页", got["text"])
        self.assertFalse(got["warn"])
        self.assertEqual(
            web_form.estimate_text({"db": ["BONM"]})["text"],
            "预计页数：请至少选择一台设备和一个测量值",
        )
        old = render_layout.PAGE_WARN
        try:
            render_layout.PAGE_WARN = 2
            got = web_form.estimate_text(form)
            self.assertTrue(got["warn"])
            self.assertIn("超过 2 页", got["text"])
        finally:
            render_layout.PAGE_WARN = old


class EndBlockAtBottomTest(unittest.TestCase):
    def test_end_lines_are_a_bottom_frame_once(self):
        from docx import Document
        from docx.oxml.ns import qn

        from spm_report import render_report
        from spm_report.config import load_report
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        ms = [
            m
            for m in s.list_machines("BONM")
            if m.no in ("YM-7001", "YM-7001A", "PG-7006")
        ]
        with tempfile.TemporaryDirectory() as d:
            out = render_report.build_report(
                [(m, s.readings("BONM", m)) for m in ms],
                load_report(),
                Path(d) / "r.docx",
            )
            doc = Document(str(out))
            ends = [
                p
                for p in doc.paragraphs
                if "签字及日期" in p.text or "工　　况" in p.text
            ]
            self.assertEqual(len(ends), 3)
            self.assertEqual(
                [p.text for p in doc.paragraphs[-3:]], [p.text for p in ends]
            )
            for p in ends:
                fr = p._p.pPr.find(qn("w:framePr"))
                self.assertIsNotNone(fr)
                self.assertEqual(
                    (fr.get(qn("w:vAnchor")), fr.get(qn("w:yAlign"))),
                    ("margin", "bottom"),
                )

    def test_full_last_page_moves_block_to_next_page_bottom(self):
        from spm_report import render_layout, web_preview

        counts, alone = render_layout.paginate_device(38, 1, last=True)
        self.assertEqual((counts, alone), ([38], True))
        self.assertEqual(
            render_layout.paginate_device(36, 1, last=True), ([36], False)
        )
        self.assertAlmostEqual(
            web_preview.END_TOP + 0.76 * 2 + 0.37, 27.84, places=1
        )


class WarnTriangleTest(unittest.TestCase):
    def test_mark_only_when_value_reaches_the_entered_limit(self):
        from docx import Document

        from spm_report import render_report as rr
        from spm_report.config import load_report
        from spm_report.sources.csvdump import CsvSource

        self.assertTrue(
            rr.over_limit(
                "速度 RMS", 4.5, {"速度 RMS": {"预警": 4.5, "停机": 7.2}}
            )
        )
        self.assertFalse(
            rr.over_limit(
                "速度 RMS", 4.49, {"速度 RMS": {"预警": 4.5, "停机": 7.2}}
            )
        )
        self.assertTrue(rr.over_limit("HDm", -18.7, {"HDm": {"停机": -20}}))
        self.assertFalse(rr.over_limit("HDm", 99, {"HDm": {"正常": 1}}))
        self.assertFalse(rr.over_limit("HDm", 99, {}))
        self.assertFalse(rr.over_limit("HDm", None, {"HDm": {"预警": 1}}))
        s = CsvSource()
        m = next(x for x in s.list_machines("BONM") if x.no == "PG-7006")
        rd = s.readings("BONM", m)
        th = {"速度 RMS": {"预警": 0.03}}
        plain = rr.table_rows(rd, ["HDm", "速度 RMS"])
        marked = rr.table_rows(rd, ["HDm", "速度 RMS"], thresholds=th)
        self.assertFalse(any(rr.WARN in r[4] for r in plain))
        data, tail = marked[: len(plain)], marked[len(plain) :]
        got = sorted(r[4] for r in data if rr.WARN in r[4])
        self.assertEqual(got, ["0.03 " + rr.WARN, "0.04 " + rr.WARN])
        self.assertFalse(any(rr.WARN in r[4] for r in data if r[2] == "HDm"))
        self.assertEqual(tail[0], [""] * 6)
        self.assertEqual(tail[1][:2], ["报警统计", "共 2 项"])
        self.assertEqual(
            [(r[0], r[2], r[4]) for r in tail[2:]],
            [
                ("PG-7006-02", "速度 RMS", "0.03 " + rr.WARN),
                ("PG-7006-03", "速度 RMS", "0.04 " + rr.WARN),
            ],
        )
        self.assertTrue(
            all(r[3] == "mm/sec" and r[5] == "故障" for r in tail[2:])
        )
        self.assertTrue(all(r[1] for r in tail[2:]))
        every = rr.table_rows(
            rd + rd, ["速度 RMS"], shows_every_reading=True, thresholds=th
        )
        listed = [(r[0], r[2]) for r in every if r[5] == "故障"]
        self.assertEqual(len(listed), len(set(listed)))
        self.assertGreater(
            sum(1 for r in every if rr.WARN in r[4]) - len(listed), len(listed)
        )
        with tempfile.TemporaryDirectory() as d:
            out = rr.build_report(
                [(m, rd)],
                load_report(),
                Path(d) / "r.docx",
                options=ReportOptions(items=["HDm", "速度 RMS"], thresholds=th),
            )
            runs = [
                r
                for t in Document(str(out)).tables
                for row in t.rows
                for c in row.cells
                for p in c.paragraphs
                for r in p.runs
                if rr.WARN in r.text
            ]
            self.assertEqual(len(runs), 4)
            self.assertTrue(
                all(r.font.color.rgb == rr.WARN_COLOR for r in runs)
            )

    def test_preview_shows_yellow_mark(self):
        from spm_report import web_preview, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source
        from tests.web_support import preview_data

        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        form = {
            "db": ["BONM"],
            "machine": ["PG-7006"],
            "item": ["速度 RMS"],
            "period": ["latest"],
            "title": ["x"],
            "th|速度 RMS|预警": ["0.03"],
        }
        html_ = preview_data(form)["html"]
        self.assertEqual(html_.count(web_preview.WARN_HTML), 4)
        self.assertIn("报警统计", html_)
        self.assertEqual(
            preview_data(dict(form, **{"th|速度 RMS|预警": [""]}))[
                "html"
            ].count(web_preview.WARN_HTML),
            0,
        )


class PictureOnFirstPageOnlyTest(unittest.TestCase):
    def test_box_on_each_device_first_page(self):
        from docx import Document

        from spm_report import (
            render_layout,
            web_state,
        )
        from spm_report import render_report as rr
        from spm_report.config import load_report, load_settings
        from spm_report.sources import make_source
        from spm_report.sources.csvdump import CsvSource
        from tests.web_support import preview_data

        s = CsvSource()
        ms = [
            m
            for m in s.list_machines("BONM")
            if m.no in ("YM-7001", "YM-7001A", "PG-7006")
        ]
        with tempfile.TemporaryDirectory() as d:
            out = rr.build_report(
                [(m, s.readings("BONM", m)) for m in ms],
                load_report(),
                Path(d) / "r.docx",
            )
            doc = Document(str(out))
            self.assertEqual(sum(len(t.columns) == 1 for t in doc.tables), 3)
            self.assertEqual(sum(len(t.columns) == 6 for t in doc.tables), 3)
        self.assertEqual(
            render_layout.paginate_device(56, 1, box=False)[0], [56]
        )
        self.assertEqual(
            render_layout.paginate_device(58, 1, box=False)[0], [57, 1]
        )
        self.assertEqual(render_layout.paginate_device(56, 1)[0], [43, 13])
        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        html_ = preview_data(
            {
                "db": ["BONM"],
                "machine": [m.no for m in ms],
                "item": list(rr.DEFAULT_ITEMS),
                "period": ["latest"],
            }
        )["html"]
        self.assertEqual(html_.count("<div class=box"), 3)
        self.assertEqual(html_.count("设备编号："), 3)


if __name__ == "__main__":
    unittest.main()
