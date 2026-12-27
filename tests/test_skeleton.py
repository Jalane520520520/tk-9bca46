import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from docx import Document

from spm_report.cli import generate
from spm_report.collect import latest_only, table_rows
from spm_report.config import ReportConfig, load_report
from spm_report.model import Reading
from spm_report.report_request import Period
from spm_report.sources.mock import MockSource
from spm_report.sources.sql_queries import (
    ReadOnlyViolation,
    check_read_only,
    load_queries,
    parse_queries,
)


class LatestTest(unittest.TestCase):
    def test_keeps_newest_per_point_and_technique(self):
        a = Reading(
            "P-01", "x", "HDm", -12, "dB", datetime(2026, 9, 22, 8, 41, 17)
        )
        b = Reading(
            "P-01", "x", "HDm", -2, "dB", datetime(2026, 9, 22, 8, 42, 8)
        )
        c = Reading(
            "P-01", "x", "HDc", -24, "dB", datetime(2026, 9, 22, 8, 42, 8)
        )
        out = latest_only([a, c, b])
        self.assertEqual(
            [(r.technique, r.value) for r in out], [("HDm", -2), ("HDc", -24)]
        )

    def test_filter_rename_and_order_from_report_ini(self):
        src = MockSource()
        m = src.list_machines("CNTV")[0]
        cfg = load_report()
        rows = table_rows(src.readings("CNTV", m), cfg)
        self.assertEqual(len(rows), 15)
        self.assertEqual(rows[0].technique, "振动速度值")
        self.assertEqual(rows[1].technique, "冲击脉冲 HDm")
        self.assertEqual((rows[0].value, rows[1].value), (3.38, 37))

    def test_empty_technique_section_shows_everything(self):
        src = MockSource()
        m = src.list_machines("CNTV")[1]
        rows = table_rows(src.readings("CNTV", m), ReportConfig())
        self.assertLessEqual(
            {("HDm", -2), ("HDc", -24)}, {(r.technique, r.value) for r in rows}
        )


class ReadOnlyTest(unittest.TestCase):
    def test_allows_select_and_with(self):
        check_read_only("SELECT name FROM sys.databases")
        check_read_only("-- 注释\nWITH r AS (SELECT 1 AS a) SELECT * FROM r;")
        check_read_only("SELECT N'update 不算' AS s")

    def test_rejects_writes(self):
        for bad in [
            "UPDATE t SET a=1",
            "DELETE FROM t",
            "SELECT * INTO x FROM t",
            "SELECT 1; DROP TABLE t",
            "EXEC sp_who",
            "WITH r AS (SELECT 1 a) DELETE FROM r",
            "",
            "  -- 只有注释",
        ]:
            with self.assertRaises(ReadOnlyViolation, msg=bad):
                check_read_only(bad)

    def test_queries_file_parses_and_is_read_only(self):
        q = load_queries()
        self.assertEqual(
            set(q),
            {
                "databases",
                "machines",
                "unnamed_machines",
                "points",
                "measurements",
                "techniques",
                "measurement_catalog",
                "old_table",
                "measurements_between",
                "measurements_newest",
                "older_records",
                "untitled_records",
                "handheld_values",
                "handheld_catalog",
                "user_values",
                "user_techniques",
            },
        )
        for sql in q.values():
            check_read_only(sql)
        self.assertEqual(
            parse_queries("-- name: a\nSELECT 1\n-- name: b\nSELECT 2"),
            {"a": "SELECT 1", "b": "SELECT 2"},
        )


class ConfigTest(unittest.TestCase):
    def test_report_ini_with_bom(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "report.ini"
            p.write_bytes(
                "﻿[报告]\n标题 = 测试标题\n[测量技术]\nHDm = 冲击 | HDn\n".encode(
                    "utf-8"
                )
            )
            cfg = load_report(p)
            self.assertEqual(cfg.title, "测试标题")
            self.assertEqual(cfg.techniques, {"HDm": ("冲击", "HDn")})


class RenderTest(unittest.TestCase):
    def test_docx_content(self):
        src = MockSource()
        with tempfile.TemporaryDirectory() as d:
            path = generate(src, "CNTV", "A-0002", Path(d))
            doc = Document(str(path))
            text = "\n".join(p.text for p in doc.paragraphs)
            self.assertIn("旋转机械振动测量报告", text)
            self.assertIn("设备编号：A-0002", text)
            self.assertIn("【演示数据】", text)
            main = doc.tables[1]
            self.assertEqual(len(main.rows), 16)
            self.assertEqual(main.cell(1, 3).text, "3.38")
            self.assertEqual(main.cell(2, 0).text, "A-0002-01")
            footer_xml = doc.sections[0].footer._element.xml
            self.assertIn('w:instr="PAGE"', footer_xml)
            self.assertIn('w:instr="NUMPAGES"', footer_xml)
            self.assertIn('w:type="page"', doc.element.body.xml)

    def test_real_reading_h2_hd23(self):
        with tempfile.TemporaryDirectory() as d:
            doc = Document(
                str(generate(MockSource(), "CNTV", "H2-HD23", Path(d)))
            )
            main = doc.tables[1]
            vals = [
                (
                    main.cell(i, 2).text,
                    main.cell(i, 3).text,
                    main.cell(i, 5).text,
                )
                for i in range(1, len(main.rows))
            ]
            self.assertIn(("冲击脉冲 HDm", "-2", "2026-09-22 08:42:08"), vals)
            self.assertIn(("冲击脉冲 HDc", "-24", "2026-09-22 08:42:08"), vals)


class RealDataTest(unittest.TestCase):
    def test_decoded_values_match_spm(self):
        from spm_report.collect import latest_only
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        got = {}
        for m in s.list_machines("BONM"):
            for r in latest_only(s.readings("BONM", m)):
                got[(r.point_no, r.technique)] = r.value
        self.assertEqual(round(got[("YM-7001-01", "HDm")]), -19)
        self.assertEqual(round(got[("YM-7001-01", "HDc")]), -25)
        self.assertEqual(round(got[("YM-7001-01", "速度 RMS")], 2), 0.02)
        self.assertEqual(round(got[("PG-7006-01", "HDm")]), -16)
        self.assertEqual(round(got[("PG-7006-01", "HDc")]), -23)
        self.assertEqual(round(got[("PG-7006-01", "速度 RMS")], 2), 0.02)

    def test_report_rows_one_value_per_row(self):
        from spm_report.render_report import table_rows
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "PG-7006"][0]
        rows = table_rows(s.readings("BONM", m), ("HDm", "HDc", "速度 RMS"))
        self.assertEqual(len(rows), 12)
        self.assertEqual(
            rows[0][:5], ["PG-7006-01", rows[0][1], "HDm", "HDn", "-16.00"]
        )
        self.assertEqual(rows[1][0], "")


class AuthTest(unittest.TestCase):
    def test_password_hashed_and_checked(self):
        from spm_report import auth

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "users.json"
            auth.set_password("admin", "s3cret-密码", role="admin", path=p)
            self.assertNotIn("s3cret", p.read_text(encoding="utf-8"))
            self.assertEqual(
                auth.verify("admin", "s3cret-密码", path=p), "admin"
            )
            self.assertIsNone(auth.verify("admin", "wrong", path=p))
            self.assertIsNone(auth.verify("nobody", "s3cret-密码", path=p))
            self.assertFalse(auth.needs_setup(path=p))


class WebFlowTest(unittest.TestCase):
    def test_login_and_generate(self):
        import http.client
        import threading
        import urllib.parse

        from docx import Document

        from spm_report import auth, web, web_state

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web_state.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def post(path, form, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = urllib.parse.urlencode(form, doseq=True)
                    c.request(
                        "POST",
                        path,
                        body,
                        {
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Cookie": cookie,
                        },
                    )
                    r = c.getresponse()
                    return (
                        r.status,
                        r.getheader("Set-Cookie") or "",
                        r.read().decode("utf-8"),
                    )

                st, _, html_ = post(
                    "/login", {"user": "admin", "password": "bad"}
                )
                self.assertEqual(st, 401)
                self.assertIn("账号或密码错误", html_)
                st, ck, _ = post(
                    "/login", {"user": "admin", "password": "pw-123"}
                )
                self.assertEqual(st, 200)
                cookie = ck.split(";")[0]
                st, _, html_ = post(
                    "/generate",
                    {
                        "db": "BONM",
                        "machine": ["YM-7001", "YM-7001A", "PG-7006"],
                        "item": ["HDm", "HDc", "速度 RMS"],
                    },
                    cookie,
                )
                self.assertIn("已生成 3 台设备的报告", html_)
                files = list(Path(d).glob("报告_*.docx"))
                self.assertEqual(len(files), 1)
                doc = Document(str(files[0]))
                text = "\n".join(
                    c.text
                    for t in doc.tables
                    for row in t.rows
                    for c in row.cells
                )
                self.assertIn("-18.70", text)
                self.assertIn("-25.40", text)
                self.assertIn("-16.00", text)
                self.assertIn("-22.90", text)
                self.assertEqual(
                    doc.element.body.xml.count("<w:pageBreakBefore/>"), 2
                )
            finally:
                httpd.shutdown()
                auth.USERS_PATH = auth.ROOT / "users.json"


class ThreeTechniquesTest(unittest.TestCase):
    def _latest(self):
        from spm_report.collect import latest_only
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        got = {}
        for m in s.list_machines("BONM"):
            for r in latest_only(s.readings("BONM", m)):
                got[(r.point_no, r.technique)] = r.value
        return got

    def test_values_match_his_screenshots(self):
        got = self._latest()
        self.assertEqual(round(got[("YM-7001-01", "HDrp")]), -33)
        self.assertEqual(round(got[("PG-7006-01", "加速度 Rms")], 2), 0.01)
        self.assertEqual(round(got[("YM-7001-01", "位移 Rms")], 2), 0.86)
        self.assertEqual(round(got[("YM-7001-01", "速度峰峰值")], 2), 0.17)

    def test_period_and_chinese_placeholders(self):
        import datetime as dt

        from spm_report.render_report import ITEMS, table_rows
        from spm_report.sources.csvdump import CsvSource
        from spm_report.web_form import in_period

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        rd = s.readings("BONM", m)
        rows = table_rows(
            in_period(rd, Period(dt.date(2000, 1, 1), dt.date(2000, 12, 31))),
            ["HDm"],
        )
        by_point = {r[0]: r for r in rows if r[0]}
        self.assertEqual(by_point["YM-7001-01"][4], "1.60")
        self.assertEqual(by_point["YM-7001-03"][4], "...")
        from spm_report.model import Reading

        bad = [
            Reading("P-1", "测点", "HDm", None, "HDn", dt.datetime(2026, 1, 1))
        ]
        self.assertEqual(table_rows(bad, ["HDm"])[0][4], "...")
        everything = table_rows(
            in_period(rd, Period(dt.date(2000, 1, 1), dt.date(2000, 12, 31))),
            [lb for lb, _ in ITEMS],
            shows_every_reading=True,
        )
        self.assertFalse(
            any("异常" in c or "无数据" in c for row in everything for c in row)
        )

    def test_every_measurement_in_period(self):
        import datetime as dt

        from spm_report.render_report import table_rows
        from spm_report.sources.csvdump import CsvSource
        from spm_report.web_form import in_period

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        rd = in_period(
            s.readings("BONM", m),
            Period(dt.date(2000, 1, 3), dt.date(2000, 1, 3)),
        )
        rows = table_rows(
            rd, ["HDm", "HDc", "速度 RMS"], decimals=0, shows_every_reading=True
        )
        first = [
            r for r in rows[: rows.index(next(r for r in rows[1:] if r[0]))]
        ]
        hdm = [(r[5], r[4]) for r in first if r[2] == "HDm"]
        hdc = [(r[5], r[4]) for r in first if r[2] == "HDc"]
        self.assertEqual(
            hdm[:3],
            [
                ("2000-01-03 17:49", "2"),
                ("2000-01-03 15:49", "1"),
                ("2000-01-03 13:49", "2"),
            ],
        )
        self.assertEqual(
            hdc[:3],
            [
                ("2000-01-03 17:49", "-5"),
                ("2000-01-03 15:49", "-5"),
                ("2000-01-03 13:49", "-5"),
            ],
        )
        self.assertGreaterEqual(len(hdm), 5)
        latest = table_rows(rd, ["HDm"], decimals=0)
        self.assertEqual([r[4] for r in latest if r[0] == "YM-7001-01"], ["2"])


if __name__ == "__main__":
    unittest.main()
