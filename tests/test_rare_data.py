import tempfile
import unittest
from pathlib import Path

import docx

from spm_report import render_report as rr
from spm_report import ui_settings
from spm_report.config import ReportConfig
from spm_report.printable import printable, printed_config
from spm_report.render_layout import info_text
from spm_report.rounding import TooLargeToRound
from tests.real_export import (
    DATABASE,
    MACHINE,
    POINT,
    one_value_changed,
    real_machine,
    real_source,
)
from tests.report_support import rd
from tests.rows_per_point_support import add_point, source

SPEED_LIMITS = {"速度 RMS": {"预警": 4.5, "停机": 7.2}}


def real_word_report(folder: str, source, machine, options) -> str:
    out = rr.build_report(
        [(machine, source.readings(DATABASE, machine))],
        ReportConfig(picture_dir=Path(folder)),
        Path(folder) / "r.docx",
        options,
    )
    return word_text(out)


def word_rows(path: Path) -> list:
    doc = docx.Document(str(path))
    return [
        [cell.text for cell in row.cells]
        for table in doc.tables
        for row in table.rows
    ]


def word_text(path: Path) -> str:
    doc = docx.Document(str(path))
    cells = [cell for row in word_rows(path) for cell in row]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


class ValueTooLargeToRound(unittest.TestCase):
    def test_a_value_too_large_or_not_a_number_cannot_be_rounded(self):
        for value in (1e26, 1e30, -1e30, 1.7e308, float("inf"), float("nan")):
            with self.subTest(value=value):
                with self.assertRaises(TooLargeToRound):
                    rr.fmt2(value)

    def test_the_largest_value_that_still_rounds_prints_as_a_number(self):
        self.assertEqual(rr.fmt2(1e25), "10000000000000000000000000.00")

    def test_the_largest_limit_a_person_can_type_prints_on_the_limit_line(self):
        largest = ui_settings.parse_number("9" * 25)
        self.assertEqual(
            rr.limit_lines({"速度 RMS": {"停机": largest}}, 2),
            ["速度 RMS（mm/sec）：停机 10000000000000000000000000.00"],
        )

    def test_its_row_shows_three_dots_and_raises_no_alarm(self):
        rows = rr.table_rows(
            [rd("P1", "速度 RMS", 1e30)], ["速度 RMS"], thresholds=SPEED_LIMITS
        )
        self.assertEqual(
            rows,
            [["P1", "P1名", "速度 RMS", "mm/sec", "...", "2026-08-11 14:35"]],
        )

    def test_it_is_three_dots_at_one_decimal_too(self):
        rows = rr.table_rows(
            [rd("P1", "速度 RMS", 5e26)],
            ["速度 RMS"],
            1,
            thresholds=SPEED_LIMITS,
        )
        self.assertEqual(rows[0][4], "...")

    def test_the_word_report_is_still_made_with_three_dots_in_its_row(self):
        with tempfile.TemporaryDirectory() as folder:
            src = one_value_changed(
                real_source(Path(folder)), MACHINE, POINT, "速度 RMS", 1e30
            )
            out = rr.build_report(
                [(real_machine(), src.readings(DATABASE, real_machine()))],
                ReportConfig(picture_dir=Path(folder)),
                Path(folder) / "r.docx",
                rr.ReportOptions(items=["速度 RMS"]),
            )
            rows = [row for row in word_rows(out) if row[0] == POINT]
        self.assertEqual(
            [row[2:5] for row in rows], [["速度 RMS", "mm/sec", "..."]]
        )


class ControlCharacterInAName(unittest.TestCase):
    def test_characters_xml_forbids_are_dropped_and_tab_and_newline_stay(self):
        self.assertEqual(
            printable("a\x00b\x01c\x07d\x1fe\tf\ng\rh"), "abcde\tf\ng\rh"
        )

    def test_point_name_unit_and_value_name_are_printable_in_the_rows(self):
        rows = rr.table_rows(
            [rd("P\x011", "温度\x07", 30.0, unit="°C\x02", name="电机\x01端")],
            ["温度\x07"],
        )
        self.assertEqual(rows[0][:5], ["P1", "电机端", "温度", "°C", "30.00"])

    def test_machine_name_title_and_limit_lines_are_printable(self):
        machine = real_machine(no="A\x01-1", name="泵\x07")
        self.assertEqual(info_text(machine), "设备编号：A-1　　设备名称：泵")
        cfg = printed_config(ReportConfig(limits=["限\x01值"]), "报\x07告")
        self.assertEqual((cfg.title, cfg.limits), ("报告", ["限值"]))
        self.assertEqual(
            printed_config(ReportConfig(title="标\x01题"), None).title, "标题"
        )

    def test_the_word_report_is_made_with_the_names_cleaned(self):
        with tempfile.TemporaryDirectory() as folder:
            src = real_source(
                Path(folder),
                edit=lambda name, text: text.replace(
                    "齿轮箱输入轴（MP：B1）", "齿轮箱\x07输入轴（MP：B1）"
                ),
            )
            text = real_word_report(
                folder,
                src,
                real_machine(name="分配\x01箱"),
                rr.ReportOptions(items=["速度 RMS"], title="报\x01告"),
            )
        for shown in ("报告", "设备名称：分配箱", "齿轮箱输入轴（MP：B1）"):
            with self.subTest(shown=shown):
                self.assertIn(shown, text)


class OneValueNameWithTwoUnits(unittest.TestCase):
    def test_each_point_prints_its_own_unit(self):
        rows = rr.table_rows(
            [
                rd("P1", "轴承温度", 60.0, unit="°C"),
                rd("P2", "轴承温度", 140.0, unit="°F"),
            ],
            ["轴承温度"],
        )
        self.assertEqual(
            [(r[0], r[3], r[4]) for r in rows],
            [("P1", "°C", "60.00"), ("P2", "°F", "140.00")],
        )


class RepeatedPointNumbers(unittest.TestCase):
    def test_two_points_with_one_number_still_print_as_one_point_under_the_first_name(
        self,
    ):
        rows = rr.table_rows(
            [
                rd("P1", "速度 RMS", 2.0, name="电机端"),
                rd("P1", "HDm", 30.0, name="泵端"),
            ],
            ["HDm", "速度 RMS"],
        )
        self.assertEqual(
            [r[:5] for r in rows],
            [
                ["P1", "电机端", "HDm", "HDn", "30.00"],
                ["", "", "速度 RMS", "mm/sec", "2.00"],
            ],
        )

    def test_a_point_without_a_number_in_the_database_prints_a_blank_number(
        self,
    ):
        src = source(site={}, temperature=None)
        add_point(src, 6, "   A-0001", None)
        readings = src.readings("SITEDB", src.list_machines("SITEDB")[0])
        self.assertEqual(
            [(r.point_no, r.point_name) for r in readings], [("", "轴承座")]
        )
