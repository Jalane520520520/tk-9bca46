import sqlite3
import unittest

from spm_report import decode, web_dbchoice
from spm_report import measurement_catalog as catalog
from spm_report.config import Settings
from spm_report.model import Machine, Reading
from spm_report.sources.sql import SqlSource, load_queries
from tests.records import add_handheld_column, record

SHOCK = {"RPM": 745, "HDm": 30, "HDc": 20}


def tech(name, a=1):
    return {"assignment": a, "tech_name": name}


def rec(name, raw, a=1):
    return dict(tech(name, a), symcache=raw)


class GreyWordingTest(unittest.TestCase):
    def reasons(self, techs, recs, group):
        shown = {
            g["name"]: g
            for g in catalog.display_groups(catalog.build_catalog(techs, recs))
        }[group]
        return shown["reason"], {
            v["label"]: v["reason"] for v in shown["values"]
        }

    def test_nothing_saved_says_no_records(self):
        self.assertEqual(
            self.reasons([tech("ISO 10816, 水平")], [], "ISO 10816, 水平")[0],
            "无记录",
        )

    def test_empty_join_row_is_not_a_record(self):
        self.assertEqual(
            self.reasons([tech("RPM")], [rec("RPM", None)], "RPM")[0], "无记录"
        )

    def test_saved_but_unreadable_says_needs_data(self):
        self.assertEqual(
            self.reasons(
                [tech("VIB X")], [rec("VIB X", b"\x01" * 434)], "VIB X"
            )[0],
            "不支持",
        )

    def test_shock_pulse_values_the_database_never_saved(self):
        raw = record(decode.SHOCK, "HDm/HDc", SHOCK, 1)
        _, why = self.reasons(
            [tech("HDm/HDc")], [rec("HDm/HDc", raw)], "冲击脉冲"
        )
        self.assertEqual(
            why,
            {
                "HDm": "",
                "HDc": "",
                "LR": "无记录",
                "HR": "无记录",
                "dBm": "无记录",
                "dBc": "无记录",
            },
        )

    def test_shock_pulse_values_saved_but_unverified(self):
        name = "LR HR dBm dBc"
        _, why = self.reasons(
            [tech(name)],
            [rec(name, record(decode.SHOCK, name, SHOCK, 1))],
            "冲击脉冲",
        )
        self.assertEqual(
            {why[k] for k in ("LR", "HR", "dBm", "dBc")}, {"不支持"}
        )

    def test_value_saved_in_the_other_table_says_needs_data(self):
        """轴承温度：125 条存在 MEASRES，不在 measva，所以 symcache 是空的，但不能说「无记录」。"""
        row = dict(rec("轴承温度", None, 0), elsewhere=1)
        self.assertEqual(
            self.reasons([tech("轴承温度", 0)], [row], "轴承温度")[0], "不支持"
        )
        self.assertEqual(
            self.reasons(
                [tech("轴承温度", 0)], [dict(row, elsewhere=0)], "轴承温度"
            )[0],
            "无记录",
        )

    def test_user_defined_value_with_a_known_unit_can_be_ticked(self):
        rows = [
            dict(rec("轴承温度", None, 0), elsewhere=1),
            dict(tech("轴承温度", 0), user_unit="摄氏度"),
        ]
        group = catalog.build_catalog([tech("轴承温度", 0)], rows)[0]
        self.assertEqual(
            [(v["label"], v["unit"], v["supported"]) for v in group["values"]],
            [("轴承温度", "摄氏度", True)],
        )

    def test_acceleration_peaks_are_read_in_metres_per_second_squared(self):
        raw = record(
            decode.VIBRATION,
            "振动加速度",
            {"RPM": 745, "加速度Rms": 2, "速度峰值": 5, "速度峰峰值": 9},
            3,
        )
        fields, values = catalog.read_record(raw, "振动加速度")
        got = {label: (values.get(key), unit) for key, label, unit in fields}
        self.assertEqual(got["峰值（加速度）"], (5, "m/s²"))
        self.assertEqual(got["峰峰值（加速度）"], (9, "m/s²"))


def settings_blob(name, unit):
    """测点设置里自定义值那一段的真实排列（SITEDB 测点 A-0001-04，12-15 读到）。"""

    def part(s):
        return len(s).to_bytes(2, "little") + s.encode("utf-16le")

    return (
        b"\x74\x06"
        + bytes(30)
        + part(name)
        + part(unit)
        + part("##.##")
        + bytes(20)
    )


class UserDefinedValueTest(unittest.TestCase):
    def test_unit_is_read_from_the_point_settings(self):
        self.assertEqual(
            catalog.user_unit(settings_blob("轴承温度", "摄氏度"), "轴承温度"),
            "摄氏度",
        )

    def test_no_unit_is_not_guessed(self):
        blob = settings_blob("轴承温度", "摄氏度")
        for data, name in (
            (blob, "油温"),
            (blob, ""),
            (None, "轴承温度"),
            (settings_blob("轴承温度", ""), "轴承温度"),
            (blob[:44], "轴承温度"),
        ):
            self.assertEqual(catalog.user_unit(data, name), "")

    def database(self, techs):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE COMPREG (CompNumber TEXT, CompName TEXT);
            CREATE TABLE MPKT (MpIntno INT, MpNumber TEXT, MpCompno TEXT, MpName TEXT, MpData BLOB);
            CREATE TABLE MPKT_TECH (MpktInt INT, AssInt INT, TechType INT, TechName TEXT);
            CREATE TABLE MEASRES (MrMpIntno INT, MrDateTime TEXT, Alt1 REAL);
            INSERT INTO COMPREG VALUES ('   A-0001', '不平衡试验台');
            INSERT INTO MEASRES VALUES (11, '2024-07-17', 30.9), (11, '2024-07-16', NULL), (12, '2024-07-17', 5);
        """)
        add_handheld_column(db)
        for no, comp in ((11, " A-0001"), (12, " B-0003")):
            db.execute(
                "INSERT INTO MPKT VALUES (?,?,?,?,?)",
                (
                    no,
                    "P%d" % no,
                    comp,
                    "输出轴",
                    settings_blob("轴承温度", "摄氏度"),
                ),
            )
        db.executemany("INSERT INTO MPKT_TECH VALUES (?,?,?,?)", techs)
        return db

    def source(self, db):
        src = SqlSource(Settings(), load_queries())

        def run(database, name, params=()):
            if name in ("measurements", "measurement_catalog"):
                return []
            cur = db.execute(src.queries[name], params)
            return [
                dict(zip([c[0] for c in cur.description], row))
                for row in cur.fetchall()
            ]

        src._run = run
        return src

    def test_user_defined_value_is_read_with_and_without_a_device_row(self):
        src = self.source(
            self.database([(11, 0, 9, "轴承温度"), (12, 0, 9, "轴承温度")])
        )
        self.assertEqual(
            src._user_values("X"),
            {11: ("轴承温度", "摄氏度"), 12: ("轴承温度", "摄氏度")},
        )
        self.assertEqual(
            src.readings("X", Machine("A-0001", "A-0001", "试验台")),
            [
                Reading(
                    "P11", "输出轴", "轴承温度", 30.9, "摄氏度", "2024-07-17"
                )
            ],
        )

    def test_two_user_defined_values_on_one_point_are_not_read(self):
        src = self.source(
            self.database([(11, 0, 9, "轴承温度"), (11, 0, 9, "用户定义")])
        )
        self.assertEqual(src._user_values("X"), {})

    def test_page_shows_both_words(self):
        class Src:
            def list_machines(self, db):
                return [Machine("1", "M", "机组")]

            def readings(self, db, m):
                return [Reading("P", "测点", "", None, "", None)]

            def measurement_catalog(self, db):
                return catalog.build_catalog(
                    [tech("RPM", 0), tech("VIB X")],
                    [rec("VIB X", b"\x01" * 434)],
                )

        html = web_dbchoice.db_section(Src(), "SITEDB", {}, "admin")[1]
        self.assertIn("RPM</b> <span>（无记录）", html)
        self.assertIn("VIB X</b> <span>（不支持）", html)


class ListedMachinesOnlyTest(unittest.TestCase):
    def test_techniques_skip_machines_with_neither_a_device_row_nor_readings(
        self,
    ):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE COMPREG (CompNumber TEXT, CompName TEXT);
            CREATE TABLE MPKT (MpIntno INT, MpNumber TEXT, MpCompno TEXT);
            CREATE TABLE MPKT_TECH (MpktInt INT, AssInt INT, TechName TEXT);
            CREATE TABLE measva (MpktInt INT);
            CREATE TABLE MR_OLD3 (MpktInt INT);
            CREATE TABLE MEASRES (MrMpIntno INT, Alt1 REAL);
            INSERT INTO COMPREG VALUES ('   A-0001', '不平衡试验台');
            INSERT INTO MPKT VALUES (1, 'A-0001-01', ' A-0001'), (2, 'B-0003-01', '   B-0003'), (3, 'TJ-01', '    TJ');
            INSERT INTO MPKT_TECH VALUES (1, 1, '高清冲击脉冲'), (2, 1, '08v1通道'), (3, 1, '振动速度');
            INSERT INTO measva VALUES (3);
        """)
        add_handheld_column(db)
        self.assertEqual(
            db.execute(load_queries()["techniques"]).fetchall(),
            [(1, "高清冲击脉冲"), (1, "振动速度")],
        )

    def test_catalog_records_use_the_same_machine_filter(self):
        q = load_queries()
        where = q["techniques"].split("WHERE", 1)[1].strip()
        self.assertTrue(q["measurement_catalog"].rstrip().endswith(where))


if __name__ == "__main__":
    unittest.main()
