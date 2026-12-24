"""Ticket 41: the settings screen as the Admin sees it, for requirements 30, 31, 33 and 35.

A real browser on the running app (tests/live_app.py) over the Client's recorded BONM export
(tests/real_export.py), the Database source CI can run. These are the checks 需求_checks.json records
for the four requirements.
"""

import io
import unittest

import docx
from playwright.sync_api import sync_playwright

from spm_report.host import is_windows
from spm_report.report_request import PERIOD_LATEST
from tests.browser_support import browser_channel
from tests.live_app import LiveApp
from tests.real_export import MACHINE

# 30: 「都搞成黑体的」. 微软雅黑 is a 黑体 (sans-serif) face, the one the accepted note names;
# SimHei is the classic 黑体. A 宋体 (serif) face is what the Provider asked to leave.
HEITI_FACES = {"Microsoft YaHei", "微软雅黑", "SimHei", "黑体"}
SONGTI_FACES = ("SimSun", "宋体", "Songti", "STSong", "serif")
AGREED_SIZE = "16px"  # the accepted note of 30: 窗口正文 16px
RED = "rgb(215, 0, 21)"  # --err, the colour every warning on the page uses
HINT = "请确保软件内测量结果有数据，如果测点异常、无数据，报告会显示为“...”。"
DECIMALS = ["整数", "两位小数"]
POINT = f"{MACHINE}-10"
DISPLACEMENT = (
    "位移 Rms"  # real newest Reading at POINT: 1.4477 µm (2026-08-12)
)
SHOWN = {"整数": "1", "两位小数": "1.45"}


class SettingsScreen(LiveApp):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(
            channel=browser_channel(), headless=True
        )
        cls.addClassCleanup(cls.browser.close)

    def open_main_page(self):
        """The main page as the Admin, once its preview has drawn (it writes nothing after)."""
        context = self.browser.new_context(
            viewport={"width": 1366, "height": 768}
        )
        self.addCleanup(context.close)
        page = context.new_page()
        base = f"http://127.0.0.1:{self.port}"
        name, value = self.cookie["admin"].split("=", 1)
        context.add_cookies([{"name": name, "value": value, "url": base}])
        page.goto(base + "/")
        page.locator(".sheet").first.wait_for()
        return page

    def open_advanced(self, page):
        page.locator("summary", has_text="高级选项").click()

    def test_30_the_text_is_in_heiti_at_the_agreed_size(self):
        page = self.open_main_page()
        for where in ("body", "summary b >> nth=1", ".line label >> nth=0"):
            with self.subTest(where):
                family, size = page.locator(where).first.evaluate(
                    "e => { const s = getComputedStyle(e);"
                    " return [s.fontFamily, s.fontSize]; }"
                )
                self.assertEqual(size, AGREED_SIZE)
                faces = [f.strip().strip('"') for f in family.split(",")]
                self.assertTrue(HEITI_FACES & set(faces), family)
                self.assertFalse(
                    [f for f in faces if f.startswith(SONGTI_FACES)], family
                )
        if is_windows():  # the face Windows really draws with
            self.assertTrue(HEITI_FACES & set(self.drawn_faces(page)))

    def drawn_faces(self, page):
        session = page.context.new_cdp_session(page)
        session.send("DOM.enable")
        session.send("CSS.enable")
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        node = session.send(
            "DOM.querySelector", {"nodeId": root, "selector": ".line label"}
        )["nodeId"]
        fonts = session.send("CSS.getPlatformFontsForNode", {"nodeId": node})
        return [f["familyName"] for f in fonts["fonts"]]

    def test_31_a_blank_header_shows_the_red_warning_and_a_filled_one_does_not(
        self,
    ):
        page = self.open_main_page()
        self.open_advanced(page)
        warning = page.locator("#titlewarn")
        page.fill("#title", "")
        self.assertTrue(warning.is_visible())
        self.assertEqual(warning.inner_text(), "表头为空")
        self.assertEqual(
            warning.evaluate("e => getComputedStyle(e).color"), RED
        )
        page.fill("#title", "BONM 齿轮箱月报")
        self.assertFalse(warning.is_visible())
        page.fill("#title", "   ")
        self.assertTrue(warning.is_visible())

    def test_33_the_time_hint_has_the_providers_wording(self):
        page = self.open_main_page()
        section = page.locator(
            "details", has=page.locator("summary b", has_text="时间间隔")
        )
        self.assertEqual(section.locator(".cap").inner_text(), HINT)
        self.assertTrue(section.locator(".cap").is_visible())
        labels = section.locator(
            "label:has(input[name=period])"
        ).all_inner_texts()
        self.assertEqual(
            [t.strip() for t in labels], ["只一条最新值", "时间段"]
        )

    def test_35_two_decimal_choices_and_a_report_follows_each(self):
        page = self.open_main_page()
        self.open_advanced(page)
        self.assertEqual(
            page.locator("select[name=decimals] option").all_inner_texts(),
            DECIMALS,
        )
        for choice in DECIMALS:
            with self.subTest(choice):
                self.assertEqual(
                    self.value_in_report(page, choice), SHOWN[choice]
                )

    def value_in_report(self, page, choice):
        """The 位移 Rms cell of POINT in the Word Report the page makes with this decimals choice."""
        if not page.locator("select[name=decimals]").is_visible():
            self.open_advanced(
                page
            )  # closed again after the last Report reloaded the page
        page.select_option("select[name=decimals]", label=choice)
        page.evaluate(
            """([machine, item]) => {
              for (const box of document.querySelectorAll('input[name=machine], input[name=item]'))
                box.checked = box.value === machine || box.value === item;
            }""",
            [MACHINE, DISPLACEMENT],
        )
        page.check("input[name=period][value=" + PERIOD_LATEST + "]")
        page.fill("#outdir", str(self.d / "out"))
        page.fill("input[name=fname]", f"位数{choice}")
        page.click("#gobtn")
        done = page.locator("#done")
        done.wait_for()
        self.assertIn("已生成 1 台设备", done.inner_text())
        link = done.locator("a[download]").get_attribute("href")
        got = self.req("GET", link, who="admin")
        word = docx.Document(io.BytesIO(got.body))
        rows = [
            [c.text.strip() for c in r.cells]
            for t in word.tables
            for r in t.rows
            if any(c.text.strip() == POINT for c in r.cells)
        ]
        self.assertEqual(len(rows), 1, rows)
        technique_at = rows[0].index(
            DISPLACEMENT
        )  # then the unit, then the value
        return rows[0][technique_at + 2]


if __name__ == "__main__":
    unittest.main()
