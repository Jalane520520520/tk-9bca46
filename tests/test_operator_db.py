"""Ticket 30: every operator route works in the database an admin chose, never the first one by name.

Data: the Client's real Database export (tests/real_export.py). The server has two Databases:
BONM (the real export) and SITEDB (the same rows with one Machine renamed and one Reading changed
to 4.80), so a Report shows at once which one it was read from. Reports are made by the app's own
renderer and read back as text.
"""

import json
import urllib.parse

from tests.live_app import LiveApp
from tests.real_export import (
    CHANGED,
    DATABASE,
    MACHINE,
    RENAMED,
    SECOND,
    Databases,
)
from tests.web_support import png

SHOWN = (
    f"{CHANGED:.2f}"  # what a Report of SECOND prints for the changed Reading
)


class OperatorDbTest(LiveApp):
    def make_source(self, folder):
        return Databases(folder)

    def admin_picks(self, db):
        self.req("POST", "/devices", {"db": db}, "admin")

    def form(self, db=DATABASE, **kw):
        """What an operator's browser sends. The db is deliberately the wrong one."""
        return {
            "db": db,
            "machine": MACHINE,
            "item": "速度 RMS",
            "period": "latest",
            **kw,
        }

    def link_of(self, key):
        return "/download?f=" + urllib.parse.quote(key)

    def card(self):
        return {
            "name": "card",
            "db": DATABASE,
            "m": [MACHINE],
            "items": ["速度 RMS"],
            "period": "latest",
        }

    def save_card(self):
        self.req(
            "POST",
            "/quick/save",
            {"cards": json.dumps([self.card()])},
            "op",
        )

    # --- every route reads the database the admin chose ---

    def test_page_and_device_list_show_the_chosen_database(self):
        self.admin_picks(SECOND)
        page = self.req("GET", "/", who="op").text
        self.assertIn(f"name=db value='{SECOND}'", page)
        self.assertIn(RENAMED, page)
        self.assertNotIn("D-00001", page)
        devices = json.loads(
            self.req("POST", "/devices", {"db": DATABASE}, "op").text
        )["devices"]
        self.assertIn(RENAMED, devices)
        self.assertNotIn("D-00001", devices)

    def test_estimate_and_preview_use_the_chosen_database(self):
        self.admin_picks(SECOND)
        est = json.loads(self.req("POST", "/estimate", self.form(), "op").text)
        self.assertNotIn("不在", est["text"])
        self.assertTrue(est["total"])
        prev = json.loads(self.req("POST", "/preview", self.form(), "op").text)
        self.assertIn(SHOWN, prev["html"])
        self.assertNotIn("不在", prev["text"])

    def test_the_other_database_reads_its_own_value(self):
        self.admin_picks(DATABASE)
        prev = json.loads(self.req("POST", "/preview", self.form(), "op").text)
        self.assertNotIn(SHOWN, prev["html"])
        self.assertIn("0.03", prev["html"])

    def test_word_report_uses_the_chosen_database(self):
        self.admin_picks(SECOND)
        page = self.req("POST", "/generate", self.form(), "op").text
        self.assertIn("已生成 1 台", page)
        self.assertIn(SHOWN, self.report_text(self.download_link(page), "op"))

    def test_pdf_report_and_print_use_the_chosen_database(self):
        self.admin_picks(SECOND)
        page = self.req("POST", "/generate", self.form(fmt="pdf"), "op").text
        self.assertIn(SHOWN, self.report_text(self.download_link(page), "op"))
        printed = json.loads(self.req("POST", "/print", self.form(), "op").text)
        self.assertNotIn("没打印：设备", printed["text"])
        self.assertIn(
            SHOWN, self.report_text(self.link_of(printed["file"]), "op")
        )

    def test_saved_quick_report_uses_the_chosen_database(self):
        self.admin_picks(SECOND)
        self.save_card()
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, "op").text
        )
        self.assertTrue(got["ok"], got)
        self.assertIn(SHOWN, self.report_text(self.link_of(got["file"]), "op"))

    def test_an_old_remembered_form_does_not_pull_the_page_back(self):
        self.admin_picks(DATABASE)
        self.req(
            "POST", "/preview", self.form(), "op"
        )  # the operator's last form now says DATABASE
        self.admin_picks(SECOND)
        page = self.req("GET", "/", who="op").text
        self.assertIn(f"name=db value='{SECOND}'", page)
        self.assertNotIn("D-00001", page)

    def test_operator_picture_request_cannot_name_another_database(self):
        from spm_report.render_word import save_picture

        save_picture(self.d / "pics", DATABASE, MACHINE, ".png", png(1, 1))
        self.admin_picks(SECOND)
        picture = f"/picture?m={MACHINE}&db={DATABASE}"
        self.assertEqual(self.req("GET", picture, who="op").status, 404)
        self.assertEqual(self.req("GET", picture, who="admin").status, 200)

    def test_operator_cannot_see_the_picture_of_a_machine_only_in_another_database(
        self,
    ):  # ticket 80 / issue #43: the lookup fell through to every Database
        from spm_report.render_word import save_picture

        save_picture(self.d / "pics", SECOND, RENAMED, ".png", png(1, 1))
        self.admin_picks(DATABASE)  # RENAMED is only in SECOND
        picture = f"/picture?m={RENAMED}"
        self.assertEqual(self.req("GET", picture, who="op").status, 404)
        admin = f"/picture?m={RENAMED}&db={SECOND}"
        self.assertEqual(self.req("GET", admin, who="admin").status, 200)

    # --- the choice belongs to the admin and survives a restart ---

    def test_an_operator_cannot_change_the_choice(self):
        self.admin_picks(SECOND)
        self.req("POST", "/devices", {"db": DATABASE}, "op")
        self.req("POST", "/generate", self.form(), "op")
        self.req("POST", "/print", self.form(), "op")
        self.req("POST", "/preview", self.form(), "op")
        self.assertIn(
            f"name=db value='{SECOND}'", self.req("GET", "/", who="op").text
        )

    def test_the_choice_survives_a_restart(self):
        self.admin_picks(SECOND)
        self.httpd.shutdown()
        self.start(restart=True)
        page = self.req("GET", "/", who="op").text
        self.assertIn(f"name=db value='{SECOND}'", page)
        self.assertIn(RENAMED, page)

    def test_the_admins_generate_and_preview_also_set_the_choice(self):
        self.req("POST", "/generate", self.form(SECOND), "admin")
        self.assertIn(
            f"name=db value='{SECOND}'", self.req("GET", "/", who="op").text
        )
        self.req("POST", "/preview", self.form(DATABASE), "admin")
        self.assertIn(
            f"name=db value='{DATABASE}'", self.req("GET", "/", who="op").text
        )

    def test_the_admin_can_not_choose_a_database_that_does_not_exist(self):
        self.admin_picks(SECOND)
        self.admin_picks("NOPE")
        self.assertIn(
            f"name=db value='{SECOND}'", self.req("GET", "/", who="op").text
        )

    # --- missing or never chosen: say so, never show another database ---

    def test_chosen_database_gone_gives_a_message_and_no_other_database(self):
        self.admin_picks(SECOND)
        self.src.names = [DATABASE]
        page = self.req("GET", "/", who="op").text
        self.assertIn(SECOND, page)
        self.assertIn("请联系管理员", page)
        self.assertNotIn("D-00001", page)
        prev = json.loads(self.req("POST", "/preview", self.form(), "op").text)
        self.assertIn("请联系管理员", prev["text"])
        self.req("POST", "/generate", self.form(), "op")
        self.assertEqual(list((self.d / "out").iterdir()), [])

    def test_nothing_chosen_with_several_databases_gives_a_message(self):
        page = self.req("GET", "/", who="op").text
        self.assertIn("管理员尚未选择数据库", page)
        self.assertNotIn("D-00001", page)
        self.req("POST", "/generate", self.form(), "op")
        self.req("POST", "/print", self.form(), "op")
        self.save_card()
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, "op").text
        )
        self.assertFalse(got["ok"])
        self.assertIn("管理员尚未选择数据库", got["text"])
        self.assertEqual(list((self.d / "out").iterdir()), [])

    def test_nothing_chosen_with_one_database_uses_it(self):
        self.src.names = [SECOND]
        page = self.req("GET", "/", who="op").text
        self.assertIn(f"name=db value='{SECOND}'", page)
        self.assertIn(RENAMED, page)

    def test_the_admin_page_is_unchanged(self):
        self.admin_picks(SECOND)
        page = self.req("GET", "/", who="admin").text
        self.assertIn(f"<option value='{SECOND}' selected>", page)
        self.assertIn(f"<option value='{DATABASE}'>", page)

    # --- what the admin's page opens on, and what only looks does not choose ---

    def test_the_admin_page_opens_on_the_database_the_admin_chose_last(self):
        self.req("POST", "/preview", self.form(DATABASE), "admin")
        self.admin_picks(
            SECOND
        )  # 选定, without a preview: the last form still says DATABASE
        page = self.req("GET", "/", who="admin").text
        self.assertIn(f"<option value='{SECOND}' selected>", page)
        self.assertIn(RENAMED, page)
        self.assertNotIn("D-00001", page)

    def test_looking_at_another_database_does_not_choose_it_for_operators(self):
        self.admin_picks(DATABASE)
        self.req("POST", "/devices", {"db": SECOND, "peek": "1"}, "admin")
        page = self.req("GET", "/", who="op").text
        self.assertIn(f"name=db value='{DATABASE}'", page)

    def test_the_dropdown_only_looks_and_the_button_chooses(self):
        script = self.req("GET", "/", who="admin").text
        self.assertIn(
            "dbsel.addEventListener('change', function () { loadDevices(false)",
            script,
        )
        self.assertIn(
            "dbgo.addEventListener('click', function () { loadDevices(true)",
            script,
        )

    def test_the_operators_database_says_why_it_is_none(self):
        from spm_report.web_dbchoice import operator_db

        got = operator_db()
        self.assertEqual(got.name, "")
        self.assertIn("管理员尚未选择数据库", got.problem)
        self.admin_picks(SECOND)
        got = operator_db()
        self.assertEqual((got.name, got.problem), (SECOND, ""))
        self.src.names = [DATABASE]
        got = operator_db()
        self.assertEqual(got.name, "")
        self.assertIn(f"数据库「{SECOND}」不存在", got.problem)
