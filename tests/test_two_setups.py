import datetime
import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pypdf
from docx import Document

from spm_report import decode, web_form, web_preview, web_state
from spm_report.config import load_report
from spm_report.render_layout import (
    ROW_SIZE,
    WIDTHS,
    line_tw,
    row_twips,
    wrap_text,
)
from spm_report.render_pdf import build_pdf
from spm_report.render_report import (
    WARN,
    ReportOptions,
    build_report,
    table_rows,
)
from tests.records import record
from tests.rows_per_point_support import form, source
from tests.web_support import preview_data

FAST, SLOW = "5000 Hz, 6400 线数,加速度", "1000 Hz, 1600 线数,速度"
LONG = (
    "一个很长很长的测量设置名称，长到一行放不下，要换好几行："
    + "ABCDEFGHIJ" * 4
)
DAY = datetime.datetime(2026, 6, 4, 22, 1)
SPEED = {
    "RPM": 1500,
    "位移Rms": 1,
    "速度Rms": 0,
    "加速度Rms": 1,
    "速度峰值": 1,
    "速度峰峰值": 1,
}
HD = {"RPM": 1500, "HDm": 35, "HDc": 7}


def add_reading(
    db,
    point,
    assignment,
    setup,
    minutes,
    rms,
    family=decode.VIBRATION,
    values=None,
    seconds=0,
):
    at = DAY + datetime.timedelta(minutes=minutes, seconds=seconds)
    db.execute(
        "INSERT INTO measva VALUES (?,?,?,?)",
        (
            point,
            assignment,
            at.isoformat(" "),
            record(
                family,
                setup,
                values or dict(SPEED, 速度Rms=rms),
                assignment,
                measured_at=at,
            ),
        ),
    )


def two_setup_source(slow=SLOW):
    src = source({}, temperature=None)
    db = src._conns["SITEDB"]
    for point, name in ((1, "点1"), (2, "点2")):
        db.execute(
            "INSERT INTO MPKT VALUES (?,?,?,?,?)",
            (point, f"A-0001-0{point}", "   A-0001", name, None),
        )
    for assignment, setup in ((3, FAST), (2, slow)):
        db.execute(
            "INSERT INTO MPKT_TECH VALUES (1,?,6,?)", (assignment, setup)
        )
    for minutes, fast, slow_value in (
        (0, 0.047, 0.088),
        (30, 0.050, 0.104),
        (60, 0.033, 0.086),
    ):
        add_reading(db, 1, 3, FAST, minutes, fast)
        add_reading(db, 1, 2, slow, minutes, slow_value, seconds=24)
    db.execute("INSERT INTO MPKT_TECH VALUES (2,2,6,?)", (slow,))
    add_reading(db, 2, 2, slow, 60, 0.086)
    return src


def screen_cells(page):
    cells = []
    for sheet in page.split("<div class=sheet")[1:]:
        for left, text in re.findall(
            r"<div class='' style='top:[\d.]+cm;left:([\d.]+)cm;[^']*'>(.*?)</div>",
            sheet,
        ):
            text = html.unescape(re.sub("<[^>]+>", "", text))
            if not text.startswith("设备编号"):
                cells.append((round(float(left), 3), text))
    return cells


class TwoSetupsTest(unittest.TestCase):
    def report(self, f, src):
        """Rows of the table, after checking that the page, the Word file and the PDF carry the same text."""
        with patch.dict(web_state.STATE, {"source": src}):
            picked, problem = web_form.selection(f)
            self.assertEqual(problem, "")
            page = preview_data(f)["html"]
        devices, items, decimals, every, th = (
            picked.devices,
            picked.items,
            picked.decimals,
            picked.shows_every_reading,
            picked.thresholds,
        )
        rows = table_rows(
            devices[0][1], items, decimals, every, th(devices[0][0].no)
        )
        with tempfile.TemporaryDirectory() as tmp:
            opts = ReportOptions(
                items=items,
                decimals=decimals,
                shows_every_reading=every,
                thresholds=th,
            )
            word = Document(
                str(
                    build_report(
                        devices, load_report(), Path(tmp) / "a.docx", opts
                    )
                )
            )
            self.assertEqual(
                [[c.text for c in r.cells] for r in word.tables[1].rows][1:],
                rows,
            )
            reader = pypdf.PdfReader(
                str(
                    build_pdf(devices, load_report(), Path(tmp) / "a.pdf", opts)
                )
            )
            pdf_text = "".join(
                "\n".join(p.extract_text() for p in reader.pages).split()
            )
        dense = len(rows) > 30
        wanted = [
            (round(web_preview._COL_X[j], 3), line)
            for row in rows
            for j, v in enumerate(row)
            if v
            for line in wrap_text(v, WIDTHS[j], ROW_SIZE[dense] - (j == 1))
        ]
        self.assertEqual(sorted(screen_cells(page)), sorted(wanted))
        for _, line in wanted:
            self.assertIn("".join(line.replace(WARN, "").split()), pdf_text)
        return rows

    def shown(self, rows):
        return [
            (r[0][-2:], r[2], r[4], r[5][-5:]) for r in rows if r[0] or r[2]
        ]

    def test_latest_value_of_each_setup_has_its_own_row_with_the_setup_name(
        self,
    ):
        rows = self.report(form(["速度 RMS"]), two_setup_source())
        self.assertEqual(
            self.shown(rows),
            [
                ("01", f"速度 RMS（{SLOW}）", "0.09", "23:01"),
                ("", f"速度 RMS（{FAST}）", "0.03", "23:01"),
                ("02", "速度 RMS", "0.09", "23:01"),
            ],
        )

    def test_every_reading_in_a_period_is_listed_under_its_setup(self):
        rows = self.report(
            form(["速度 RMS"], "2026/06/04", "2026/06/04"), two_setup_source()
        )
        self.assertEqual(
            [r[2:5] for r in rows[:6]],
            [
                [f"速度 RMS（{SLOW}）", "mm/sec", v]
                for v in ("0.09", "0.10", "0.09")
            ]
            + [
                [f"速度 RMS（{FAST}）", "mm/sec", v]
                for v in ("0.03", "0.05", "0.05")
            ],
        )
        self.assertEqual(rows[6][2], "速度 RMS")

    def test_limit_applies_to_each_setup_and_both_are_in_the_alarm_summary(
        self,
    ):
        rows = self.report(
            form(["速度 RMS"], limits='{"速度 RMS": {"预警": 0.05}}'),
            two_setup_source(),
        )
        self.assertEqual(
            [r[4] for r in rows[:3]], ["0.09 " + WARN, "0.03", "0.09 " + WARN]
        )
        self.assertEqual(
            [r[2] for r in rows if r[5] == "故障"],
            [f"速度 RMS（{SLOW}）", "速度 RMS"],
        )

    def test_values_that_each_come_from_one_setup_print_without_a_setup_name(
        self,
    ):
        src = two_setup_source()
        db = src._conns["SITEDB"]
        db.execute("INSERT INTO MPKT_TECH VALUES (2,1,6,'冲击脉冲')")
        add_reading(db, 2, 1, "冲击脉冲", 60, 0, decode.SHOCK, HD)
        rows = self.report(form(["HDm", "速度 RMS"]), src)
        self.assertEqual(
            self.shown(rows),
            [
                ("01", f"速度 RMS（{SLOW}）", "0.09", "23:01"),
                ("", f"速度 RMS（{FAST}）", "0.03", "23:01"),
                ("02", "HDm", "35.00", "23:01"),
                ("", "速度 RMS", "0.09", "23:01"),
            ],
        )

    def test_long_setup_name_wraps_inside_its_column_and_the_three_outputs_agree(
        self,
    ):
        rows = self.report(
            form(["速度 RMS"], "2026/06/04", "2026/06/04"),
            two_setup_source(LONG),
        )
        self.assertEqual(rows[0][2], f"速度 RMS（{LONG}）")
        self.assertGreater(
            len(wrap_text(rows[0][2], WIDTHS[2], ROW_SIZE[False])), 4
        )

    def test_row_is_tall_enough_for_every_wrapped_line_of_its_longest_cell(
        self,
    ):
        size = ROW_SIZE[False]
        for text in (
            f"速度 RMS（{LONG}）",
            f"速度 RMS（{SLOW}）",
            f"速度 RMS（{FAST}）",
        ):
            lines = len(wrap_text(text, WIDTHS[2], size))
            self.assertGreaterEqual(
                row_twips(["02", "测点2", text, "mm/sec", "0.09", "x"], False),
                lines * line_tw(size),
                text,
            )


if __name__ == "__main__":
    unittest.main()
