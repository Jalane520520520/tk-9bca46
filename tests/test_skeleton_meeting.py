import tempfile
import unittest
from pathlib import Path

from tests import real_export
from tests.skeleton_support import tiny_png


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

        from spm_report import auth, web, web_state

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web_state.STATE["settings"].output_dir = Path(d)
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


class MeetingChangesTest(unittest.TestCase):
    def _report(self, d, **kw):
        from docx import Document

        from spm_report.config import load_report
        from spm_report.render_report import ReportOptions, build_report
        from spm_report.sources.csvdump import CsvSource

        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        out = build_report(
            [(m, s.readings("BONM", m))],
            load_report(),
            Path(d) / "r.docx",
            ReportOptions(**kw),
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

        from spm_report import auth, config, ui_settings, web, web_state
        from spm_report.render_word import find_picture

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            ui_settings.PATH = Path(d) / "ui.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = config.load_report
            import dataclasses

            config.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            web_state.STATE["settings"].output_dir = Path(d)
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
                # saved in the Machine's own Database, the folder the report reads it from
                saved_at = (
                    Path(d)
                    / "pics"
                    / f"db-{real_export.DATABASE}"
                    / "YM-7001.png"
                )
                self.assertEqual(saved_at.read_bytes(), tiny_png())
                self.assertEqual(
                    find_picture(
                        Path(d) / "pics", "YM-7001", real_export.DATABASE
                    ),
                    saved_at,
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
                config.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"
                ui_settings.PATH = config.ROOT / "ui_settings.json"


if __name__ == "__main__":
    unittest.main()
