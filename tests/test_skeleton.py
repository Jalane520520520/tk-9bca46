import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from docx import Document

from spm_report.cli import generate
from spm_report.collect import latest_only, table_rows
from spm_report.config import ReportConfig, load_report
from spm_report.model import Reading
from spm_report.sources.mock import MockSource
from spm_report.sources.sql import (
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


if __name__ == "__main__":
    unittest.main()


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
            self.assertIsNone(auth.init_admin(path=p))


class WebFlowTest(unittest.TestCase):
    def test_login_and_generate(self):
        import http.client
        import threading
        import urllib.parse

        from docx import Document

        from spm_report import auth, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web.STATE["settings"].output_dir = Path(d)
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


class DemoFeaturesTest(unittest.TestCase):
    def test_decimals(self):
        from spm_report.render_report import fmt2

        self.assertEqual(fmt2(-18.7, 2), "-18.70")
        self.assertEqual(fmt2(-18.7, 0), "-19")
        self.assertEqual(fmt2(-25.4, 0), "-25")
        self.assertEqual(fmt2(-16.0, 0), "-16")
        self.assertEqual(fmt2(-0.4, 0), "0")
        self.assertEqual(fmt2(-0.004, 2), "0.00")
        self.assertEqual(fmt2(-0.0001, 2), "0.00")
        self.assertEqual(fmt2(None, 0), "—")

    def test_web_admin_and_decimals(self):
        import http.client
        import threading
        import urllib.parse

        from docx import Document

        from spm_report import auth, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()

            def req(method, path, form=None, cookie=""):
                c = http.client.HTTPConnection("127.0.0.1", port)
                body = urllib.parse.urlencode(form or {}, doseq=True)
                c.request(
                    method,
                    path,
                    body if form is not None else None,
                    {
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Cookie": cookie,
                    },
                )
                r = c.getresponse()
                return (
                    r.status,
                    (r.getheader("Set-Cookie") or "").split(";")[0],
                    r.read().decode("utf-8"),
                )

            try:
                _, ck, home = req(
                    "POST", "/login", {"user": "admin", "password": "pw-123456"}
                )
                self.assertIn(
                    "D-00001　测试<span data-m='D-00001'>无数据</span>", home
                )
                self.assertNotIn("value='D-00001' checked", home)
                self.assertIn("账号管理", home)
                req(
                    "POST",
                    "/generate",
                    {
                        "db": "BONM",
                        "machine": ["YM-7001"],
                        "item": ["HDm", "HDc", "速度 RMS"],
                        "decimals": "0",
                    },
                    ck,
                )
                doc = Document(str(next(Path(d).glob("报告_*.docx"))))
                text = "\n".join(
                    c.text
                    for t in doc.tables
                    for row in t.rows
                    for c in row.cells
                )
                self.assertIn("-19", text)
                self.assertNotIn("-18.70", text)
                self.assertNotIn("0.02", text)
                st, _, h = req(
                    "POST",
                    "/admin/save",
                    {"name": "admin", "new": "new-654321"},
                    ck,
                )
                self.assertEqual(st, 403)
                self.assertIn("请输入您的密码", h)
                self.assertEqual(auth.verify("admin", "pw-123456"), "admin")
                self.assertIn("name='new' value='new-654321'", h)
                _, _, h = req("GET", "/admin?edit=admin", cookie=ck)
                self.assertIn("action=/admin/save", h)
                self.assertNotIn("请输入您的密码", h)
                _, _, h = req(
                    "POST",
                    "/admin/save",
                    {
                        "name": "admin",
                        "new": "new-654321",
                        "confirm_pw": "wrong",
                    },
                    ck,
                )
                self.assertIn("密码不对", h)
                self.assertEqual(auth.verify("admin", "pw-123456"), "admin")
                st, _, h = req(
                    "POST",
                    "/admin/save",
                    {
                        "name": "admin",
                        "new": "new-654321",
                        "confirm_pw": "pw-123456",
                    },
                    ck,
                )
                self.assertIn("密码已保存", h)
                self.assertIn("2 小时内无需重复验证", h)
                self.assertIsNone(auth.verify("admin", "pw-123456"))
                self.assertEqual(auth.verify("admin", "new-654321"), "admin")
                req(
                    "POST",
                    "/admin/adduser",
                    {"name": "xianchang", "password": "op-123456"},
                    ck,
                )
                _, ck2, home2 = req(
                    "POST",
                    "/login",
                    {"user": "xianchang", "password": "op-123456"},
                )
                self.assertNotIn("账号管理", home2)
                st, _, _ = req("GET", "/admin", cookie=ck2)
                self.assertEqual(st, 403)
                st, _, _ = req(
                    "POST",
                    "/admin/adduser",
                    {"name": "x2", "password": "123456789"},
                    ck2,
                )
                self.assertEqual(st, 403)
            finally:
                httpd.shutdown()
                auth.USERS_PATH = auth.ROOT / "users.json"


def tiny_png(w=1, h=1):
    import struct
    import zlib

    def chunk(t, data):
        return (
            struct.pack(">I", len(data))
            + t
            + data
            + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\x00" + b"\xff\x00\x00" * w) * h))
        + chunk(b"IEND", b"")
    )


class MeetingChangesTest(unittest.TestCase):
    def _report(self, d, **kw):
        from docx import Document

        from spm_report.config import load_report
        from spm_report.render_report import build_report
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        out = build_report(
            [(m, s.readings("BONM", m))],
            load_report(),
            Path(d) / "r.docx",
            **kw,
        )
        return Document(str(out))

    def test_title_thresholds_alarm_column_footer(self):
        with tempfile.TemporaryDirectory() as d:
            doc = self._report(
                d,
                title="某某公司振动报告",
                thresholds={
                    "HDm": {"正常": -30, "预警": -25, "停机": -20},
                    "速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2},
                },
            )
            body = "\n".join(p.text for p in doc.paragraphs)
            cells = [
                c.text for t in doc.tables for r in t.rows for c in r.cells
            ]
            self.assertIn("某某公司振动报告", body)
            self.assertTrue(
                any(
                    "速度 RMS（mm/sec）：正常 2.80　预警 4.50　停机 7.20" in c
                    for c in cells
                )
            )
            self.assertIn("测量技术", cells)
            self.assertNotIn("项目", cells)
            self.assertIn("-18.70 \u26a0", cells)
            self.assertFalse(any("！" in c or "!" in c for c in cells))
            self.assertIn("0.02", cells)
            foot = "\n".join(p.text for p in doc.sections[0].footer.paragraphs)
            self.assertNotIn("工作负责人", foot)
            self.assertEqual(body.count("工作负责人"), 1)
            self.assertEqual(body.count("工　　况"), 1)
            self.assertIn("当班值长", doc.paragraphs[-1].text)
            head = [p.text for p in doc.sections[0].header.paragraphs]
            self.assertEqual(len(head), 3)
            self.assertIn('w:instr="PAGE"', doc.sections[0].header._element.xml)
            self.assertTrue(
                head[1].startswith("打印时间：")
                and head[2] == "数据来源：SPM Condmaster Ruby"
            )

    def test_picture_8cm(self):
        import dataclasses

        from docx import Document
        from docx.shared import Cm

        from spm_report import render_report
        from spm_report.config import load_report
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        for (w, h), check in [((40, 20), "wide"), ((10, 40), "tall")]:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "YM-7001.png").write_bytes(tiny_png(w, h))
                cfg = dataclasses.replace(load_report(), picture_dir=Path(d))
                out = render_report.build_report(
                    [(m, s.readings("BONM", m))], cfg, Path(d) / "r.docx"
                )
                shape = Document(str(out)).inline_shapes[0]
                if check == "wide":
                    self.assertEqual(shape.width, Cm(8))
                else:
                    self.assertLessEqual(shape.height, Cm(6.5))
                    self.assertLess(shape.width, Cm(8))

    def test_web_upload_and_settings_saved(self):
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, config, ui_settings, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            ui_settings.PATH = Path(d) / "ui.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = web.load_report
            import dataclasses

            web.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            web.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(
                    method,
                    path,
                    body=None,
                    ctype="application/x-www-form-urlencoded",
                    cookie="",
                ):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    c.request(
                        method,
                        path,
                        body,
                        {"Content-Type": ctype, "Cookie": cookie},
                    )
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, home = req(
                    "POST",
                    "/login",
                    urllib.parse.urlencode(
                        {"user": "admin", "password": "pw-123456"}
                    ),
                )
                self.assertIn("报告表头", home)
                self.assertIn("测点图", home)
                b = "----x"
                body = (
                    (
                        f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\nYM-7001\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="布置图.png"\r\n'
                        f"Content-Type: image/png\r\n\r\n"
                    ).encode()
                    + tiny_png()
                    + f"\r\n--{b}--\r\n".encode()
                )
                st, _, h = req(
                    "POST",
                    "/pictures/upload",
                    body,
                    f"multipart/form-data; boundary={b}",
                    ck,
                )
                self.assertIn("YM-7001 的测点图已保存", h)
                self.assertEqual(
                    (Path(d) / "pics" / "db-" / "YM-7001.png").read_bytes(),
                    tiny_png(),
                )
                bad = body.replace(tiny_png(), b"not an image")
                _, _, h3 = req(
                    "POST",
                    "/pictures/upload",
                    bad,
                    f"multipart/form-data; boundary={b}",
                    ck,
                )
                self.assertIn("不是有效的图片", h3)
                body2 = body.replace(b"YM-7001\r\n", b"../evil\r\n")
                _, _, h2 = req(
                    "POST",
                    "/pictures/upload",
                    body2,
                    f"multipart/form-data; boundary={b}",
                    ck,
                )
                self.assertIn("未找到该设备", h2)
                form = {
                    "db": "BONM",
                    "machine": ["YM-7001"],
                    "item": ["HDm"],
                    "decimals": "2",
                    "title": "新表头",
                    "th|速度 RMS|停机": "9",
                    "th|HDm|停机": "",
                }
                req(
                    "POST",
                    "/generate",
                    urllib.parse.urlencode(form, doseq=True),
                    cookie=ck,
                )
                saved = ui_settings.load()
                self.assertEqual(saved["title"], "新表头")
                self.assertEqual(saved["thresholds"]["速度 RMS"], {"停机": 9.0})
            finally:
                httpd.shutdown()
                web.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"
                ui_settings.PATH = config.ROOT / "ui_settings.json"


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
        from spm_report.web import in_period

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        rd = s.readings("BONM", m)
        rows = table_rows(
            in_period(rd, dt.date(2000, 1, 1), dt.date(2000, 12, 31)), ["HDm"]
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
            in_period(rd, dt.date(2000, 1, 1), dt.date(2000, 12, 31)),
            [lb for lb, _ in ITEMS],
            every=True,
        )
        self.assertFalse(
            any("异常" in c or "无数据" in c for row in everything for c in row)
        )

    def test_every_measurement_in_period(self):
        import datetime as dt

        from spm_report.render_report import table_rows
        from spm_report.sources.csvdump import CsvSource
        from spm_report.web import in_period

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        rd = in_period(
            s.readings("BONM", m), dt.date(2000, 1, 3), dt.date(2000, 1, 3)
        )
        rows = table_rows(
            rd, ["HDm", "HDc", "速度 RMS"], decimals=0, every=True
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
        from spm_report.sources.csvdump import CsvSource
        from spm_report.web import in_period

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
                        s.readings("BONM", ms[n]), *(period or (None, None))
                    ),
                )
                for n in nos
            ]
            return sum(
                n
                for _, n in estimate_report_pages(
                    devs, cfg, items, 2, th, period is not None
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
        from spm_report import web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        form = {
            "db": ["BONM"],
            "machine": ["YM-7001", "YM-7001A", "PG-7006"],
            "item": ["HDm", "HDc", "速度 RMS", "HDrp"],
        }
        got = web.estimate_text(form)
        self.assertEqual(got["total"], 4)
        self.assertIn("预计 4 页", got["text"])
        self.assertIn("YM-7001A 2 页", got["text"])
        self.assertFalse(got["warn"])
        self.assertEqual(
            web.estimate_text({"db": ["BONM"]})["text"],
            "预计页数：请至少选择一台设备和一个测量值",
        )
        old = web.PAGE_WARN
        try:
            web.PAGE_WARN = 2
            got = web.estimate_text(form)
            self.assertTrue(got["warn"])
            self.assertIn("超过 2 页", got["text"])
        finally:
            web.PAGE_WARN = old


class Oct10EveningTest(unittest.TestCase):
    def _web(self):
        from spm_report import web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        return web

    def test_technique_names_come_from_database(self):
        web = self._web()
        src = web.STATE["source"]
        names = src.techniques("BONM")
        self.assertEqual(names[2], "1000 Hz, 1600 线数，振动速度")
        self.assertEqual(sorted(names), [1, 2, 3, 4])
        page = web.main_page(("admin", "admin")).decode("utf-8")
        for n in names.values():
            self.assertIn(n, page)
        self.assertIn("<b>冲击脉冲</b>", page)
        src.tech = [
            dict(r, TechName="改过的名字") if r["AssInt"] == "1" else r
            for r in src.tech
        ]
        src.tech.append({"AssInt": "9", "TechName": "现场新加的技术"})
        page = web.main_page(("admin", "admin")).decode("utf-8")
        self.assertRegex(
            page,
            "<b>冲击脉冲</b> <span>（6 项）</span> <small[^>]*>[^<]*改过的名字",
        )
        self.assertIn("现场新加的技术", page)

    def test_picture_box_fixed_and_common_formats(self):
        import dataclasses
        import shutil
        import subprocess

        import pymupdf
        from docx import Document
        from docx.shared import Cm

        from spm_report.config import load_report
        from spm_report.render_report import BOX_H, BOX_W, build_report
        from spm_report.render_word import PICTURE_EXTS
        from spm_report.sources.csvdump import CsvSource

        self.assertTrue(
            {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"}
            <= set(PICTURE_EXTS)
        )
        if not shutil.which("sips"):
            self.skipTest("换图片格式要用 macOS 的 sips")
        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        done = 0
        with tempfile.TemporaryDirectory() as d:
            for shape, (w, h) in {
                "tall": (300, 900),
                "wide": (1600, 300),
            }.items():
                for fmt, ext in [
                    ("png", ".png"),
                    ("jpeg", ".jpg"),
                    ("bmp", ".bmp"),
                    ("gif", ".gif"),
                    ("tiff", ".tif"),
                ]:
                    folder = Path(d) / f"{shape}_{fmt}"
                    folder.mkdir()
                    src = folder / "src.png"
                    pm = pymupdf.Pixmap(
                        pymupdf.csRGB, pymupdf.IRect(0, 0, w, h)
                    )
                    pm.set_rect(pm.irect, (120, 160, 200))
                    pm.save(str(src))
                    subprocess.run(
                        [
                            "sips",
                            "-s",
                            "format",
                            fmt,
                            str(src),
                            "--out",
                            str(folder / f"YM-7001{ext}"),
                        ],
                        check=True,
                        capture_output=True,
                    )
                    src.unlink()
                    cfg = dataclasses.replace(load_report(), picture_dir=folder)
                    doc = Document(
                        str(
                            build_report(
                                [(m, s.readings("BONM", m))],
                                cfg,
                                folder / "r.docx",
                            )
                        )
                    )
                    self.assertEqual(len(doc.inline_shapes), 1, (shape, fmt))
                    pic = doc.inline_shapes[0]
                    self.assertLessEqual(pic.width, Cm(BOX_W) + 1)
                    self.assertLessEqual(pic.height, Cm(BOX_H) + 1)
                    pf = (
                        doc.tables[0]
                        .rows[0]
                        .cells[0]
                        .paragraphs[0]
                        .paragraph_format
                    )
                    total = pic.height + pf.space_before + pf.space_after
                    self.assertAlmostEqual(
                        total / Cm(1), BOX_H, places=2, msg=(shape, fmt)
                    )
                    done += 1
        self.assertEqual(done, 10)


class WindowDesignTest(unittest.TestCase):
    def setUp(self):
        from spm_report import web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        self.web = web
        self.form = {
            "db": ["BONM"],
            "machine": ["YM-7001", "YM-7001A", "PG-7006"],
            "item": ["HDm", "HDc", "速度 RMS", "HDrp"],
            "period": ["latest"],
        }

    def test_preview_pages_match_word(self):
        d = self.web.preview_data(self.form)
        self.assertEqual(d["total"], 4)
        self.assertEqual(d["per"], {"YM-7001": 1, "YM-7001A": 2, "PG-7006": 1})
        sheets = d["html"].split("<div class=sheet")[1:]
        self.assertEqual(
            [
                s.count(">HDn<") + s.count(">mm/sec<") + s.count(">dB<")
                for s in sheets
            ],
            [24, 42, 10, 16],
        )
        self.assertEqual(
            [("当班值长" in s) for s in sheets], [False, False, False, True]
        )
        for n, s in enumerate(sheets, 1):
            self.assertIn(f"第 {n} 页", s)
            self.assertIn("数据来源：SPM Condmaster Ruby", s)
        self.assertEqual(sum("旋转机械振动测量报告" in s for s in sheets), 3)
        self.assertFalse(d["warn"])

    def test_preview_follows_choices_and_warns(self):
        one = self.web.preview_data(dict(self.form, machine=["PG-7006"]))
        self.assertEqual(one["total"], 1)
        self.assertEqual(self.web.preview_data({"db": ["BONM"]})["total"], 0)
        dated = dict(
            self.form,
            period=["latest"],
            date_from=["2000-01-01"],
            date_to=["2026-12-31"],
        )
        self.assertEqual(self.web.preview_data(dated)["total"], 4)
        ranged = self.web.preview_data(dict(dated, period=["range"]))
        self.assertGreater(
            ranged["html"].count(">HDn<"), one["html"].count(">HDn<")
        )
        old = self.web.PAGE_WARN
        try:
            self.web.PAGE_WARN = 2
            d = self.web.preview_data(self.form)
            self.assertTrue(d["warn"])
            self.assertIn("超过 2 页", d["text"])
        finally:
            self.web.PAGE_WARN = old

    def test_sidebar_order_and_login(self):
        page = self.web.main_page(("admin", "admin")).decode("utf-8")
        order = [
            page.index(f"<b>{t}</b>")
            for t in (
                "设备",
                "时间间隔",
                "测量值（可勾选）",
                "输出",
                "数据库",
                "高级选项",
            )
        ]
        self.assertEqual(order, sorted(order))
        self.assertEqual(page.count("<details open>"), 4)
        self.assertIn("id=preview", page)
        login = self.web.login_page().decode("utf-8")
        self.assertIn("name=user", login)
        self.assertIn("name=password", login)
        self.assertNotIn("admin", login)

    def test_admin_resets_other_password(self):
        import threading
        import urllib.error
        import urllib.parse
        import urllib.request

        from spm_report import auth

        old_path = auth.USERS_PATH if hasattr(auth, "USERS_PATH") else None  # noqa: F841
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "users.json"
            names = [
                n
                for n in dir(auth)
                if n.isupper() and isinstance(getattr(auth, n), Path)
            ]
            self.assertTrue(names, "auth 里没找到账号文件路径")
            saved = {n: getattr(auth, n) for n in names}
            for n in names:
                setattr(auth, n, path)
            try:
                auth.set_password("admin", "pw-123456", role="admin")
                auth.set_password("zhang", "old-111111", role="operator")
                httpd = self.web.ThreadingHTTPServer(
                    ("127.0.0.1", 0), self.web.Handler
                )
                threading.Thread(
                    target=httpd.serve_forever, daemon=True
                ).start()
                base = f"http://127.0.0.1:{httpd.server_address[1]}"

                def post(path_, form, cookie=""):
                    req = urllib.request.Request(
                        base + path_,
                        data=urllib.parse.urlencode(form, doseq=True).encode(),
                        headers={"Cookie": cookie},
                    )
                    try:
                        r = urllib.request.urlopen(req)
                        return (
                            r.status,
                            r.headers.get("Set-Cookie", ""),
                            r.read().decode("utf-8"),
                        )
                    except urllib.error.HTTPError as e:
                        return e.code, "", e.read().decode("utf-8")

                _, ck, _ = post(
                    "/login", {"user": "admin", "password": "pw-123456"}
                )
                ck = ck.split(";")[0]
                st, _, _ = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "zhang", "new": "new-222222"},
                    ck,
                )
                self.assertEqual(st, 403)
                self.assertEqual(auth.verify("zhang", "old-111111"), "operator")
                st, _, h = post(
                    "/admin/save",
                    {
                        "name": "zhang",
                        "newname": "zhang",
                        "new": "new-222222",
                        "confirm_pw": "pw-123456",
                    },
                    ck,
                )
                self.assertIn("zhang：密码已保存", h)
                self.assertEqual(auth.verify("zhang", "new-222222"), "operator")
                self.assertIsNone(auth.verify("zhang", "old-111111"))
                _, _, h = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "zhang", "new": "123"},
                    ck,
                )
                self.assertIn("至少 6 位", h)
                _, ck2, _ = post(
                    "/login", {"user": "zhang", "password": "new-222222"}
                )
                ck2 = ck2.split(";")[0]
                st, _, _ = post(
                    "/admin/save", {"name": "admin", "new": "hack-999999"}, ck2
                )
                self.assertEqual(st, 403)
                st, _, _ = post(
                    "/admin/save",
                    {
                        "name": "admin",
                        "new": "hack-999999",
                        "confirm_pw": "new-222222",
                    },
                    ck2,
                )
                self.assertEqual(st, 403)
                _, _, h = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "admin", "new": ""},
                    ck,
                )
                self.assertIn("已存在", h)
                _, _, h = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "现场一", "new": ""},
                    ck,
                )
                self.assertIn("账号名改成 现场一", h)
                self.assertEqual(
                    auth.verify("现场一", "new-222222"), "operator"
                )
                self.assertIsNone(auth.verify("zhang", "new-222222"))
                st, _, _ = post(
                    "/admin/adduser",
                    {"name": "x", "password": "123456789"},
                    ck2,
                )
                self.assertNotEqual(st, 200)
                _, _, h = post("/admin/delete", {"name": "admin"}, ck)
                self.assertIn("无法删除", h)
                _, _, h = post("/admin/delete", {"name": "现场一"}, ck)
                self.assertIn("已删除 现场一", h)
                self.assertNotIn("现场一", auth.load()["users"])
                self.assertEqual(list(auth.load()["users"]), ["admin"])
                httpd.shutdown()
            finally:
                for n, v in saved.items():
                    setattr(auth, n, v)


class Oct11DesignsTest(unittest.TestCase):
    def _web(self):
        from spm_report import web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        return web

    def test_time_switch_filters_by_minute(self):
        import datetime as dt

        web = self._web()
        s = web.STATE["source"]
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        times = lambda rd: sorted({r.measured_at for r in rd if r.measured_at})
        day = dt.date(2000, 1, 3)
        whole = times(web.in_period(s.readings("BONM", m), day, day))
        self.assertIn(11, {t.hour for t in whole})
        part = times(
            web.in_period(
                s.readings("BONM", m), day, day, dt.time(9, 49), dt.time(9, 49)
            )
        )
        self.assertTrue(part)
        self.assertEqual({(t.hour, t.minute) for t in part}, {(9, 49)})
        self.assertLess(len(part), len(whole))
        form = {
            "db": ["BONM"],
            "machine": ["YM-7001"],
            "item": ["HDm"],
            "period": ["range"],
            "date_from": ["2000-01-03"],
            "date_to": ["2000-01-03"],
            "time_from": ["09:49"],
            "time_to": ["09:49"],
        }
        off, _ = web.selection(form)
        on, _ = web.selection(dict(form, with_time=["1"]))
        self.assertEqual(times(off[0][0][1]), whole)
        self.assertEqual(times(on[0][0][1]), part)
        bad, why = web.selection(
            dict(form, with_time=["1"], time_from=["10:00"])
        )
        self.assertIsNone(bad)
        self.assertIn("开始时间", why)
        same, _ = web.selection(
            dict(form, with_time=["1"], time_from=["949"], time_to=["9:49"])
        )
        self.assertEqual(times(same[0][0][1]), part)
        bad, why = web.selection(dict(form, with_time=["1"], time_to=["25:61"]))
        self.assertIsNone(bad)
        self.assertIn("24 小时制", why)

    def test_window_has_switch_thumbs_and_groups(self):
        import dataclasses

        web = self._web()
        page = web.main_page(("admin", "admin")).decode("utf-8")
        self.assertIn("name=with_time", page)
        self.assertIn("name=time_from", page)
        self.assertNotIn(
            "type=time", page
        )  # 浏览器的时间框会按电脑语言显示上午/下午（用户 11-26：只要 24 小时）
        self.assertNotIn("flatpickr", page)
        self.assertIn("imask", page.lower())
        self.assertIn(
            "IMask(element, {", page
        )  # 官方 guide 的调用法（全局 IMask 就是函数，没有 IMask.default）
        self.assertIn("mask: 'HH:MM'", page)
        self.assertIn("from: 0, to: 23, maxLength: 2", page)
        self.assertIn("from: 0, to: 59, maxLength: 2", page)
        self.assertNotIn("href=/pictures", page)
        self.assertEqual(
            page.count("class='thumb"),
            len(web.STATE["source"].list_machines("BONM")),
        )
        self.assertNotIn("<div class=grp>", page)
        src = web.STATE["source"]
        real = src.list_machines
        src.list_machines = lambda db: [
            dataclasses.replace(m, group="甲装置" if i < 2 else "乙装置")
            for i, m in enumerate(real(db))
        ]
        try:
            page = web.main_page(("admin", "admin")).decode("utf-8")
        finally:
            del src.list_machines
        self.assertEqual(page.count("<div class=grp>"), 2)
        self.assertLess(page.index("甲装置"), page.index("YM-7001"))
        self.assertLess(page.index("YM-7001A"), page.index("乙装置"))

    def test_picture_uploaded_from_the_window(self):
        import dataclasses
        import http.client
        import json
        import threading
        import urllib.parse

        from spm_report import auth, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = web.load_report
            web.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, body=None, headers=None):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    c.request(method, path, body, headers or {})
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, home = req(
                    "POST",
                    "/login",
                    urllib.parse.urlencode(
                        {"user": "admin", "password": "pw-123456"}
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertIn("data-no='YM-7001' title=选测点图>＋</em>", home)
                b = "----x"
                db = web.STATE["source"].list_databases()[0]
                body = (
                    (
                        f'--{b}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{db}\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\nYM-7001\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                        f"Content-Type: image/png\r\n\r\n"
                    ).encode()
                    + tiny_png()
                    + f"\r\n--{b}--\r\n".encode()
                )
                hd = {
                    "Content-Type": f"multipart/form-data; boundary={b}",
                    "Cookie": ck,
                    "X-Inline": "1",
                }
                _, _, h = req("POST", "/pictures/upload", body, hd)
                self.assertEqual(
                    json.loads(h),
                    {
                        "ok": True,
                        "text": "YM-7001 的测点图已保存",
                        "show": True,
                    },
                )
                self.assertEqual(
                    (
                        Path(d) / "pics" / f"db-{db}" / "YM-7001.png"
                    ).read_bytes(),
                    tiny_png(),
                )
                _, _, h = req(
                    "POST",
                    "/pictures/upload",
                    body.replace(tiny_png(), b"not an image"),
                    hd,
                )
                self.assertEqual(json.loads(h)["ok"], False)
                _, _, home = req("GET", "/", None, {"Cookie": ck})
                self.assertIn("class='thumb has' data-no='YM-7001'", home)
            finally:
                httpd.shutdown()
                web.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"

    def test_picture_for_device_in_second_database(self):
        import dataclasses
        import http.client
        import json
        import threading
        import urllib.parse

        from spm_report import auth, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = web.load_report
            web.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("mock", port=0, open_browser=False)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, body=None, headers=None):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    c.request(method, path, body, headers or {})
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read(),
                    )

                _, ck, home = req(
                    "POST",
                    "/login",
                    urllib.parse.urlencode(
                        {"user": "admin", "password": "pw-123456"}
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(
                    web.STATE["source"].list_databases()[1], "BONM"
                )
                self.assertIn("accept='image/*'", home.decode("utf-8"))
                b = "----x"
                body = (
                    (
                        f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\nYM-7001\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                        f"Content-Type: image/png\r\n\r\n"
                    ).encode()
                    + tiny_png()
                    + f"\r\n--{b}--\r\n".encode()
                )
                hd = {
                    "Content-Type": f"multipart/form-data; boundary={b}",
                    "Cookie": ck,
                    "X-Inline": "1",
                }
                _, _, h = req("POST", "/pictures/upload", body, hd)
                self.assertEqual(
                    json.loads(h),
                    {
                        "ok": True,
                        "text": "YM-7001 的测点图已保存",
                        "show": True,
                    },
                )
                st, _, img = req(
                    "GET", "/picture?m=YM-7001", None, {"Cookie": ck}
                )
                self.assertEqual((st, img), (200, tiny_png()))
            finally:
                httpd.shutdown()
                web.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"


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
        from spm_report import render_report, web

        counts, alone = render_report.paginate_device(38, 1, last=True)
        self.assertEqual((counts, alone), ([38], True))
        self.assertEqual(
            render_report.paginate_device(36, 1, last=True), ([36], False)
        )
        self.assertAlmostEqual(web.END_TOP + 0.76 * 2 + 0.37, 27.84, places=1)


class OperatorOnlyReportsTest(unittest.TestCase):
    def test_operator_window_and_server_refusals(self):
        import dataclasses
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, ui_settings, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            old_ui = ui_settings.PATH
            ui_settings.PATH = Path(d) / "ui.json"
            auth.set_password("admin", "pw-123456", role="admin")
            auth.set_password("op", "op-123456", role="operator")
            web.Handler.open_after = False
            orig_load = web.load_report
            web.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            web.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, form=None, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = (
                        urllib.parse.urlencode(form or {}, doseq=True)
                        if form is not None
                        else None
                    )
                    c.request(
                        method,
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
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck_a, home_a = req(
                    "POST", "/login", {"user": "admin", "password": "pw-123456"}
                )
                _, ck, home = req(
                    "POST", "/login", {"user": "op", "password": "op-123456"}
                )
                for word in (
                    "高级选项",
                    "报告表头",
                    "<b>数据库</b>",
                    "class='thumb",
                    "账号管理",
                ):
                    self.assertIn(word, home_a)
                    self.assertNotIn(word, home)
                self.assertIn("name=db value='BONM'", home)
                self.assertIn("name=machine", home)
                title0 = ui_settings.load()["title"]
                st, _, h = req(
                    "POST",
                    "/generate",
                    {
                        "db": "BONM",
                        "machine": ["YM-7001"],
                        "item": ["HDm"],
                        "title": "被改的表头",
                        "th|HDm|停机": "1",
                        "decimals": "0",
                    },
                    ck,
                )
                self.assertIn("已生成", h)
                self.assertEqual(ui_settings.load()["title"], title0)
                self.assertEqual(
                    ui_settings.load()["thresholds"].get("HDm", {}).get("停机"),
                    None,
                )
                self.assertEqual(req("GET", "/pictures", cookie=ck)[0], 403)
                self.assertEqual(
                    req("POST", "/pictures/upload", {"machine": "YM-7001"}, ck)[
                        0
                    ],
                    403,
                )
                self.assertEqual(req("GET", "/pictures", cookie=ck_a)[0], 200)
            finally:
                httpd.shutdown()
                web.load_report = orig_load
                ui_settings.PATH = old_ui
                auth.USERS_PATH = auth.ROOT / "users.json"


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
        m = [x for x in s.list_machines("BONM") if x.no == "PG-7006"][0]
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
        every = rr.table_rows(rd + rd, ["速度 RMS"], every=True, thresholds=th)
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
                items=["HDm", "速度 RMS"],
                thresholds=th,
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
        from spm_report import web
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        form = {
            "db": ["BONM"],
            "machine": ["PG-7006"],
            "item": ["速度 RMS"],
            "period": ["latest"],
            "title": ["x"],
            "th|速度 RMS|预警": ["0.03"],
        }
        html_ = web.preview_data(form)["html"]
        self.assertEqual(html_.count(web.WARN_HTML), 4)
        self.assertIn("报警统计", html_)
        self.assertEqual(
            web.preview_data(dict(form, **{"th|速度 RMS|预警": [""]}))[
                "html"
            ].count(web.WARN_HTML),
            0,
        )


class PictureOnFirstPageOnlyTest(unittest.TestCase):
    def test_box_on_each_device_first_page(self):
        from docx import Document

        from spm_report import render_report as rr
        from spm_report import web
        from spm_report.config import load_report, load_settings
        from spm_report.sources import make_source
        from spm_report.sources.csvdump import CsvSource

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
        self.assertEqual(rr.paginate_device(56, 1, box=False)[0], [56])
        self.assertEqual(rr.paginate_device(58, 1, box=False)[0], [57, 1])
        self.assertEqual(rr.paginate_device(56, 1)[0], [43, 13])
        web.STATE["settings"] = load_settings()
        web.STATE["source"] = make_source(web.STATE["settings"], "csv")
        html_ = web.preview_data(
            {
                "db": ["BONM"],
                "machine": [m.no for m in ms],
                "item": list(rr.DEFAULT_ITEMS),
                "period": ["latest"],
            }
        )["html"]
        self.assertEqual(html_.count("<div class=box"), 3)
        self.assertEqual(html_.count("设备编号："), 3)


class TrialAccountTest(unittest.TestCase):
    def test_expiry_clock_and_reinstall(self):
        import datetime as dt

        from spm_report import auth

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "users.json"
            self.assertTrue(auth.init_admin(path=p))
            auth.add_trial("试用", "try-123456", 3, path=p)
            u = auth.load(p)["users"]["试用"]
            self.assertEqual(auth.trial_left(u), dt.timedelta(days=3))
            t0 = dt.datetime(2026, 10, 15, 9, 0)
            self.assertEqual(auth.check_access("试用", t0, p, first=True), "")
            self.assertEqual(
                auth.check_access(
                    "试用", t0 + dt.timedelta(days=2, hours=23), p
                ),
                "",
            )
            self.assertIn(
                "试用期已结束",
                auth.check_access(
                    "试用", t0 + dt.timedelta(days=3, minutes=1), p
                ),
            )
            self.assertIn(
                "系统时间早于",
                auth.check_access("试用", t0 + dt.timedelta(days=1), p),
            )
            self.assertEqual(auth.check_access("admin", t0, p), "")
            self.assertEqual(
                auth.check_access("admin", t0 + dt.timedelta(days=4), p), ""
            )
            p.unlink()
            self.assertIsNone(auth.init_admin(path=p))
            self.assertEqual(auth.load(p)["users"], {})

    def test_trial_flow_in_window_and_report(self):
        import datetime as dt
        import http.client
        import threading
        import urllib.parse

        from docx import Document

        from spm_report import auth, web

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, form=None, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = (
                        urllib.parse.urlencode(form or {}, doseq=True)
                        if form is not None
                        else None
                    )
                    c.request(
                        method,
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
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, _ = req(
                    "POST", "/login", {"user": "admin", "password": "pw-123456"}
                )
                _, _, h = req("GET", "/admin?edit=%2B", cookie=ck)
                self.assertIn("试用 3 天", h)
                _, _, h = req(
                    "POST",
                    "/admin/adduser",
                    {
                        "name": "客户试用",
                        "password": "try-123456",
                        "trial": "3",
                        "confirm_pw": "pw-123456",
                    },
                    ck,
                )
                self.assertIn("已添加试用账号 客户试用（有效期 3 天", h)
                self.assertIn("试用 3 天，尚未登录", h)
                _, ckt, home = req(
                    "POST",
                    "/login",
                    {"user": "客户试用", "password": "try-123456"},
                )
                self.assertIn("name=machine", home)
                self.assertNotIn("高级选项", home)
                pv = web.preview_data(
                    {"db": ["BONM"], "machine": ["YM-7001"], "item": ["HDm"]},
                    trial=True,
                )["html"]
                self.assertIn("（试用版）", pv)
                _, _, h = req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ckt,
                )
                self.assertIn("已生成", h)
                doc = Document(str(next(Path(d).glob("报告_*.docx"))))
                head = "\n".join(
                    p.text for p in doc.sections[0].header.paragraphs
                )
                self.assertIn("数据来源：SPM Condmaster Ruby　（试用版）", head)
                self.assertEqual(len(doc.sections[0].header.paragraphs), 3)
                data = auth.load()
                data["users"]["客户试用"]["first_login"] = (
                    dt.datetime.now() - dt.timedelta(days=4)
                ).isoformat(timespec="seconds")
                auth.save(data)
                st, _, h = req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ckt,
                )
                self.assertEqual(st, 401)
                st, _, h = req(
                    "POST",
                    "/login",
                    {"user": "客户试用", "password": "try-123456"},
                )
                self.assertEqual(st, 403)
                self.assertIn("试用期已结束", h)
                _, _, h = req("GET", "/admin", cookie=ck)
                self.assertIn("试用期已结束", h)
                for f in Path(d).glob("报告_*.docx"):
                    f.unlink()
                req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ck,
                )
                doc = Document(str(next(Path(d).glob("报告_*.docx"))))
                self.assertNotIn(
                    "试用版",
                    "\n".join(
                        p.text for p in doc.sections[0].header.paragraphs
                    ),
                )
            finally:
                httpd.shutdown()
                auth.USERS_PATH = auth.ROOT / "users.json"


class DbConnectionTest(unittest.TestCase):
    def test_settings_saved_with_encrypted_password(self):
        from spm_report.config import (
            load_settings,
            save_db_settings,
            server_string,
        )

        self.assertEqual(server_string("远端", "10.1.2.3", ""), "10.1.2.3,1433")
        self.assertEqual(server_string("远端", "主机A", "1500"), "主机A,1500")
        self.assertEqual(
            server_string("本机", ".\\SQLEXPRESS"), ".\\SQLEXPRESS"
        )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.ini"
            p.write_text(
                "[数据源]\n类型 = mock\n输出文件夹 = out\n", encoding="utf-8"
            )
            save_db_settings(
                {
                    "模式": "远端",
                    "主机": "10.1.2.3",
                    "端口": "1433",
                    "登录方式": "sql",
                    "账号": "reader",
                    "密码": "S3cret!密码",
                    "数据库": "BONM, CNTV",
                },
                p,
            )
            raw = p.read_text(encoding="utf-8")
            self.assertNotIn("S3cret", raw)
            self.assertIn("输出文件夹 = out", raw)
            s = load_settings(p)
            self.assertEqual(
                (s.source, s.server, s.auth, s.user, s.password, s.databases),
                (
                    "sql",
                    "10.1.2.3,1433",
                    "sql",
                    "reader",
                    "S3cret!密码",
                    ["BONM", "CNTV"],
                ),
            )

    def test_window_test_then_save_admin_only(self):
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, config, web
        from spm_report.sources import sql as sqlmod

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            auth.set_password("op", "op-123456", role="operator")
            ini = Path(d) / "settings.ini"
            ini.write_text("[数据源]\n类型 = mock\n", encoding="utf-8")
            orig_load, orig_save, orig_test = (
                web.load_settings,
                web.save_db_settings,
                sqlmod.test_connection,
            )
            web.load_settings = lambda: config.load_settings(ini)
            web.save_db_settings = lambda v: config.save_db_settings(v, ini)
            seen = []

            def fake_test(s):
                seen.append((s.server, s.auth, s.user, s.password))
                if s.password != "right":
                    raise RuntimeError("登录失败：账号或密码错误")
                return ["BONM", "CNTV"]

            sqlmod.test_connection = fake_test
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, form=None, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = (
                        urllib.parse.urlencode(form or {}, doseq=True)
                        if form is not None
                        else None
                    )
                    c.request(
                        method,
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
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, home = req(
                    "POST", "/login", {"user": "admin", "password": "pw-123456"}
                )
                self.assertIn("href=/db", home)
                st, _, h = req("GET", "/db", cookie=ck)
                for word in (
                    "SQL 身份验证",
                    "Windows 身份验证",
                    "服务器名称或 IP",
                    "测试数据库连接",
                    "远端主机",
                    "本机",
                ):
                    self.assertIn(word, h)
                _, ckop, _ = req(
                    "POST", "/login", {"user": "op", "password": "op-123456"}
                )
                self.assertEqual(req("GET", "/db", cookie=ckop)[0], 403)
                self.assertEqual(
                    req("POST", "/db/test", {"host": "x"}, ckop)[0], 403
                )
                form = {
                    "mode": "远端",
                    "host": "10.1.2.3",
                    "port": "",
                    "auth": "sql",
                    "user": "reader",
                    "password": "wrong",
                }
                st, _, h = req("POST", "/db/save", form, ck)
                self.assertEqual(st, 409)
                _, _, h = req("POST", "/db/test", form, ck)
                self.assertIn("账号或密码错误", h)
                self.assertEqual(
                    seen[-1], ("10.1.2.3,1433", "sql", "reader", "wrong")
                )
                form["password"] = "right"
                _, _, h = req("POST", "/db/test", form, ck)
                self.assertIn("连接成功，2 个库", h)
                st, _, h = req(
                    "POST", "/db/save", dict(form, user="someone-else"), ck
                )
                self.assertEqual(st, 409)
                st, _, h = req("POST", "/db/save", dict(form, password=""), ck)
                self.assertIn("已保存", h)
                s = config.load_settings(ini)
                self.assertEqual(
                    (s.source, s.server, s.password, s.databases),
                    ("sql", "10.1.2.3,1433", "right", ["BONM", "CNTV"]),
                )
                self.assertNotIn("= right", ini.read_text(encoding="utf-8"))
            finally:
                httpd.shutdown()
                (
                    web.load_settings,
                    web.save_db_settings,
                    sqlmod.test_connection,
                ) = orig_load, orig_save, orig_test
                auth.USERS_PATH = auth.ROOT / "users.json"

    def test_missing_driver_is_explained(self):
        from spm_report.config import Settings
        from spm_report.sources.sql import test_connection

        try:
            import pyodbc  # noqa: F401

            self.skipTest("这台电脑装了 pyodbc")
        except ImportError:
            pass
        with self.assertRaises(RuntimeError) as e:
            test_connection(Settings(source="sql", server="x"))
        self.assertIn("缺少数据库组件", str(e.exception))
