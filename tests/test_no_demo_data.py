import unittest

from spm_report import web_main_page, web_state
from spm_report.config import Settings, load_settings
from spm_report.sources import make_source
from tests.web_support import make_report


class NoDemoDataTest(unittest.TestCase):
    def setUp(self):
        self.old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(self.old))
        )

    def test_fresh_install_has_no_data_source(self):
        src = make_source(Settings())
        self.assertFalse(getattr(src, "is_mock", False))
        self.assertEqual(src.list_databases(), [])

    def test_fresh_install_page_says_connect_database_not_demo(self):
        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(Settings())
        for role, words in (
            ("admin", "连接数据库"),
            ("operator", "请联系管理员连接数据库"),
        ):
            html = web_main_page.main_page(("u", role)).decode("utf-8")
            self.assertNotIn("演示数据", html)
            self.assertIn("未连接数据库", html)
            self.assertIn(words, html)
            self.assertNotIn("type=checkbox name=machine", html)
            self.assertNotIn("当前数据库中没有设备", html)

    def test_cannot_generate_without_database(self):
        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(Settings())
        got, why = make_report(
            ("u", "admin"),
            {"machine": ["YM-7001"], "item": ["HDm"], "period": ["latest"]},
        )
        self.assertIsNone(got)
        self.assertIn("数据库", why)


if __name__ == "__main__":
    unittest.main()
