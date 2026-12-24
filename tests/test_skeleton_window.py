import tempfile
import unittest
from pathlib import Path

from spm_report import render_layout, web_login, web_main_page
from tests.web_support import preview_data


class WindowDesignTest(unittest.TestCase):
    def setUp(self):
        from spm_report import web, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        self.web = web
        self.form = {
            "db": ["BONM"],
            "machine": ["YM-7001", "YM-7001A", "PG-7006"],
            "item": ["HDm", "HDc", "速度 RMS", "HDrp"],
            "period": ["latest"],
        }

    def test_a_limit_line_takes_a_row_off_the_first_page(self):
        """The first page of a Machine starts 0.504 cm lower for each line of limits (calibrated on Word,
        render_layout.LIMIT_LINE): 速度 RMS limits typed in move one row of YM-7001A to its second page."""
        limits = '{"": {"速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2}}}'
        d = preview_data(dict(self.form, th_all=[limits]))
        sheets = d["html"].split("<div class=sheet")[1:]
        self.assertEqual(self.rows_per_sheet(sheets), [24, 42, 10, 16])

    @staticmethod
    def rows_per_sheet(sheets):
        return [
            s.count(">HDn<") + s.count(">mm/sec<") + s.count(">dB<")
            for s in sheets
        ]

    def test_preview_pages_match_word(self):
        # a new install has no limits (ui_settings.DEFAULT_THRESHOLDS, ticket 48): no limit line, 43 rows fit
        d = preview_data(self.form)
        self.assertEqual(d["total"], 4)
        self.assertEqual(d["per"], {"YM-7001": 1, "YM-7001A": 2, "PG-7006": 1})
        sheets = d["html"].split("<div class=sheet")[1:]
        self.assertEqual(self.rows_per_sheet(sheets), [24, 43, 9, 16])
        self.assertEqual(
            [("当班值长" in s) for s in sheets], [False, False, False, True]
        )
        for n, s in enumerate(sheets, 1):
            self.assertIn(f"第 {n} 页", s)
            self.assertIn("数据来源：SPM Condmaster Ruby", s)
        self.assertEqual(sum("旋转机械振动测量报告" in s for s in sheets), 3)
        self.assertFalse(d["warn"])

    def test_preview_follows_choices_and_warns(self):
        one = preview_data(dict(self.form, machine=["PG-7006"]))
        self.assertEqual(one["total"], 1)
        self.assertEqual(preview_data({"db": ["BONM"]})["total"], 0)
        dated = dict(
            self.form,
            period=["latest"],
            date_from=["2000-01-01"],
            date_to=["2026-12-31"],
        )
        self.assertEqual(preview_data(dated)["total"], 4)
        ranged = preview_data(dict(dated, period=["range"]))
        self.assertGreater(
            ranged["html"].count(">HDn<"), one["html"].count(">HDn<")
        )
        old = render_layout.PAGE_WARN
        try:
            render_layout.PAGE_WARN = 2
            d = preview_data(self.form)
            self.assertTrue(d["warn"])
            self.assertIn("超过 2 页", d["text"])
        finally:
            render_layout.PAGE_WARN = old

    def test_sidebar_order_and_login(self):
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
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
        login = web_login.login_page().decode("utf-8")
        self.assertIn("name=user", login)
        self.assertIn("name=password", login)
        self.assertNotIn("admin", login)

    def test_admin_resets_other_password(self):
        import threading
        import urllib.error
        import urllib.parse
        import urllib.request

        from spm_report import auth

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
                auth.set_password("admin", "Pw-123456", role="admin")
                auth.set_password("zhang", "Old-111111", role="operator")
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
                    "/login", {"user": "admin", "password": "Pw-123456"}
                )
                ck = ck.split(";")[0]
                st, _, _ = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "zhang", "new": "New-222222"},
                    ck,
                )
                self.assertEqual(st, 403)
                self.assertEqual(auth.verify("zhang", "Old-111111"), "operator")
                st, _, h = post(
                    "/admin/save",
                    {
                        "name": "zhang",
                        "newname": "zhang",
                        "new": "New-222222",
                        "confirm_pw": "Pw-123456",
                    },
                    ck,
                )
                self.assertIn("zhang：密码已保存", h)
                self.assertEqual(auth.verify("zhang", "New-222222"), "operator")
                self.assertIsNone(auth.verify("zhang", "Old-111111"))
                _, _, h = post(
                    "/admin/save",
                    {"name": "zhang", "newname": "zhang", "new": "123"},
                    ck,
                )
                self.assertIn("密码不符合要求：至少 8 位", h)
                _, ck2, _ = post(
                    "/login", {"user": "zhang", "password": "New-222222"}
                )
                ck2 = ck2.split(";")[0]
                st, _, _ = post(
                    "/admin/save", {"name": "admin", "new": "Hack-999999"}, ck2
                )
                self.assertEqual(st, 403)
                st, _, _ = post(
                    "/admin/save",
                    {
                        "name": "admin",
                        "new": "Hack-999999",
                        "confirm_pw": "New-222222",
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
                    auth.verify("现场一", "New-222222"), "operator"
                )
                self.assertIsNone(auth.verify("zhang", "New-222222"))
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


class OperatorOnlyReportsTest(unittest.TestCase):
    def test_operator_window_and_server_refusals(self):
        import dataclasses
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, config, ui_settings, web, web_state

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            old_ui = ui_settings.PATH
            ui_settings.PATH = Path(d) / "ui.json"
            auth.set_password("admin", "Pw-123456", role="admin")
            auth.set_password("op", "Op-123456", role="operator")
            web.Handler.open_after = False
            orig_load = config.load_report
            config.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            web_state.STATE["settings"].output_dir = Path(d)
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
                    "POST", "/login", {"user": "admin", "password": "Pw-123456"}
                )
                _, ck, home = req(
                    "POST", "/login", {"user": "op", "password": "Op-123456"}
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
                _st, _, h = req(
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
                config.load_report = orig_load
                ui_settings.PATH = old_ui
                auth.USERS_PATH = auth.ROOT / "users.json"


if __name__ == "__main__":
    unittest.main()
