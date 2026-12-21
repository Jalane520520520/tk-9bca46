"""The page says a wrong entry when it happens, at the box: the box turns red and one
red line sits under its group (the limit table, the date boxes, a device's picture)."""

import unittest

from spm_report import quick
from tests.test_page_script import WARN, PageScript


def alarmed(box) -> bool:
    """The box is drawn red, the way every wrong entry on the page is."""
    return box.evaluate(
        "e => e.classList.contains('bad') && getComputedStyle(e).boxShadow.includes('rgb(215, 0, 21)')"
    )


class TypedLimits(PageScript):
    def message(self):
        """The line under the limits table, '' when there is none."""
        el = self.p.locator("table.th + .fieldmsg")
        return el.inner_text() if el.count() else ""

    def test_a_number_typed_the_chinese_or_decimal_comma_way_is_that_number(
        self,
    ):
        for text in ("4,6", "4，6", "４.６", "4．6", "4。6", " 4.6 "):
            with self.subTest(text):
                self.type_limit("9")
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertNotIn("请输入数字", self.message())

    def test_other_text_turns_the_box_red_and_says_so_under_the_table(self):
        for text in ("4.5 mm/s", "abc", "4.5.1", "1,000", "0x10", "1e3"):
            with self.subTest(text):
                self.type_limit("4.6")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertTrue(alarmed(self.p.locator(WARN)))
                self.assertEqual(
                    self.message(),
                    "速度 RMS 预警：请输入数字，报告仍使用上次的值 4.6",
                )
        self.p.reload()
        self.ready()
        self.assertEqual(self.p.input_value(WARN), "4.6")

    def test_a_wrong_text_does_not_move_the_table(self):
        rows = "[...document.querySelectorAll('table.th tr')].map(r => r.getBoundingClientRect().height)"
        before = self.p.evaluate(rows)
        self.type_limit("abc")
        self.assertEqual(self.p.evaluate(rows), before)
        self.assertNotIn("请输入数字", self.p.inner_text("table.th"))

    def test_the_message_is_not_hidden_behind_the_bottom_bar(self):
        box = self.p.locator(WARN)
        box.focus()
        box.evaluate("e => e.scrollIntoView({block: 'end'})")
        self.type_limit("x")
        bar = self.p.evaluate(
            "document.getElementById('gobtn').getBoundingClientRect().top"
        )
        low = self.p.evaluate(
            "document.querySelector('table.th + .fieldmsg').getBoundingClientRect().bottom"
        )
        self.assertLess(low, bar)

    def test_digits_typed_before_the_wrong_key_do_not_become_the_limit(self):
        self.type_limit("4.6")
        self.p.locator(WARN).blur()
        self.type_limit("7")
        self.previewed(lambda: self.p.locator(WARN).press_sequentially("x"))
        self.assertEqual(self.saved(), 4.6)

    def test_an_emptied_box_still_removes_the_limit(self):
        self.type_limit("4.6")
        self.type_limit("x")
        self.type_limit("")
        self.assertIsNone(self.saved())
        self.assertNotIn("请输入数字", self.message())

    def test_a_wrong_text_for_one_device_keeps_what_that_device_used(self):
        self.type_limit("4.6")
        self.p.select_option("#thfor", "M-1")
        self.type_limit("3")
        self.p.locator(WARN).blur()
        self.type_limit("3 mm")
        self.assertEqual((self.saved("M-1"), self.saved()), (3, 4.6))
        self.p.select_option("#thfor", "")
        self.assertEqual(self.p.input_value(WARN), "4.6")
        self.assertNotIn("请输入数字", self.message())


class DateAlarm(PageScript):
    """A wrong period shows at the date boxes when the box is left, not when printing."""

    FROM, TO = "[name=date_from]", "[name=date_to]"

    def setUp(self):
        super().setUp()
        self.previewed(lambda: self.p.check("input[name=period][value=range]"))

    def enter(self, box, text):
        """Type a day and leave the box, then wait for the preview that leaving sends:
        the server's answer to the new days is what the alarm shows."""
        self.previewed(lambda: self.p.fill(box, text))
        self.previewed(lambda: self.p.locator(box).blur())

    def message(self):
        el = self.p.locator("#dates + .fieldmsg")
        return el.inner_text() if el.count() else ""

    def test_backwards_dates_turn_both_boxes_red_until_fixed(self):
        self.enter(self.FROM, "2026/08/20")
        self.enter(self.TO, "2026/08/05")
        self.assertEqual(self.message(), "开始日期不能晚于结束日期")
        self.assertEqual(
            (
                alarmed(self.p.locator(self.FROM)),
                alarmed(self.p.locator(self.TO)),
            ),
            (True, True),
        )
        self.enter(self.TO, "2026/08/25")
        self.assertEqual(self.message(), "")
        self.assertFalse(alarmed(self.p.locator(self.FROM)))

    def test_a_day_that_does_not_exist_turns_only_its_box_red(self):
        self.enter(self.TO, "2026/13/01")
        self.assertEqual(
            self.message(), "日期 2026/13/01 格式无效，请按 yyyy/mm/dd 输入"
        )
        self.assertEqual(
            (
                alarmed(self.p.locator(self.FROM)),
                alarmed(self.p.locator(self.TO)),
            ),
            (False, True),
        )

    def test_no_alarm_while_the_day_is_still_being_typed(self):
        self.p.locator(self.FROM).focus()
        self.previewed(
            lambda: self.p.locator(self.FROM).press_sequentially("2026/1")
        )
        self.assertEqual(self.message(), "")
        self.assertFalse(alarmed(self.p.locator(self.FROM)))

    def test_a_quick_report_with_backwards_dates_is_not_saved(self):
        self.p.evaluate("""() => { document.querySelectorAll('input[name=machine]').forEach(b => b.checked = b.value === 'M-1');
            document.querySelector('form.side').dispatchEvent(new Event('change')); }""")
        self.enter(self.FROM, "2026/08/20")
        self.enter(self.TO, "2026/08/05")
        self.p.click("#qadd")
        self.p.wait_for_timeout(300)
        self.assertEqual(self.p.locator("#qs .q").count(), 0)
        self.assertEqual(quick.load(), [])
        self.assertIn("开始日期不能晚于结束日期", self.p.inner_text(".snack"))

    def test_a_quick_report_saved_with_backwards_dates_is_red_before_it_is_clicked(
        self,
    ):
        quick.save(
            [
                {
                    "name": "日报",
                    "db": "db1",
                    "m": ["M-1"],
                    "items": ["速度 RMS"],
                    "period": "range",
                    "from": "2026/08/20",
                    "to": "2026/08/05",
                }
            ]
        )
        self.p.reload()
        self.ready()
        card = self.p.locator("#qs .q")
        self.assertTrue(card.evaluate("e => e.classList.contains('bad')"))
        self.assertEqual(card.locator(".n").inner_text(), "日期有误")
        self.assertEqual(
            card.get_attribute("title"),
            "开始日期不能晚于结束日期，请删除后重新保存",
        )


class PictureAlarm(PageScript):
    """A damaged photo is refused when it is picked, at its device's row."""

    def pick(self, data: bytes):
        self.p.click("em.thumb[data-no='M-1']")
        with self.p.expect_response("**/pictures/upload"):
            self.p.set_input_files(
                "#picker",
                files=[
                    {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": data}
                ],
            )
        self.p.wait_for_timeout(100)

    def test_a_damaged_photo_turns_its_box_red_and_says_so_under_the_list(self):
        from tests.test_upload_alldb import damaged_jpeg

        rows = "[...document.querySelectorAll('#devbox label')].map(r => r.getBoundingClientRect().top)"
        before = self.p.evaluate(rows)
        self.pick(damaged_jpeg())
        self.assertTrue(alarmed(self.p.locator("em.thumb[data-no='M-1']")))
        self.assertEqual(
            self.p.inner_text("#devbox + .fieldmsg"),
            "M-1 的测点图未保存：该图片已损坏，请重新选择",
        )
        self.assertEqual(self.p.evaluate(rows), before)  # no device row moved
        self.assertEqual(self.p.inner_text("#warn"), "")
        self.assertEqual(list((self.d / "pics").rglob("*.*")), [])

    def test_a_good_photo_after_a_damaged_one_clears_the_alarm(self):
        import io

        from PIL import Image

        from tests.test_upload_alldb import damaged_jpeg

        self.pick(damaged_jpeg())
        good = io.BytesIO()
        Image.new("RGB", (40, 30), (30, 120, 200)).save(good, "JPEG")
        self.pick(good.getvalue())
        self.assertFalse(alarmed(self.p.locator("em.thumb[data-no='M-1']")))
        self.assertEqual(self.p.locator(".fieldmsg").count(), 0)


if __name__ == "__main__":
    unittest.main()
