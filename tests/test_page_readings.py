"""What the page reads from the boxes it shares with the server: a limit and a day
(standards H3 and H14, spec S2). The page's script is built from the server's
patterns; these check the two agree on the text a person types."""

import unittest

from spm_report import ui_settings
from spm_report.dates import parse_day
from tests.test_page_script import WARN, PageScript


class LimitReading(PageScript):
    def message(self):
        """The line under the limits table, '' when there is none."""
        el = self.p.locator("table.th + .fieldmsg")
        return el.inner_text() if el.count() else ""

    def test_code_that_looks_like_a_number_says_so_at_the_box(self):
        for text in ("0x10", "1e3", "0b11", "1E-3", "0o7"):
            with self.subTest(text):
                self.type_limit("4.6")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertIn("请输入数字", self.message())

    def test_the_page_and_the_server_read_the_same_text_the_same_way(self):
        texts = [
            "4.6",
            ",5",
            "4,6",
            "4，6",
            "４.６",
            "4。6",
            "+5",
            ".5",
            "5.",
            "-2.5",
            "1,000",
            "1,00",
            "0x1F",
            "1e3",
            "1e+3",
            "4.5.1",
            "abc",
            "5mm",
            "٣",
            "-",
            ".",
            "+",
        ]
        for text in texts:
            with self.subTest(text):
                self.type_limit("9")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                shown = "请输入数字" in self.message()
                self.assertEqual(
                    shown, ui_settings.parse_number(text) is None, text
                )
                if not shown:
                    self.assertEqual(
                        self.saved(), ui_settings.parse_number(text)
                    )


class DayReading(PageScript):
    """The page reads a typed day the way the server does (standards H14)."""

    def test_the_page_and_the_server_read_the_same_text_the_same_way(self):
        for text in [
            "2026/11/28",
            "2026-11-28",
            "2026.11.28",
            "20261128",
            "2026/1/5",
            "2026-01-05",
            "2026/13/01",
            "2026/02/30",
            "2028/02/29",
            "2027/02/29",
            "2026/11",
            "11/28/2026",
            "abc",
            "2026//28",
            "202611281",
            "2026112",
            "2026/11/28/1",
            "2026/1a/28",
            "26/1/5",
        ]:
            with self.subTest(text):
                seen = self.p.evaluate(
                    "t => { var d = window.spmDay(t); return d ? d.toISOString().slice(0, 10) : null }",
                    text,
                )
                want = parse_day(text)
                self.assertEqual(seen, want.isoformat() if want else None)

    def test_a_day_typed_as_eight_digits_is_counted_in_the_default_name(self):
        self.p.evaluate("""() => { document.querySelector('input[name=period][value=range]').checked = true;
            document.querySelector('[name=date_from]').value = '20261201';
            document.querySelector('[name=date_to]').value = '20261203'; }""")
        self.p.click("#qadd")
        self.assertIn(
            "最近 3 天",
            self.p.locator(".q.new input").get_attribute("placeholder"),
        )


if __name__ == "__main__":
    unittest.main()
