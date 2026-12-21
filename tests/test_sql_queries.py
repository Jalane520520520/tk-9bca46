import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from spm_report import decode
from spm_report.model import Machine, Reading
from spm_report.sources import sql
from spm_report.sources.sql import DbError, SqlSource
from spm_report.sources.sql_queries import ReadOnlyViolation, check_read_only
from tests.records import record
from tests.sql_support import (
    FakeConn,
    FakeCursor,
    FakePyodbc,
    remote_settings,
    use,
)


class ReadOnlyRules(unittest.TestCase):
    def refused(self, query):
        with self.assertRaises(ReadOnlyViolation) as cm:
            check_read_only(query)
        return str(cm.exception)

    def test_each_refusal_says_why(self):
        self.assertEqual(self.refused(""), "查询是空的")
        self.assertEqual(self.refused("-- nothing\n/* here */"), "查询是空的")
        self.assertEqual(
            self.refused("SELECT 1; SELECT 2"), "一次只能有一条语句"
        )
        self.assertEqual(self.refused("SELECT 1;X"), "一次只能有一条语句")
        self.assertEqual(
            self.refused("UPDATE t SET a = 1"), "只允许 SELECT / WITH 查询"
        )
        self.assertEqual(
            self.refused("select * into x from t"),
            "查询里有不允许的关键字：into",
        )
        self.assertEqual(
            self.refused("SELECT 1 FROM t WHERE x = sp_who"),
            "查询里有不允许的关键字：sp_who",
        )

    def test_comments_do_not_count_as_text_and_do_not_glue_words_together(self):
        self.assertEqual(
            check_read_only("SELECT 1 /* multi\nline DROP; DELETE\n*/ FROM t"),
            "SELECT 1 /* multi\nline DROP; DELETE\n*/ FROM t",
        )
        self.assertEqual(check_read_only("SELECT/*x*/1"), "SELECT/*x*/1")
        self.assertEqual(
            check_read_only("WITH/*x*/r AS (SELECT 1) SELECT * FROM r"),
            "WITH/*x*/r AS (SELECT 1) SELECT * FROM r",
        )
        self.assertEqual(
            check_read_only("SELECT 1 -- DROP"), "SELECT 1 -- DROP"
        )
        self.assertEqual(
            check_read_only("SELECT 'it''s; DROP' AS s;"),
            "SELECT 'it''s; DROP' AS s;",
        )


class RunningQueries(unittest.TestCase):
    def test_the_named_query_runs_with_its_parameters_on_the_chosen_database(
        self,
    ):
        fake = FakePyodbc(
            {"SELECT a FROM t WHERE m = ?": (["a", "b"], [(1, "x"), (2, "y")])}
        )
        with use(fake):
            src = SqlSource(
                remote_settings(),
                {
                    "q": "SELECT a FROM t WHERE m = ?",
                    "r": "SELECT a FROM t WHERE m = ?",
                },
            )
            self.assertEqual(
                src._run("BONM", "q", ("M-1",)),
                [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}],
            )
            src._run("CNTV", "r")
        self.assertEqual(
            fake.log,
            [
                ("BONM", "SELECT a FROM t WHERE m = ?", ("M-1",)),
                ("CNTV", "SELECT a FROM t WHERE m = ?", ()),
            ],
        )

    def test_a_query_that_is_not_in_the_file_is_an_empty_query_not_a_crash(
        self,
    ):
        with use(FakePyodbc()):
            with self.assertRaises(ReadOnlyViolation) as cm:
                SqlSource(remote_settings(), {})._run("BONM", "missing")
        self.assertEqual(str(cm.exception), "查询是空的")

    def test_a_write_in_queries_sql_is_refused_before_it_reaches_the_database(
        self,
    ):
        fake = FakePyodbc()
        with use(fake):
            with self.assertRaises(ReadOnlyViolation):
                SqlSource(remote_settings(), {"q": "DELETE FROM t"})._run(
                    "BONM", "q"
                )
        self.assertEqual((fake.log, fake.connects), ([], []))

    def broken(self, error, server="10.0.0.5,1433"):
        conn = FakeConn(FakePyodbc({"SELECT 1": Exception(error)}), "BONM")
        src = SqlSource(remote_settings(server=server), {"q": "SELECT 1"})
        src._connect = lambda database: conn
        src._cache[("x", "y")] = (0, [])
        with self.assertRaises(DbError) as cm:
            src._run("BONM", "q")
        return src, conn, cm.exception

    def test_a_broken_connection_is_closed_dropped_and_the_cache_forgotten(
        self,
    ):
        src, conn, err = self.broken("08S01 Communication link failure")
        self.assertEqual(str(err), "连接已中断，请重试")
        self.assertTrue(conn.closed)
        self.assertEqual(src._cache, {})

    def test_wrong_login_midway_is_still_called_a_wrong_login(self):
        _, _, err = self.broken("Login failed for user (18456)")
        self.assertEqual(str(err), "登录失败：账号或密码错误")

    def test_midway_error_says_whether_it_was_not_an_spm_database(self):
        _, _, err = self.broken("Invalid object name 'MPKT'")
        self.assertEqual((err.no_table, err.no_access), (True, False))
        _, _, err = self.broken("Cannot open database (4060)")
        self.assertEqual((err.no_table, err.no_access), (False, True))

    def test_a_connection_that_cannot_even_close_does_not_hide_the_message(
        self,
    ):
        class Stubborn(FakeConn):
            def close(self):
                raise OSError("already gone")

        conn = Stubborn(FakePyodbc({"SELECT 1": Exception("boom")}), "BONM")
        src = SqlSource(remote_settings(), {"q": "SELECT 1"})
        src._connect = lambda database: conn
        with self.assertRaises(DbError) as cm:
            src._run("BONM", "q")
        self.assertEqual(str(cm.exception), "连接已中断，请重试")


class ListingDatabasesAndMachines(unittest.TestCase):
    def test_databases_chosen_in_the_settings_are_listed_as_they_are(self):
        src = SqlSource(remote_settings(databases=["B", "A"]), {})
        listed = src.list_databases()
        self.assertEqual(listed, ["B", "A"])
        listed.append("C")
        self.assertEqual(src.settings.databases, ["B", "A"])

    def test_without_a_choice_the_server_is_asked_on_master(self):
        fake = FakePyodbc(
            {
                "SELECT name FROM sys.databases": (
                    ["name"],
                    [("BONM",), ("CNTV",)],
                )
            }
        )
        with use(fake):
            self.assertEqual(
                SqlSource(
                    remote_settings(),
                    {"databases": "SELECT name FROM sys.databases"},
                ).list_databases(),
                ["BONM", "CNTV"],
            )
        self.assertEqual([entry[0] for entry in fake.log], ["master"])

    def test_machines_come_with_number_name_and_group(self):
        fake = FakePyodbc(
            {
                "SELECT m": (
                    ["machine_no", "machine_name", "machine_group"],
                    [
                        ("YM-7001", "主齿轮箱", "一号线"),
                        (7, None, None),
                        ("P-2", "泵", ""),
                    ],
                )
            }
        )
        with use(fake):
            machines = SqlSource(
                remote_settings(), {"machines": "SELECT m"}
            ).list_machines("BONM")
        self.assertEqual(
            machines,
            [
                Machine("YM-7001", "YM-7001", "主齿轮箱", "一号线"),
                Machine("7", "7", "", ""),
                Machine("P-2", "P-2", "泵", ""),
            ],
        )
        self.assertEqual(fake.log[0][0], "BONM")

    def test_a_query_without_a_group_column_gives_no_groups(self):
        fake = FakePyodbc(
            {"SELECT m": (["machine_no", "machine_name"], [("A", "甲")])}
        )
        with use(fake):
            machines = SqlSource(
                remote_settings(), {"machines": "SELECT m"}
            ).list_machines("BONM")
        self.assertEqual(machines, [Machine("A", "A", "甲", "")])

    def test_technique_names_the_most_used_name_per_number(self):
        fake = FakePyodbc(
            {
                "SELECT t": (
                    ["assignment", "tech_name"],
                    [
                        ("1", " 甲 "),
                        ("1", "乙"),
                        ("2", "丙"),
                        (1, "乙"),
                        (1, "甲"),
                        (1, "乙"),
                    ],
                )
            }
        )
        with use(fake):
            self.assertEqual(
                SqlSource(
                    remote_settings(), {"techniques": "SELECT t"}
                ).techniques("BONM"),
                {1: "乙", 2: "丙"},
            )


class Readings(unittest.TestCase):
    T1, T2 = datetime(2026, 8, 11, 14, 35, 3), datetime(2026, 8, 12, 9, 0, 0)

    def source(self, fake):
        queries = {"points": "SELECT p", "measurements": "SELECT m"}
        return SqlSource(remote_settings(), queries)

    def fake(self, measurements):
        return FakePyodbc(
            {
                "SELECT p": (
                    ["point_id", "point_no", "point_name"],
                    [
                        (1, "A-01", "高速轴"),
                        ("2", "A-02", None),
                        (3, "A-03", "没测过"),
                    ],
                ),
                "SELECT m": (
                    [
                        "point_id",
                        "symcache",
                        "tech_name",
                        "measured_at",
                        "assignment",
                    ],
                    [row + (1,) for row in measurements],
                ),
            }
        )

    def shock(self, tech="HDm/HDc"):
        return record(decode.SHOCK, tech, {"RPM": 745, "HDm": 30, "HDc": 20}, 1)

    def test_one_reading_per_value_with_point_name_unit_and_time_and_a_blank_row_for_unmeasured_points(
        self,
    ):
        fake = self.fake(
            [
                (1, self.shock(), "HDm/HDc", self.T1),
                (2, self.shock(), None, self.T2),
                (2, self.shock(), "HDm/HDc", self.T2),
            ]
        )
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "主齿轮箱")
            )
        self.assertEqual(
            rows,
            [
                Reading(
                    "A-01",
                    "高速轴",
                    "HDm",
                    30.0,
                    "HDn",
                    self.T1,
                    setup="HDm/HDc",
                ),
                Reading(
                    "A-01",
                    "高速轴",
                    "HDc",
                    20.0,
                    "HDn",
                    self.T1,
                    setup="HDm/HDc",
                ),
                Reading(
                    "A-02", "", "HDm", 30.0, "HDn", self.T2, setup="测量技术 1"
                ),
                Reading(
                    "A-02", "", "HDc", 20.0, "HDn", self.T2, setup="测量技术 1"
                ),
                Reading(
                    "A-02", "", "HDm", 30.0, "HDn", self.T2, setup="HDm/HDc"
                ),
                Reading(
                    "A-02", "", "HDc", 20.0, "HDn", self.T2, setup="HDm/HDc"
                ),
                Reading("A-03", "没测过", "", None, "", None),
            ],
        )
        self.assertEqual(
            [entry[2] for entry in fake.log], [("YM-7001",), ("YM-7001",)]
        )
        self.assertEqual({entry[0] for entry in fake.log}, {"BONM"})

    def test_a_record_that_cannot_be_read_still_leaves_the_point_visible(self):
        fake = self.fake([(1, b"\x00", "HDm/HDc", self.T1)])
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "x")
            )
        self.assertEqual(
            [
                (r.point_no, r.technique, r.value)
                for r in rows
                if r.point_no == "A-01"
            ],
            [("A-01", "HDm", None), ("A-01", "HDc", None)],
        )

    def test_the_technique_name_of_the_row_decides_which_values_are_read(self):
        accel = record(decode.VIBRATION, "x", {"RPM": 745, "加速度Rms": 7.5}, 3)
        fake = self.fake(
            [
                (1, accel, "振动加速度 5000Hz", self.T1),
                (2, accel, "振动速度 1000Hz", self.T1),
            ]
        )
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "x")
            )
        by_point = {}
        for r in rows:
            by_point.setdefault(r.point_no, []).append(r.technique)
        self.assertEqual(
            by_point["A-01"],
            [
                "位移 Rms（加速度）",
                "速度 RMS（加速度）",
                "加速度 Rms（加速度）",
                "峰值（加速度）",
                "峰峰值（加速度）",
            ],
        )
        self.assertEqual(
            by_point["A-02"],
            ["位移 Rms", "速度 RMS", "加速度 Rms", "速度峰值", "速度峰峰值"],
        )

    def test_the_same_machine_within_twenty_seconds_is_not_read_from_the_database_again(
        self,
    ):
        fake = self.fake([(1, self.shock(), "HDm/HDc", self.T1)])
        now = [1000.0]
        with (
            use(fake),
            patch.object(
                sql, "time", SimpleNamespace(monotonic=lambda: now[0])
            ),
        ):
            src = self.source(fake)
            machine = Machine("M1", "YM-7001", "x")
            first = src.readings("BONM", machine)
            first.append("changed by the caller")
            now[0] += 19.9
            again = src.readings("BONM", machine)
            self.assertEqual(len(fake.log), 2)
            self.assertEqual(len(again), len(first) - 1)
            src.readings("BONM", Machine("M2", "PG-7006", "y"))
            self.assertEqual(len(fake.log), 4)
            src.readings("OTHER", machine)
            self.assertEqual(len(fake.log), 6)
            now[0] += 0.2
            src.readings("BONM", machine)
            self.assertEqual(len(fake.log), 8)


class Catalog(unittest.TestCase):
    def fake(self):
        shock = record(
            decode.SHOCK, "HDm/HDc", {"RPM": 745, "HDm": 30, "HDc": 20}, 1
        )
        return FakePyodbc(
            {
                "SELECT t": (["assignment", "tech_name"], [(1, "HDm/HDc")]),
                "SELECT c": (
                    ["assignment", "tech_name", "symcache"],
                    [(1, "HDm/HDc", shock)],
                ),
            }
        )

    def test_the_catalog_is_built_from_the_technique_list_and_the_newest_records_of_that_database(
        self,
    ):
        fake = self.fake()
        with use(fake):
            groups = SqlSource(
                remote_settings(),
                {"techniques": "SELECT t", "measurement_catalog": "SELECT c"},
            ).measurement_catalog("BONM")
        self.assertEqual(
            [
                (g["assignment"], g["name"], [v["label"] for v in g["values"]])
                for g in groups
            ],
            [(1, "HDm/HDc", ["HDm", "HDc"])],
        )
        self.assertEqual([entry[0] for entry in fake.log], ["BONM", "BONM"])

    def test_each_database_has_its_own_catalog_and_it_is_remembered_for_twenty_seconds(
        self,
    ):
        fake = self.fake()
        now = [500.0]
        with (
            use(fake),
            patch.object(
                sql, "time", SimpleNamespace(monotonic=lambda: now[0])
            ),
        ):
            src = SqlSource(
                remote_settings(),
                {"techniques": "SELECT t", "measurement_catalog": "SELECT c"},
            )
            first = src.measurement_catalog("BONM")
            self.assertEqual(len(fake.log), 2)
            now[0] += 5
            self.assertIs(src.measurement_catalog("BONM"), first)
            self.assertEqual(len(fake.log), 2)
            src.measurement_catalog("CNTV")
            self.assertEqual(len(fake.log), 4)
            now[0] += 21
            src.measurement_catalog("BONM")
            self.assertEqual(len(fake.log), 6)


class CheckReport(unittest.TestCase):
    def test_check_lists_the_version_and_the_row_counts_and_reports_a_failing_query_as_text(
        self,
    ):
        class Versioned(FakeCursor):
            def execute(self, query, params=()):
                if query == "SELECT @@VERSION":
                    self.rows = [("Microsoft SQL Server 2022\nCopyright",)]
                    return self
                return super().execute(query, params)

        fake = FakePyodbc(
            {
                "SELECT d": (["name"], [("A",), ("B",)]),
                "SELECT m": Exception("kaput"),
            }
        )
        with use(fake):
            src = SqlSource(
                remote_settings(),
                {"databases": "SELECT d", "machines": "SELECT m"},
            )
            src._connect = lambda database: SimpleNamespace(
                cursor=lambda: Versioned(FakeConn(fake, database)),
                close=lambda: None,
            )
            lines = src.check("BONM")
        self.assertEqual(
            lines[:2],
            ["连接成功：Microsoft SQL Server 2022", "databases：2 行"],
        )
        self.assertTrue(lines[2].startswith("machines：出错 "))
        self.assertEqual(len(lines), 3)


if __name__ == "__main__":
    unittest.main()
