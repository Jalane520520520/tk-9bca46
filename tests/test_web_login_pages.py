import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    auth,
    ui_settings,
    web,
    web_admin,
    web_css,
    web_form,
    web_handler,
    web_login,
    web_state,
)
from spm_report._version import __version__
from spm_report.config import Settings
from tests.web_support import Web


class Pages(unittest.TestCase):
    def test_page_wraps_a_body_with_title_and_style(self):
        got = web_login.page("<p>x</p>", "标题").decode("utf-8")
        self.assertTrue(
            got.startswith(
                "<!doctype html><html lang=zh-CN><head><meta charset=utf-8><title>标题</title>"
            )
        )
        self.assertIn("<body class=''><p>x</p></body></html>", got)
        self.assertIn(web_css.CSS, got)
        self.assertNotIn(web_css.QUICK_CSS, got)
        self.assertIn(
            "<title>振动测量报告</title>", web_login.page("x").decode("utf-8")
        )

    def test_the_main_screen_gets_the_extra_style(self):
        got = web_login.page("x", cls="app").decode("utf-8")
        self.assertIn(web_css.QUICK_CSS, got)
        self.assertIn("<body class='app'>", got)

    def test_login_page(self):
        got = web_login.login_page().decode("utf-8")
        self.assertIn("<h1>振动测量报告</h1>", got)
        self.assertIn("action=/login", got)
        self.assertIn(f"版本 {__version__}", got)
        self.assertIn("href=/forgot>忘记管理员密码", got)
        self.assertIn("<body class='login'>", got)
        self.assertNotIn("class=err", got)
        self.assertNotIn("class=okmsg", got)

    def test_login_error_and_ok_messages_are_escaped(self):
        got = web_login.login_page(error="账号<b>错").decode("utf-8")
        self.assertIn("<div class=err>账号&lt;b&gt;错</div>", got)
        got = web_login.login_page(ok="已重设<i>").decode("utf-8")
        self.assertIn("<div class=okmsg>已重设&lt;i&gt;</div>", got)
        self.assertNotIn("class=err", got)
        both = web_login.login_page(error="e", ok="o").decode("utf-8")
        self.assertIn("class=okmsg", both)
        self.assertNotIn("class=err", both)

    def test_forgot_page_shows_the_machine_code(self):
        with mock.patch.object(web_login, "_machine", lambda: "AAAA-<1>"):
            got = web_login.forgot_page().decode("utf-8")
        self.assertIn("<h1>重设管理员密码</h1>", got)
        self.assertIn("机器码：<b>AAAA-&lt;1&gt;</b>", got)
        self.assertIn("action=/forgot", got)
        self.assertIn("href=/>返回登录", got)
        self.assertNotIn("class=err", got)
        with mock.patch.object(web_login, "_machine", lambda: "X"):
            self.assertIn(
                "<div class=err>证书 &lt;不对&gt;</div>",
                web_login.forgot_page("证书 <不对>").decode("utf-8"),
            )

    def test_forgot_page_says_so_when_the_machine_code_cannot_be_read(self):
        from spm_report import license as lic

        def unreadable():
            raise lic.PcCodeUnreadable(lic.M_UNREADABLE)

        with mock.patch.object(lic, "machine_code", unreadable):
            got = web_login.forgot_page().decode("utf-8")
        self.assertIn(lic.M_UNREADABLE, got)
        self.assertNotIn("机器码：<b></b>", got)
        self.assertIn("action=/forgot", got)

    def test_machine_code_comes_from_the_licence_module(self):
        from spm_report import license as lic

        with mock.patch.object(lic, "machine_code", lambda: "CCCC-3333"):
            self.assertEqual(web_login._machine(), "CCCC-3333")

    def test_setup_page(self):
        got = web_login.setup_page().decode("utf-8")
        self.assertIn("<h1>设置管理员密码</h1>", got)
        self.assertNotIn(
            "class=tip", got
        )  # the heading says it; the list says the rules
        self.assertIn("placeholder=管理员密码 autocomplete", got)
        self.assertIn("action=/setup", got)
        self.assertNotIn("class=err", got)
        self.assertIn(
            "<div class=err>两次不一样 &amp;</div>",
            web_login.setup_page("两次不一样 &").decode("utf-8"),
        )

    def test_back_to_get_rewrites_the_address_bar(self):
        body = b"<html><body>x</body></html>"
        for path, home in (
            ("/generate", "/"),
            ("/admin/save", "/admin"),
            ("/admin", "/admin"),
            ("/db/test", "/db"),
            ("/db", "/db"),
            ("/pictures/upload", "/pictures"),
            ("/pictures", "/pictures"),
            ("/administrator", "/"),
            ("/dbx", "/"),
            ("/x?next=/admin", "/"),
        ):
            with self.subTest(path):
                got = web_handler._back_to_get(path, body)
                self.assertEqual(
                    got,
                    f"<html><body>x<script>history.replaceState(null,'','{home}')</script></body></html>".encode(),
                )

    def test_back_to_get_without_a_body_tag_still_closes_the_page(self):
        got = web_handler._back_to_get("/generate", b"<html>x</html>")
        self.assertEqual(
            got,
            b"<html>x<script>history.replaceState(null,'','/')</script></html>",
        )

    def test_database_down_page(self):
        admin = web_login.db_down_page(
            ("admin", "admin"), "连不上 <库>"
        ).decode("utf-8")
        self.assertIn(
            "<h2>无法连接到数据库</h2><div class=err>连不上 &lt;库&gt;</div>",
            admin,
        )
        self.assertIn(
            "<a href=/>重试</a> · <a href=/db>修改数据库连接</a>", admin
        )
        op = web_login.db_down_page(("op", "operator"), "x").decode("utf-8")
        self.assertIn("<a href=/>重试</a>（请联系管理员检查数据库连接）", op)
        self.assertNotIn("/db", op)
        none = web_login.db_down_page(None, "x").decode("utf-8")
        self.assertIn("（请联系管理员检查数据库连接）", none)


class PostPagesResetTheAddress(unittest.TestCase):
    """A page sent back to a POST rewrites the address bar, so a refresh does not post again."""

    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        for target, name, value in (
            (auth, "USERS_PATH", folder / "users.json"),
            (web.Handler, "open_after", False),
        ):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.port = httpd.server_address[1]

    def post(self, path, form):
        connection = http.client.HTTPConnection("127.0.0.1", self.port)
        connection.request(
            "POST",
            path,
            urllib.parse.urlencode(form),
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        reply = connection.getresponse()
        answer = reply.status, reply.read().decode("utf-8")
        connection.close()
        return answer

    def test_a_wrong_login_sends_the_address_back_to_the_home_page(self):
        status, page = self.post(
            "/login", {"user": "admin", "password": "wrong"}
        )
        self.assertEqual(status, 401)
        self.assertIn("账号或密码错误", page)
        self.assertTrue(
            page.endswith(
                "<script>history.replaceState(null,'','/')</script></body></html>"
            ),
            page[-120:],
        )

    def test_setup_after_the_admin_is_set_sends_the_address_back_to_the_home_page(
        self,
    ):
        status, page = self.post(
            "/setup", {"new": "pw-654321", "confirm": "pw-654321"}
        )
        self.assertEqual(status, 200)
        self.assertIn("管理员密码已设置，请直接登录", page)
        self.assertTrue(
            page.endswith(
                "<script>history.replaceState(null,'','/')</script></body></html>"
            ),
            page[-120:],
        )


class DbForm(Web):
    def test_db_values_remote_and_local(self):
        got = web_admin.db_values(
            {
                "mode": ["远端"],
                "host": [" 10.0.0.5 "],
                "port": [" 1444 "],
                "auth": ["windows"],
                "user": [" sa "],
                "password": ["p w"],
            }
        )
        self.assertEqual(
            got,
            {
                "模式": "远端",
                "主机": "10.0.0.5",
                "端口": "1444",
                "登录方式": "windows",
                "账号": "sa",
                "密码": "p w",
            },
        )
        got = web_admin.db_values(
            {"mode": ["本机"], "host": [".\\SQLEXPRESS"], "port": ["1444"]}
        )
        self.assertEqual(
            got,
            {
                "模式": "本机",
                "主机": ".\\SQLEXPRESS",
                "端口": "",
                "登录方式": "sql",
                "账号": "",
                "密码": "",
            },
        )

    def test_remote_port_defaults_to_1433(self):
        self.assertEqual(
            web_admin.db_values({"mode": ["远端"], "host": ["h"]})["端口"],
            "1433",
        )
        self.assertEqual(web_admin.db_values({})["模式"], "本机")
        self.assertEqual(
            web_admin.db_values({"mode": ["其他"]})["模式"], "本机"
        )

    def test_an_empty_password_keeps_the_saved_one(self):
        self.assertEqual(web_admin.db_values({}, "old")["密码"], "old")
        self.assertEqual(
            web_admin.db_values({"password": [""]}, "old")["密码"], "old"
        )
        self.assertEqual(
            web_admin.db_values({"password": ["new"]}, "old")["密码"], "new"
        )
        self.assertEqual(
            web_admin.db_values({"password": [" new "]}, "old")["密码"], " new "
        )

    def test_other_auth_values_mean_sql(self):
        self.assertEqual(
            web_admin.db_values({"auth": ["x"]})["登录方式"], "sql"
        )
        self.assertEqual(
            web_admin.db_values({"auth": ["windows"]})["登录方式"], "windows"
        )

    def test_connection_page_defaults_to_this_machine_and_sql_login(self):
        got = web_admin.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机 checked>", got)
        self.assertIn("<input type=radio name=mode value=远端>", got)
        self.assertIn("<option value=sql selected>", got)
        self.assertIn("<option value=windows>", got)
        self.assertIn("value='1433'", got)
        self.assertIn(
            'formaction=/db/save disabled title="请先测试连接，连接成功后方可保存"',
            got,
        )
        self.assertNotIn("class=chip", got)

    def test_saving_is_allowed_only_after_a_good_test(self):
        got = web_admin.db_page(
            ("admin", "admin"), found=["库<1>", "库2"]
        ).decode("utf-8")
        self.assertIn("<button class=go formaction=/db/save>保存</button>", got)
        self.assertIn(
            "<span class=chip>库&lt;1&gt;</span><span class=chip>库2</span>",
            got,
        )
        self.assertIn("<label>能看到的库</label>", got)

    def test_page_shows_what_was_saved(self):
        web_state.STATE["settings"] = Settings(
            mode="远端",
            host="srv",
            port="1444",
            auth="windows",
            user="u<1>",
            password="x",
        )
        got = web_admin.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=远端 checked>", got)
        self.assertIn("name=host value='srv'", got)
        self.assertIn("name=port value='1444'", got)
        self.assertIn("<option value=windows selected>", got)
        self.assertIn("name=user value='u&lt;1&gt;'", got)
        self.assertIn("placeholder='已保存（留空则不修改）'", got)

    def test_typed_values_win_and_the_saved_password_hint_goes_away(self):
        web_state.STATE["settings"] = Settings(
            mode="远端", host="srv", password="x"
        )
        values = {
            "模式": "本机",
            "主机": "h",
            "端口": "",
            "登录方式": "sql",
            "账号": "a",
            "密码": "",
        }
        got = web_admin.db_page(("admin", "admin"), values).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机 checked>", got)
        self.assertNotIn("已保存（留空则不修改）", got)
        self.assertIn("name=host value='h'", got)

    def test_messages_on_the_page(self):
        got = web_admin.db_page(
            ("admin", "admin"), msg="已保存", error="连不上"
        ).decode("utf-8")
        self.assertIn("已保存", got)
        self.assertIn("连不上", got)

    def test_saved_server_without_a_mode_decides_local_or_remote(self):
        web_state.STATE["settings"] = Settings(server=".\\SQLEXPRESS")
        self.assertIn(
            "value=本机 checked",
            web_admin.db_page(("a", "admin")).decode("utf-8"),
        )
        web_state.STATE["settings"] = Settings(server="10.1.1.1,1433")
        self.assertIn(
            "value=远端 checked",
            web_admin.db_page(("a", "admin")).decode("utf-8"),
        )


class AdminSettings(Web):
    def test_title_and_numbers_are_saved_and_cleaned(self):
        got = json.dumps(
            {
                "": {"速度 RMS": {"正常": "1", "预警": "x", "停机": "3"}},
                "M-1": {"HDm": {"正常": "5"}},
            }
        )
        ui = web_form.save_admin_settings(
            {"title": ["\x01我的 表头 "], "th_all": [got]}
        )
        self.assertEqual(ui["title"], "我的 表头")
        saved = json.loads((self.tmp / "ui.json").read_text("utf-8"))
        self.assertEqual(saved["title"], "我的 表头")
        self.assertEqual(
            saved["thresholds"]["速度 RMS"], {"正常": 1.0, "停机": 3.0}
        )
        self.assertEqual(
            saved["db_device_thresholds"][""]["M-1"]["HDm"], {"正常": 5.0}
        )
        self.assertEqual(ui_settings.load()["title"], "我的 表头")

    def test_a_blank_title_is_saved_blank(self):
        web_form.save_admin_settings({"title": [""]})
        self.assertEqual(ui_settings.load()["title"], "")
        web_form.save_admin_settings({})
        self.assertEqual(ui_settings.load()["title"], "")


class LoginShells(Web):
    def test_the_reset_and_first_setup_pages_use_the_login_look(self):
        with mock.patch.object(web_login, "_machine", lambda: "AAAA"):
            self.assertIn(
                "<body class='login'>", web_login.forgot_page().decode("utf-8")
            )
            self.assertNotIn("XXXX", web_login.forgot_page().decode("utf-8"))
        self.assertIn(
            "<body class='login'>", web_login.setup_page().decode("utf-8")
        )
        self.assertNotIn("XXXX", web_login.setup_page().decode("utf-8"))

    def test_the_connection_page_titles_itself_and_shows_nothing_extra_by_default(
        self,
    ):
        got = web_admin.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<title>数据库连接</title>", got)
        self.assertIn("<b>数据库连接</b>", got)
        for absent in ("XXXX", "note ok", "note err", "能看到的库"):
            self.assertNotIn(absent, got)
        self.assertIn("placeholder=''", got)

    def test_a_remote_windows_login_marks_the_other_choices_as_not_chosen(self):
        web_state.STATE["settings"] = Settings(
            mode="远端", host="srv", port="1444", auth="windows"
        )
        got = web_admin.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机>", got)
        self.assertIn("<option value=sql>SQL 身份验证</option>", got)
        self.assertIn("<option value=windows selected>", got)

    def test_nothing_saved_and_no_server_means_this_machine_and_a_dotted_server_too(
        self,
    ):
        for server in ("", ".\\SQLEXPRESS"):
            web_state.STATE["settings"] = Settings(server=server)
            got = web_admin.db_page(("admin", "admin")).decode("utf-8")
            self.assertIn("value=本机 checked", got)
        web_state.STATE["settings"] = Settings(server="srv1")
        self.assertIn(
            "value=远端 checked",
            web_admin.db_page(("admin", "admin")).decode("utf-8"),
        )

    def test_the_saved_login_is_shown_only_when_a_mode_was_saved(self):
        web_state.STATE["settings"] = Settings(auth="windows")
        self.assertIn(
            "<option value=sql selected>",
            web_admin.db_page(("admin", "admin")).decode("utf-8"),
        )
        web_state.STATE["settings"] = Settings(mode="本机", auth="windows")
        self.assertIn(
            "<option value=windows selected>",
            web_admin.db_page(("admin", "admin")).decode("utf-8"),
        )

    def test_typed_values_come_back_and_the_saved_password_hint_goes_away(self):
        web_state.STATE["settings"] = Settings(password="x")
        values = {
            "模式": "远端",
            "主机": "h<1>",
            "端口": "",
            "登录方式": "sql",
            "账号": "u",
            "密码": "",
        }
        got = web_admin.db_page(("admin", "admin"), values).decode("utf-8")
        self.assertIn("name=host value='h&lt;1&gt;'", got)
        self.assertIn("name=port value='1433'", got)
        self.assertIn("placeholder=''", got)
        self.assertNotIn("已保存", got)

    def test_messages_show_only_when_given(self):
        got = web_admin.db_page(("admin", "admin"), msg="好", error="").decode(
            "utf-8"
        )
        self.assertIn("<p class='note ok'>好</p>", got)
        self.assertNotIn("note err", got)
        got = web_admin.db_page(("admin", "admin"), error="坏").decode("utf-8")
        self.assertIn("<p class='note err'>坏</p>", got)
        self.assertNotIn("note ok", got)


if __name__ == "__main__":
    unittest.main()
