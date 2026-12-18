import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from spm_report import collect
from spm_report.config import ReportConfig, Settings
from spm_report.model import Reading
from spm_report.sources import csvdump, make_source
from spm_report.sources.csvdump import CsvSource
from spm_report.sources.mock import MockSource


class ReportTableRows(unittest.TestCase):
    def reading(
        self, tech="HDm", unit="HDn", value=-2, point="P-01", name="高速轴输入"
    ):
        return Reading(
            point, name, tech, value, unit, datetime(2026, 9, 22, 8, 42, 8)
        )

    def test_renamed_row_keeps_point_name_value_time_and_takes_database_unit_when_ini_has_none(
        self,
    ):
        cfg = ReportConfig(techniques={"HDm": ("冲击脉冲 HDm", "")})
        [row] = collect.table_rows([self.reading()], cfg)
        self.assertEqual(
            (
                row.point_no,
                row.point_name,
                row.technique,
                row.value,
                row.unit,
                row.measured_at,
            ),
            (
                "P-01",
                "高速轴输入",
                "冲击脉冲 HDm",
                -2,
                "HDn",
                datetime(2026, 9, 22, 8, 42, 8),
            ),
        )

    def test_unit_written_in_the_ini_replaces_the_database_unit(self):
        cfg = ReportConfig(techniques={"HDm": ("冲击脉冲 HDm", "dB")})
        [row] = collect.table_rows([self.reading()], cfg)
        self.assertEqual(row.unit, "dB")

    def test_everything_shows_with_database_names_when_the_ini_lists_nothing(
        self,
    ):
        rows = collect.table_rows(
            [
                self.reading(point="P-02"),
                self.reading(tech="HDc", point="P-01"),
            ],
            ReportConfig(),
        )
        self.assertEqual(
            [(r.point_no, r.technique, r.unit) for r in rows],
            [("P-01", "HDc", "HDn"), ("P-02", "HDm", "HDn")],
        )


class ReportCellText(unittest.TestCase):
    def test_missing_value_and_time_show_a_dash(self):
        self.assertEqual(collect.fmt_value(None), "—")
        self.assertEqual(collect.fmt_time(None), "—")

    def test_whole_numbers_have_no_decimals_others_have_two(self):
        self.assertEqual(collect.fmt_value(37), "37")
        self.assertEqual(collect.fmt_value(-2.0), "-2")
        self.assertEqual(collect.fmt_value(2.5), "2.50")
        self.assertEqual(collect.fmt_value(0.1234), "0.12")

    def test_time_is_year_month_day_hour_minute_second(self):
        self.assertEqual(
            collect.fmt_time(datetime(2026, 8, 11, 14, 35, 3)),
            "2026-08-11 14:35:03",
        )

    def test_time_that_is_already_text_is_shown_as_it_is(self):
        self.assertEqual(
            collect.fmt_time("2026-08-11 14:35"), "2026-08-11 14:35"
        )


class DemoCsvSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = CsvSource()

    def test_machines_use_their_number_as_id_and_name_from_the_device_table(
        self,
    ):
        got = [(m.id, m.no, m.name) for m in self.src.list_machines("BONM")]
        self.assertEqual(
            got,
            [
                ("YM-7001", "YM-7001", "主齿轮箱"),
                ("YM-7001A", "YM-7001A", "分配箱"),
                ("PG-7006", "PG-7006", "熔融泵齿轮箱"),
                ("D-00001", "D-00001", "测试"),
            ],
        )

    def test_point_that_was_never_measured_is_one_blank_row_with_its_name(self):
        machine = next(
            m for m in self.src.list_machines("BONM") if m.no == "YM-7001A"
        )
        rows = [
            r
            for r in self.src.readings("BONM", machine)
            if r.point_no == "YM-7001A-01"
        ]
        self.assertEqual(
            rows,
            [
                Reading(
                    "YM-7001A-01", "齿轮箱输入轴（MP：B1）", "", None, "", None
                )
            ],
        )

    def test_point_with_data_has_no_blank_row_and_keeps_name_value_unit_and_time(
        self,
    ):
        machine = next(
            m for m in self.src.list_machines("BONM") if m.no == "YM-7001"
        )
        rows = [
            r
            for r in self.src.readings("BONM", machine)
            if r.point_no == "YM-7001-01"
        ]
        self.assertNotIn("", [r.technique for r in rows])
        newest_hdm = Reading(
            "YM-7001-01",
            "主齿轮箱输入轴远电机端（MP：A1）",
            "HDm",
            -18.7,
            "HDn",
            datetime(2026, 8, 11, 14, 35, 3),
            setup="100 阶次, 1600 线数，HDm/HDc",
        )
        self.assertIn(newest_hdm, rows)

    def test_the_technique_list_gives_one_name_per_assignment_number(self):
        self.assertEqual(
            self.src.techniques("BONM"),
            {
                1: "100 阶次, 1600 线数，HDm/HDc",
                2: "1000 Hz, 1600 线数，振动速度",
                3: "5000 Hz, 6400 线数，振动加速度",
                4: "100 阶次, 3200 线数，高清包络值",
            },
        )

    def test_the_most_often_used_name_wins_when_a_number_has_several(self):
        src = CsvSource()
        src.tech = [
            {"AssInt": "1", "TechName": " 甲 "},
            {"AssInt": "1", "TechName": "乙"},
            {"AssInt": "1", "TechName": "乙"},
            {"AssInt": "2", "TechName": "丙"},
            {"AssInt": "1", "TechName": "甲"},
            {"AssInt": "1", "TechName": "乙"},
        ]
        self.assertEqual(src.techniques("BONM"), {1: "乙", 2: "丙"})

    def test_catalog_groups_carry_the_technique_names_of_the_export(self):
        names = {
            g["assignment"]: g["name"]
            for g in self.src.measurement_catalog("BONM")
            if g["name"]
        }
        self.assertEqual(names[1], "100 阶次, 1600 线数，HDm/HDc")
        self.assertEqual(names[4], "100 阶次, 3200 线数，高清包络值")


class CsvFilesOnDisk(unittest.TestCase):
    def folder(self, history_rows):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(
            lambda: __import__("shutil").rmtree(d, ignore_errors=True)
        )

        def write(name, header, rows, bom=False):
            with open(
                d / name,
                "w",
                encoding="utf-8-sig" if bom else "utf-8",
                newline="",
            ) as f:
                w = csv.writer(f)
                w.writerow(header)
                w.writerows(rows)

        write(
            "测点表.csv",
            ["MpIntno", "MpNumber", "MpCompno", "MpName"],
            [["1", "A-01", "A", "点一"]],
            bom=True,
        )
        write(
            "设备表.csv",
            ["CompIntno", "CompNumber", "CompName"],
            [["1", "A", "机器甲"]],
            bom=True,
        )
        write(
            "测量技术表.csv",
            ["ID", "MpktInt", "TechType", "AssType", "AssInt", "TechName"],
            [],
            bom=True,
        )
        write(
            "所有测点最近两条data.csv",
            [
                "MpktInt",
                "MpNumber",
                "MpName",
                "AssignmentInt",
                "TechName",
                "DateTime",
                "symcache_hex",
            ],
            [["1", "A-01", "点一", "1", "HDm/HDc", "11/8/2026 14:35:03", "00"]],
            bom=True,
        )
        write(
            "无标题.csv",
            [
                "IntNo",
                "MpktInt",
                "AssignmentInt",
                "DateTime",
                "symcache_hex",
                "data_hex",
            ],
            history_rows,
        )
        return d

    def test_a_file_saved_with_a_byte_order_mark_still_has_clean_column_names(
        self,
    ):
        d = self.folder([])
        with patch.object(csvdump, "NOTES", d):
            self.assertEqual(
                csvdump._rows("测点表.csv"),
                [
                    {
                        "MpIntno": "1",
                        "MpNumber": "A-01",
                        "MpCompno": "A",
                        "MpName": "点一",
                    }
                ],
            )

    def test_history_rows_join_the_latest_rows_and_the_same_measurement_is_listed_once(
        self,
    ):
        same_as_latest = ["1", "1", "1", "11/8/2026 14:35:03", "00", ""]
        older = ["2", "1", "1", "10/8/2026 09:00:00", "00", ""]
        d = self.folder([same_as_latest, older, older, older])
        with patch.object(csvdump, "NOTES", d):
            src = CsvSource()
        self.assertEqual(
            [r["DateTime"] for r in src.meas],
            ["11/8/2026 14:35:03", "10/8/2026 09:00:00"],
        )


class MockCatalog(unittest.TestCase):
    def test_demo_groups_are_named_the_way_the_customer_calls_them(self):
        groups = MockSource().measurement_catalog("CNTV")
        self.assertEqual(
            [(g["assignment"], g["name"], g["reason"]) for g in groups],
            [(1, "HDm/HDc", ""), (2, "振动速度", ""), (4, "高清包络值", "")],
        )
        self.assertEqual(
            [
                [
                    (v["label"], v["unit"], v["supported"], v["reason"])
                    for v in g["values"]
                ]
                for g in groups
            ],
            [
                [("HDm", "HDn", True, ""), ("HDc", "HDn", True, "")],
                [("速度 RMS", "mm/sec", True, "")],
                [("HDrp", "dB", True, "")],
            ],
        )


class MakeSource(unittest.TestCase):
    def test_sql_source_gets_the_connection_settings_the_user_entered(self):
        settings = Settings(
            source="sql",
            server="10.0.0.5,1433",
            auth="sql",
            user="u",
            password="p",
        )
        src = make_source(settings)
        self.assertIs(src.settings, settings)

    def test_kind_argument_wins_over_the_saved_setting_and_is_case_blind(self):
        self.assertTrue(make_source(Settings(source="sql"), "MOCK").is_mock)
        self.assertTrue(make_source(Settings(source="mock")).is_mock)
        self.assertTrue(make_source(Settings(source="none")).not_connected)
        self.assertEqual(
            make_source(Settings(), "csv").list_databases(), ["BONM"]
        )

    def test_unknown_kind_is_refused_with_the_list_of_valid_ones(self):
        with self.assertRaises(ValueError) as cm:
            make_source(Settings(), "oracle")
        self.assertEqual(
            str(cm.exception),
            "未知的数据源类型：oracle（应为 none、sql、csv 或 mock）",
        )


class SqlSourceStartsWithTheShippedQueries(unittest.TestCase):
    def test_queries_come_from_queries_sql_unless_given(self):
        from spm_report.sources.sql import SqlSource, load_queries

        self.assertEqual(SqlSource(Settings()).queries, load_queries())
        self.assertEqual(SqlSource(Settings(), {}).queries, {})


if __name__ == "__main__":
    unittest.main()
