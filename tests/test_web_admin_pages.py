import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sys
import urllib.request

from spm_report import (
    auth,
    render_report,
    web,
    web_admin,
    web_dbchoice,
    web_form,
)
from tests.real_export import DATABASE, MACHINE, RENAMED, SECOND
from tests.real_web import RealWeb
from tests.web_support import F, png, save_admin_limits


class AdminPage(RealWeb):
    ME = ("admin", "admin")
    USERS = {"admin": {"role": "admin"}, "o&p": {"role": "operator"}}

    def page(self, users=None, left=None, **kw):
        users = self.USERS if users is None else users
        with (
            mock.patch.object(auth, "load", lambda: {"users": users}),
            mock.patch.object(
                auth,
                "trial_left",
                lambda u: left if u.get("trial_days") else None,
            ),
        ):
            dialog = {
                k: kw.pop(k)
                for k in ("edit", "ask", "pending", "dialog_error", "values")
                if k in kw
            }
            user = kw.pop("user", self.ME)
            return web_admin.admin_page(
                user, dialog=web_admin.AdminDialog(**dialog), **kw
            ).decode("utf-8")

    def test_the_plain_page_lists_every_account_with_its_role_and_a_manage_link(
        self,
    ):
        got = self.page()
        self.assertIn(
            "<div class=ar><b>admin</b><span class=role>管理员 · 我</span>"
            "<span class=act><a href='/admin?edit=admin'>管理</a></span></div>",
            got,
        )
        self.assertIn(
            "<div class=ar><b>o&amp;p</b><span class=role>操作员</span>"
            "<span class=act><a href='/admin?edit=o%26p'>管理</a></span></div>",
            got,
        )
        self.assertIn("<div class=ar><b>admin</b>", got)
        self.assertIn(
            "<div class='ar new'><span class=act><a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div>",
            got,
        )
        self.assertIn("<b>账号管理</b>", got)
        self.assertIn("<h2>账号</h2><div class=card>", got)
        self.assertIn("<title>账号管理</title>", got)
        self.assertIn(
            "管理</a></span></div><div class='ar new'><span class=act>"
            "<a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div></div>",
            got,
        )
        self.assertTrue(
            got.endswith(
                "管理账号。操作员：仅可生成报告。</p></div></body></html>"
            )
        )

    def test_an_account_that_happens_to_be_called_xxxx_is_not_being_edited_by_default(
        self,
    ):
        got = self.page(dict(self.USERS, XXXX={"role": "operator"}))
        self.assertIn(
            "<div class=ar><b>XXXX</b><span class=role>操作员</span>", got
        )
        self.assertNotIn("class='ar ed'", got)

    def test_nothing_extra_is_shown_unless_asked_for(self):
        got = self.page()
        for absent in (
            "XXXX",
            "note ok",
            "note err",
            "class=badge",
            "class=ovl",
            "autofocus",
            "class=dlg",
            "class=del",
        ):
            self.assertNotIn(absent, got)

    def test_the_second_account_is_not_marked_as_me_and_the_first_is_not_an_operator(
        self,
    ):
        got = self.page(user=("o&p", "operator"))
        self.assertIn("<b>admin</b><span class=role>管理员</span>", got)
        self.assertIn("<b>o&amp;p</b><span class=role>操作员 · 我</span>", got)

    def test_a_trial_account_that_never_signed_in_shows_its_length(self):
        users = dict(self.USERS, t={"role": "operator", "trial_days": 3})
        got = self.page(users, left=datetime.timedelta(days=3))
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用 3 天，尚未登录</span>", got
        )

    def test_a_running_trial_shows_days_and_whole_hours_left(self):
        users = dict(
            self.USERS,
            t={
                "role": "operator",
                "trial_days": 7,
                "first_login": "2026-01-01T00:00:00",
            },
        )
        got = self.page(
            users,
            left=datetime.timedelta(days=2, hours=5, minutes=59, seconds=59),
        )
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用剩 2 天 5 小时</span>", got
        )
        got = self.page(users, left=datetime.timedelta(days=1, hours=10))
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用剩 1 天 10 小时</span>", got
        )

    def test_a_trial_with_under_an_hour_left_is_still_running_but_at_zero_it_is_over(
        self,
    ):
        users = dict(
            self.USERS,
            t={
                "role": "operator",
                "trial_days": 7,
                "first_login": "2026-01-01T00:00:00",
            },
        )
        got = self.page(users, left=datetime.timedelta(seconds=1))
        self.assertIn(
            "<span class=role>操作员 · 试用剩 0 天 0 小时</span>", got
        )
        got = self.page(users, left=datetime.timedelta(0))
        self.assertIn("<span class=role>操作员 · 试用期已结束</span>", got)
        got = self.page(users, left=datetime.timedelta(hours=-3))
        self.assertIn("<span class=role>操作员 · 试用期已结束</span>", got)

    def test_a_permanent_account_shows_no_trial_text(self):
        self.assertNotIn("试用", self.page(left=datetime.timedelta(days=1)))

    def test_the_page_shows_the_message_the_error_and_the_verified_badge_only_when_given(
        self,
    ):
        got = self.page(msg="已保存 <1>", error="出错 <2>", sudo=True)
        self.assertIn(
            "<p class='note ok'>已保存 &lt;1&gt;</p><p class='note err'>出错 &lt;2&gt;</p>",
            got,
        )
        self.assertIn(
            "<h2>账号</h2><div class=badge>身份已验证 · 2 小时内无需重复验证</div><div class=card>",
            got,
        )

    def test_editing_another_account_offers_rename_new_password_delete_and_cancel(
        self,
    ):
        got = self.page(edit="o&p")
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/save>"
            "<input type=hidden name=name value='o&amp;p'>"
            "<input type=text name=newname value='o&amp;p' title=账号名>"
            "<input type=password name=new placeholder='新密码（留空则不修改）' autocomplete=new-password autofocus>"
            "<a class=del href='/admin?edit=o%26p&del=1'>删除</a>"
            "<a class=b href=/admin>取消</a><button class=go>保存</button></form><ul class=pwr",
            got,
        )
        self.assertIn("<div class=ar><b>admin</b>", got)

    def test_the_rename_box_keeps_what_was_typed(self):
        got = self.page(edit="o&p", values={"newname": "新<名>"})
        self.assertIn(
            "<input type=text name=newname value='新&lt;名&gt;' title=账号名>",
            got,
        )

    def test_editing_yourself_cannot_rename_or_delete(self):
        got = self.page(edit="admin")
        self.assertIn(
            "<input type=hidden name=name value='admin'><b>admin</b>"
            "<input type=password name=new",
            got,
        )
        self.assertNotIn("newname", got)
        self.assertNotIn("class=del", got)
        self.assertIn(
            "autocomplete=new-password autofocus><a class=b href=/admin>取消</a>"
            "<button class=go>保存</button></form><ul class=pwr",
            got,
        )

    def test_asking_to_delete_yourself_still_shows_the_edit_form(self):
        got = self.page(edit="admin", ask=True)
        self.assertIn("action=/admin/save", got)
        self.assertNotIn("/admin/delete", got)

    def test_asking_to_delete_another_account_shows_the_confirmation(self):
        got = self.page(edit="o&p", ask=True)
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/delete>"
            "<input type=hidden name=name value='o&amp;p'>"
            "<span class=q>确定删除“o&amp;p”？删除后该账号将无法登录。</span>"
            "<a class=b href='/admin?edit=o%26p'>取消</a><button class=del>删除</button></form></div>",
            got,
        )
        self.assertNotIn("action=/admin/save", got)

    def test_editing_one_account_leaves_the_other_rows_as_plain_rows(self):
        got = self.page(edit="o&p", ask=True)
        self.assertIn(
            "<div class=ar><b>admin</b><span class=role>管理员 · 我</span>", got
        )
        self.assertEqual(got.count("<div class='ar ed'>"), 1)

    def test_a_pending_password_check_takes_the_focus_away_from_the_fields(
        self,
    ):
        pending = ("/admin/save", {"name": "o&p"})
        got = self.page(edit="o&p", pending=pending)
        self.assertNotIn(" autofocus", got.split("class=ovl")[0])
        self.assertIn(
            "autocomplete=new-password><a class=del href='/admin?edit=o%26p&del=1'>删除</a>",
            got,
        )
        got = self.page(edit="+", pending=pending)
        self.assertNotIn(" autofocus", got.split("class=ovl")[0])
        self.assertIn(
            "placeholder=账号 value=''><input type=password name=password", got
        )

    def test_adding_an_account_shows_the_form_instead_of_the_add_link(self):
        got = self.page(edit="+")
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/adduser>"
            "<input type=text name=name placeholder=账号 value='' autofocus>"
            "<input type=password name=password placeholder=密码 autocomplete=new-password>"
            "<select name=trial title=账号类型><option value=''>正式</option>"
            "<option value=3>试用 3 天</option><option value=7>试用 7 天</option></select>"
            "<a class=b href=/admin>取消</a><button class=go>添加</button></form><ul class=pwr",
            got,
        )
        self.assertNotIn("添加操作员…", got)
        self.assertIn("<div class=ar><b>admin</b>", got)
        self.assertIn("<div class=ar><b>o&amp;p</b>", got)

    def test_the_add_form_keeps_the_name_typed_so_far(self):
        got = self.page(edit="+", values={"name": "新<人>"})
        self.assertIn(
            "name=name placeholder=账号 value='新&lt;人&gt;' autofocus>", got
        )
        self.assertIn("value=''", self.page(edit="+", values={"newname": "x"}))

    def test_the_password_dialog_names_what_is_about_to_happen(self):
        for path, what in (
            ("/admin/adduser", "要添加操作员“a&lt;b”"),
            ("/admin/delete", "要删除“a&lt;b”的账号"),
            ("/admin/save", "要改“a&lt;b”的账号"),
        ):
            got = self.page(pending=(path, {"name": "a<b", "new": "x'y"}))
            self.assertIn(
                f"<div class=ovl><form class=dlg method=post action='{path}'><b>身份验证</b>"
                f"<p>{what}，请输入您的密码。</p>"
                "<input type=hidden name='name' value='a&lt;b'><input type=hidden name='new' value='x&#x27;y'>"
                "<input type=password name=confirm_pw placeholder=你的密码 autocomplete=current-password autofocus>"
                "<div class=bt><a class=b href=/admin>取消</a><button class=go>确认</button></div></form></div>",
                got,
            )
            self.assertNotIn("class=err", got)

    def test_the_password_dialog_without_a_name_says_so_with_empty_quotes(self):
        got = self.page(pending=("/admin/adduser", {"password": "x"}))
        self.assertIn("<p>要添加操作员“”，请输入您的密码。</p>", got)

    def test_a_wrong_password_is_shown_inside_the_dialog(self):
        got = self.page(
            pending=("/admin/save", {"name": "o&p"}), dialog_error="密码<错>"
        )
        self.assertIn(
            "请输入您的密码。</p><p class=err>密码&lt;错&gt;</p><input type=hidden name='name'",
            got,
        )


class PictureList(RealWeb):
    ME = ("admin", "admin")

    def test_each_machine_of_the_first_database_gets_a_row_with_its_picture_state(
        self,
    ):
        (self.tmp / "pics" / f"{MACHINE}.png").write_bytes(png(40, 10))
        got = web_admin.pictures_page(self.ME).decode("utf-8")
        self.assertIn(
            f"<div class=row><div class=av>图</div><div class=n><b>{MACHINE}　分配箱</b>"
            "<span class=muted>已有图片 ✓</span></div>",
            got,
        )
        self.assertIn(
            "<div class=n><b>PG-7006　熔融泵齿轮箱</b><span class=muted>还没有图片</span></div>",
            got,
        )
        self.assertNotIn(RENAMED, got)
        self.assertEqual(self.src.asked, [DATABASE])
        self.assertIn("<input type=hidden name=machine value='PG-7006'>", got)
        self.assertIn("<title>测点图</title>", got)
        self.assertIn("<b>测点图</b>", got)
        self.assertIn(
            "<h2>每台设备一张测点图</h2><div class=card><div class=row>", got
        )

    def test_machine_numbers_and_names_are_escaped(self):
        self.use_export(
            lambda name, text: text.replace(
                '"D-00001","测试"', '"A<1>","泵&一"'
            )
        )
        got = web_admin.pictures_page(self.ME).decode("utf-8")
        self.assertIn("<b>A&lt;1&gt;　泵&amp;一</b>", got)
        self.assertIn("name=machine value='A&lt;1&gt;'", got)

    def test_no_database_means_no_rows_and_no_question_to_the_source(self):
        self.src.names = []
        got = web_admin.pictures_page(self.ME).decode("utf-8")
        self.assertIn("<div class=card></div>", got)
        self.assertEqual(self.src.asked, [])

    def test_the_message_and_the_error_show_only_when_given(self):
        plain = web_admin.pictures_page(self.ME).decode("utf-8")
        self.assertNotIn("XXXX", plain)
        self.assertNotIn("class='note ok'", plain)
        self.assertNotIn("class='note err'", plain)
        got = web_admin.pictures_page(
            self.ME, msg="好 <1>", error="坏 <2>"
        ).decode("utf-8")
        self.assertIn(
            "<p class='note ok'>好 &lt;1&gt;</p><p class='note err'>坏 &lt;2&gt;</p>",
            got,
        )


class SmallHelpers(RealWeb):
    def test_page_notes_are_exactly_what_was_given(self):
        self.assertEqual(web_admin._notes("", ""), "")
        self.assertEqual(
            web_admin._notes("好 <1>", ""),
            "<p class='note ok'>好 &lt;1&gt;</p>",
        )
        self.assertEqual(
            web_admin._notes("", "坏 <2>"),
            "<p class='note err'>坏 &lt;2&gt;</p>",
        )

    def test_the_top_bar_names_the_account_not_its_role(self):
        self.assertEqual(
            web_admin._topbar(("小李", "operator"), "标题"),
            "<div class=top><a href=/>‹ 返回出报告</a><b>标题</b>"
            "<span>小李 · <a href=/logout>退出</a></span></div>",
        )

    def test_a_machine_number_with_the_letter_x_is_a_real_machine(self):
        self.use_export(lambda name, text: text.replace('"D-00001"', '"AX-1"'))
        self.assertEqual(
            web_dbchoice.machine_db(self.src, "AX-1", DATABASE), DATABASE
        )
        for bad in (
            "a/b",
            "a\\b",
            "a:b",
            "a*b",
            "a?b",
            'a"b',
            "a<b",
            "a>b",
            "a|b",
            "a..b",
            "",
        ):
            self.assertIsNone(
                web_dbchoice.machine_db(self.src, bad, DATABASE), bad
            )

    def test_the_chosen_database_is_asked_first_and_alone_when_it_has_the_machine(
        self,
    ):
        self.assertEqual(
            web_dbchoice.machine_db(self.src, RENAMED, SECOND), SECOND
        )
        self.assertEqual(self.src.asked, [SECOND])

    def test_technique_names_are_not_asked_for_without_a_database(self):
        real = self.src.techniques(DATABASE)
        with mock.patch.object(
            self.src, "techniques", wraps=self.src.techniques
        ) as asked:
            self.assertEqual(web_dbchoice.technique_names(self.src, ""), {})
            asked.assert_not_called()
            self.assertEqual(
                web_dbchoice.technique_names(self.src, DATABASE), real
            )
        self.assertIn("1000 Hz, 1600 线数，振动速度", real.values())

    def test_the_page_estimate_uses_the_report_settings_and_the_chosen_limits(
        self,
    ):
        save_admin_limits()
        seen = []
        with mock.patch.object(
            render_report,
            "estimate_report_pages",
            lambda devices, cfg, options: (
                seen.append((cfg, options)) or [(MACHINE, 1)]
            ),
        ):
            web_form.estimate_text(F(db=DATABASE, machine=(MACHINE,)))
        cfg, options = seen[0]
        self.assertEqual(cfg.picture_dir, self.tmp / "pics")
        self.assertEqual(options.items, ["速度 RMS"])
        self.assertEqual(options.thresholds(MACHINE)["速度 RMS"]["停机"], 7.2)

    def test_no_licence_stops_the_program_with_code_2_and_keeps_the_reason(
        self,
    ):
        e = web.NoLicense("没有授权")
        self.assertEqual((e.code, e.why), (2, "没有授权"))

    def test_the_running_check_does_not_wait_long_for_a_silent_program(self):
        (self.tmp / web.PORT_FILE).write_text("5555", "utf-8")
        seen = []

        def fake(url, timeout=None):
            seen.append((url, timeout))
            raise OSError("silent")

        with mock.patch.object(urllib.request, "urlopen", fake):
            self.assertIsNone(web.running_url(self.tmp))
        self.assertEqual(seen[0][0], "http://127.0.0.1:5555/ping")
        self.assertTrue(0 < seen[0][1] <= 2)

    def test_the_second_console_is_still_checked_when_the_first_is_missing(
        self,
    ):
        class Bad:
            encoding = "ascii"
            got = None

            def reconfigure(self, **kw):
                self.got = kw

        bad = Bad()
        with (
            mock.patch.object(sys, "stdout", None),
            mock.patch.object(sys, "stderr", bad),
        ):
            web.safe_console()
        self.assertEqual(bad.got["encoding"], "utf-8")


if __name__ == "__main__":
    unittest.main()
