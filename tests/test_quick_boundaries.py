import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spm_report import quick


def card(**kw):
    base = {
        "name": "泵房",
        "db": "BONM",
        "m": ["YM-7001"],
        "items": ["HDm"],
        "period": "latest",
    }
    base.update(kw)
    return base


class CleanCard(unittest.TestCase):
    def test_only_a_dict_with_at_least_one_device_is_a_card(self):
        for bad in (
            None,
            "text",
            5,
            [card()],
            {},
            {"m": []},
            {"m": None},
            {"m": ["", "\x00", None, 0]},
            {"m": "ab"[:0]},
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(quick.clean_card(bad))

    def test_a_plain_card_comes_out_with_exactly_the_known_fields(self):
        self.assertEqual(
            quick.clean_card(card(junk="x", color=3)),
            {
                "name": "泵房",
                "db": "BONM",
                "m": ["YM-7001"],
                "items": ["HDm"],
                "period": "latest",
                "color": 3,
            },
        )

    def test_devices_lose_control_characters_and_blanks_and_are_cut_to_60_characters_and_500_devices(
        self,
    ):
        got = quick.clean_card(
            card(m=["A\x00\x1f-1", "", "\x07", "甲" * 61, "乙" * 60, 7, "B\n2"])
        )
        self.assertEqual(got["m"], ["A-1", "甲" * 60, "乙" * 60, "7", "B2"])
        many = quick.clean_card(card(m=[f"M{i}" for i in range(600)]))["m"]
        self.assertEqual((len(many), many[0], many[-1]), (500, "M0", "M499"))

    def test_blank_devices_do_not_use_up_the_500(self):
        got = quick.clean_card(
            card(m=["", ""] * 300 + [f"M{i}" for i in range(500)])
        )["m"]
        self.assertEqual((len(got), got[0], got[-1]), (500, "M0", "M499"))

    def test_name_is_trimmed_cut_to_80_and_defaults_to_the_common_report(self):
        self.assertEqual(
            quick.clean_card(card(name="  泵房  "))["name"], "泵房"
        )
        self.assertEqual(
            quick.clean_card(card(name="\x00好\x1f"))["name"], "好"
        )
        self.assertEqual(
            quick.clean_card(card(name="甲" * 81))["name"], "甲" * 80
        )
        self.assertEqual(
            quick.clean_card(card(name="甲" * 80))["name"], "甲" * 80
        )
        for blank in ("", "   ", None, "\x00"):
            with self.subTest(blank=blank):
                self.assertEqual(
                    quick.clean_card(card(name=blank))["name"], "常用报告"
                )
        self.assertEqual(quick.clean_card({"m": ["A"]})["name"], "常用报告")

    def test_database_is_cut_to_128_and_may_be_missing(self):
        self.assertEqual(quick.clean_card(card(db="x" * 129))["db"], "x" * 128)
        self.assertEqual(quick.clean_card(card(db="x" * 128))["db"], "x" * 128)
        self.assertEqual(quick.clean_card({"m": ["A"]})["db"], "")
        self.assertEqual(quick.clean_card(card(db=None))["db"], "")

    def test_items_drop_blanks_are_cut_to_30_and_at_most_20_are_kept(self):
        got = quick.clean_card(
            card(items=["HDm", "", "\x00", "速" * 31, "Z" * 30, 5])
        )["items"]
        self.assertEqual(got, ["HDm", "速" * 30, "Z" * 30, "5"])
        got = quick.clean_card(card(items=[f"I{i}" for i in range(30)]))[
            "items"
        ]
        self.assertEqual((len(got), got[0], got[-1]), (20, "I0", "I19"))
        self.assertEqual(quick.clean_card(card(items=None))["items"], [])
        self.assertEqual(quick.clean_card({"m": ["A"]})["items"], [])

    def test_period_is_range_only_when_it_says_range(self):
        for value in ("latest", "RANGE", "", None, "last", 1):
            self.assertEqual(
                quick.clean_card(card(period=value))["period"], "latest"
            )
        self.assertEqual(
            quick.clean_card(card(period="range"))["period"], "range"
        )
        self.assertEqual(quick.clean_card({"m": ["A"]})["period"], "latest")

    def test_colour_is_one_of_ten_and_a_bad_one_is_the_first(self):
        for given, want in (
            (0, 0),
            (9, 9),
            (10, 0),
            (12, 2),
            ("3", 3),
            (-1, 9),
            (3.9, 3),
            ("x", 0),
            (None, 0),
            ("", 0),
            ([1], 0),
        ):
            with self.subTest(given=given):
                self.assertEqual(
                    quick.clean_card(card(color=given))["color"], want
                )
        self.assertEqual(quick.clean_card({"m": ["A"]})["color"], 0)

    def test_the_days_of_a_range_card_are_kept_and_cut_to_ten_characters(self):
        got = quick.clean_card(
            card(period="range", **{"from": "2026-11-01", "to": "2026-11-05X"})
        )
        self.assertEqual((got["from"], got["to"]), ("2026-11-01", "2026-11-05"))
        got = quick.clean_card(card(period="range"))
        self.assertEqual((got["from"], got["to"]), ("", ""))
        self.assertNotIn("with_time", got)

    def test_each_day_and_each_time_of_a_range_card_is_cut_on_its_own(self):
        got = quick.clean_card(
            card(
                period="range",
                with_time=True,
                time_from="08:00:59",
                time_to="18:30:59",
                **{"from": "2026-11-01X", "to": "2026-11-05X"},
            )
        )
        self.assertEqual(
            (got["from"], got["to"], got["time_from"], got["time_to"]),
            ("2026-11-01", "2026-11-05", "08:00", "18:30"),
        )

    def test_the_time_window_of_a_range_card_is_kept_only_when_it_is_switched_on(
        self,
    ):
        got = quick.clean_card(
            card(
                period="range",
                with_time=1,
                time_from="08:00:59",
                time_to="18:30",
                **{"from": "a", "to": "b"},
            )
        )
        self.assertEqual(
            (got["with_time"], got["time_from"], got["time_to"]),
            (True, "08:00", "18:30"),
        )
        got = quick.clean_card(card(period="range", with_time=True))
        self.assertEqual((got["time_from"], got["time_to"]), ("", ""))
        for off in (False, 0, "", None):
            self.assertNotIn(
                "with_time",
                quick.clean_card(
                    card(period="range", with_time=off, time_from="08:00")
                ),
            )

    def test_a_latest_card_carries_no_days_and_no_time_window(self):
        got = quick.clean_card(
            card(
                period="latest",
                with_time=True,
                time_from="08:00",
                time_to="18:00",
                **{"from": "a", "to": "b"},
            )
        )
        self.assertEqual(
            sorted(got), ["color", "db", "items", "m", "name", "period"]
        )


class LoadAndSave(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "q.json"

    def test_a_missing_or_damaged_file_means_no_cards(self):
        self.assertEqual(quick.load(self.path), [])
        for text in ("", "{", "null", '{"m": ["A"]}', '"x"', "5"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                self.assertEqual(quick.load(self.path), [])

    def test_a_card_that_is_no_good_is_skipped_and_the_others_are_kept(self):
        self.path.write_text(
            json.dumps([card(name="好"), "junk", {"m": []}, card(name="也好")]),
            encoding="utf-8",
        )
        self.assertEqual(
            [c["name"] for c in quick.load(self.path)], ["好", "也好"]
        )

    def test_the_default_file_sits_in_the_program_folder(self):
        self.assertEqual(quick.PATH.name, "quick_reports.json")
        self.assertEqual(quick.LAST_PATH.name, "last_selection.json")
        self.assertEqual(quick.PATH.parent, quick.LAST_PATH.parent)

    def test_save_keeps_the_good_cards_and_returns_what_it_wrote(self):
        got = quick.save(
            [card(name="一"), {"m": []}, card(name="二")], self.path
        )
        self.assertEqual([c["name"] for c in got], ["一", "二"])
        self.assertEqual(quick.load(self.path), got)

    def test_at_most_thirty_cards(self):
        got = quick.save([card(name=f"C{i}") for i in range(35)], self.path)
        self.assertEqual(
            (len(got), got[0]["name"], got[-1]["name"]), (30, "C0", "C29")
        )
        self.assertEqual(len(quick.load(self.path)), 30)

    def test_bad_cards_do_not_use_up_the_thirty(self):
        got = quick.save(
            [{"m": []}] * 40 + [card(name=f"C{i}") for i in range(30)],
            self.path,
        )
        self.assertEqual(len(got), 30)

    def test_nothing_to_save_writes_an_empty_list(self):
        self.assertEqual(quick.save(None, self.path), [])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), [])
        self.assertEqual(quick.save([], self.path), [])

    def test_the_file_is_readable_chinese_and_no_half_written_file_is_left_behind(
        self,
    ):
        quick.save([card(name="泵房")], self.path)
        self.assertIn("泵房", self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            [p.name for p in Path(self.dir.name).iterdir()], ["q.json"]
        )

    def test_saving_again_replaces_the_old_cards(self):
        quick.save([card(name="旧")], self.path)
        quick.save([card(name="新")], self.path)
        self.assertEqual([c["name"] for c in quick.load(self.path)], ["新"])


class CardForm(unittest.TestCase):
    TODAY = datetime.date(2026, 12, 20)

    def test_the_latest_card_is_a_form_with_devices_items_and_period(self):
        f = quick.card_form(
            quick.clean_card(card(m=["A", "B"], items=["X", "Y"])),
            today=self.TODAY,
        )
        self.assertEqual(
            f,
            {
                "db": ["BONM"],
                "machine": ["A", "B"],
                "item": ["X", "Y"],
                "period": ["latest"],
            },
        )

    def test_missing_parts_of_a_hand_written_card_get_defaults(self):
        self.assertEqual(
            quick.card_form({"m": ["A"]}),
            {"db": [""], "machine": ["A"], "item": [], "period": ["latest"]},
        )

    def test_the_form_does_not_share_its_lists_with_the_card(self):
        c = {"m": ["A"], "items": ["X"]}
        f = quick.card_form(c)
        f["machine"].append("B")
        f["item"].append("Y")
        self.assertEqual((c["m"], c["items"]), (["A"], ["X"]))

    def test_a_range_card_moves_to_today_keeping_its_length(self):
        c = quick.clean_card(
            card(period="range", **{"from": "2026-11-01", "to": "2026-11-06"})
        )
        f = quick.card_form(c, today=self.TODAY)
        self.assertEqual(
            (f["date_from"], f["date_to"], f["period"]),
            (["2026-12-15"], ["2026-12-20"], ["range"]),
        )
        self.assertNotIn("with_time", f)
        self.assertNotIn("time_from", f)

    def test_a_one_day_card_stays_one_day(self):
        c = quick.clean_card(
            card(period="range", **{"from": "2026-11-05", "to": "2026-11-05"})
        )
        f = quick.card_form(c, today=self.TODAY)
        self.assertEqual(
            (f["date_from"], f["date_to"]), (["2026-12-20"], ["2026-12-20"])
        )

    def test_the_decimals_setting_is_kept_and_anything_else_is_dropped(self):
        for saved, sent in (
            ("0", ["0"]),
            ("2", ["2"]),
            (0, ["0"]),
            ("7", None),
            (None, None),
        ):
            with self.subTest(saved=saved):
                self.assertEqual(
                    quick.card_form(quick.clean_card(card(decimals=saved))).get(
                        "decimals"
                    ),
                    sent,
                )

    def test_the_slash_days_the_page_saves_keep_their_length(self):
        c = quick.clean_card(
            card(period="range", **{"from": "2026/11/01", "to": "2026/11/06"})
        )
        f = quick.card_form(c, today=self.TODAY)
        self.assertEqual(
            (f["date_from"], f["date_to"]), (["2026-12-15"], ["2026-12-20"])
        )

    def test_a_day_that_cannot_be_read_is_passed_on_for_the_message(self):
        for a, b in (("x", "2026-11-05"), ("2026-11-05", "bad")):
            with self.subTest(a=a, b=b):
                f = quick.card_form(
                    {"m": ["A"], "period": "range", "from": a, "to": b},
                    today=self.TODAY,
                )
                self.assertEqual((f["date_from"], f["date_to"]), ([a], [b]))

    def test_a_card_whose_days_are_missing_or_backwards_becomes_today_only(
        self,
    ):
        for a, b in (("", ""), ("2026-11-09", "2026-11-05")):
            with self.subTest(a=a, b=b):
                f = quick.card_form(
                    {"m": ["A"], "period": "range", "from": a, "to": b},
                    today=self.TODAY,
                )
                self.assertEqual(
                    (f["date_from"], f["date_to"]),
                    (["2026-12-20"], ["2026-12-20"]),
                )
        f = quick.card_form({"m": ["A"], "period": "range"}, today=self.TODAY)
        self.assertEqual(
            (f["date_from"], f["date_to"]), (["2026-12-20"], ["2026-12-20"])
        )
        for half in ({"from": "2026-11-05"}, {"to": "2026-11-05"}):
            with self.subTest(half=half):
                f = quick.card_form(
                    {"m": ["A"], "period": "range", **half}, today=self.TODAY
                )
                self.assertEqual(
                    (f["date_from"], f["date_to"]),
                    (["2026-12-20"], ["2026-12-20"]),
                )

    def test_without_a_given_day_it_is_counted_from_the_real_today(self):
        c = quick.clean_card(
            card(period="range", **{"from": "2026-11-01", "to": "2026-11-03"})
        )
        real = datetime.date.today()
        f = quick.card_form(c)
        self.assertEqual(
            (f["date_from"], f["date_to"]),
            (
                [(real - datetime.timedelta(days=2)).isoformat()],
                [real.isoformat()],
            ),
        )

    def test_the_time_window_is_passed_on_when_the_card_has_one(self):
        c = quick.clean_card(
            card(
                period="range",
                with_time=True,
                time_from="08:00",
                time_to="18:30",
                **{"from": "2026-11-01", "to": "2026-11-02"},
            )
        )
        f = quick.card_form(c, today=self.TODAY)
        self.assertEqual(
            (f["with_time"], f["time_from"], f["time_to"]),
            (["1"], ["08:00"], ["18:30"]),
        )
        f = quick.card_form(
            {
                "m": ["A"],
                "period": "range",
                "from": "2026-11-01",
                "to": "2026-11-02",
                "with_time": True,
            },
            today=self.TODAY,
        )
        self.assertEqual((f["time_from"], f["time_to"]), ([""], [""]))


class RememberedTicks(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "last.json"

    def test_each_account_gets_back_its_own_ticks(self):
        quick.remember(
            "admin",
            {
                "db": ["BONM"],
                "machine": ["A", "B"],
                "item": ["HDm"],
                "period": ["latest"],
            },
            self.path,
        )
        quick.remember("op", {"db": ["CNTV"], "machine": ["C"]}, self.path)
        self.assertEqual(
            quick.last("admin", self.path),
            {
                "db": ["BONM"],
                "machine": ["A", "B"],
                "item": ["HDm"],
                "period": ["latest"],
            },
        )
        self.assertEqual(
            quick.last("op", self.path), {"db": ["CNTV"], "machine": ["C"]}
        )
        self.assertEqual(quick.last("nobody", self.path), {})

    def test_the_ticks_of_one_account_are_replaced_not_added_to(self):
        quick.remember(
            "admin", {"machine": ["A", "B"], "item": ["X"]}, self.path
        )
        quick.remember("admin", {"machine": ["C"]}, self.path)
        self.assertEqual(quick.last("admin", self.path), {"machine": ["C"]})

    def test_only_the_report_choices_are_kept_not_titles_limits_or_decimals(
        self,
    ):
        form = {
            "db": ["BONM"],
            "machine": ["A"],
            "item": ["X"],
            "period": ["range"],
            "date_from": ["2026-11-01"],
            "date_to": ["2026-11-05"],
            "with_time": ["1"],
            "time_from": ["08:00"],
            "time_to": ["18:00"],
            "fmt": ["pdf"],
            "outdir": ["D:/报告"],
            "printer": ["HP"],
            "title": ["表头"],
            "decimals": ["2"],
            "th_all": ["{}"],
            "name": ["文件名"],
        }
        quick.remember("admin", form, self.path)
        want = {
            k: v
            for k, v in form.items()
            if k not in ("title", "decimals", "th_all", "name")
        }
        self.assertEqual(quick.last("admin", self.path), want)
        self.assertEqual(set(quick.KEYS), set(want))

    def test_empty_choices_are_not_stored(self):
        quick.remember(
            "admin", {"db": [], "machine": ["A"], "item": [""]}, self.path
        )
        self.assertEqual(
            quick.last("admin", self.path), {"machine": ["A"], "item": [""]}
        )
        self.assertEqual(
            json.loads(self.path.read_text(encoding="utf-8"))["admin"].keys(),
            {"machine", "item"},
        )

    def test_values_are_cut_to_128_characters_and_500_entries(self):
        quick.remember(
            "admin",
            {
                "machine": [f"M{i}" for i in range(600)],
                "db": ["x" * 129],
                "item": ["y" * 128],
            },
            self.path,
        )
        got = quick.last("admin", self.path)
        self.assertEqual(
            (len(got["machine"]), got["machine"][-1]), (500, "M499")
        )
        self.assertEqual((got["db"], got["item"]), (["x" * 128], ["y" * 128]))

    def test_control_characters_are_removed_from_what_is_stored(self):
        quick.remember("admin", {"machine": ["A\x00\x1fB", "\x07"]}, self.path)
        self.assertEqual(
            quick.last("admin", self.path), {"machine": ["AB", ""]}
        )

    def test_the_file_is_not_written_again_when_nothing_changed(self):
        quick.remember("admin", {"machine": ["A"]}, self.path)
        with patch.object(quick, "_write") as write:
            quick.remember("admin", {"machine": ["A"]}, self.path)
            write.assert_not_called()
            quick.remember("admin", {"machine": ["B"]}, self.path)
            write.assert_called_once()

    def test_a_damaged_file_is_started_over_and_other_accounts_survive_a_new_tick(
        self,
    ):
        for text in ("{", "[]", '"x"', "null"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                quick.remember("admin", {"machine": ["A"]}, self.path)
                self.assertEqual(
                    quick.last("admin", self.path), {"machine": ["A"]}
                )
        quick.remember("op", {"machine": ["Z"]}, self.path)
        self.assertEqual(quick.last("admin", self.path), {"machine": ["A"]})

    def test_a_folder_that_cannot_be_written_only_means_nothing_is_remembered(
        self,
    ):
        missing = Path(self.dir.name) / "no" / "such" / "last.json"
        quick.remember("admin", {"machine": ["A"]}, missing)
        self.assertEqual(quick.last("admin", missing), {})

    def test_the_default_file_is_used_when_no_path_is_given(self):
        quick_last = Path(self.dir.name) / "default.json"
        with patch.object(quick, "LAST_PATH", quick_last):
            quick.remember("admin", {"machine": ["A"]})
            self.assertEqual(quick.last("admin"), {"machine": ["A"]})
        self.assertTrue(quick_last.exists())

    def test_last_ignores_unknown_keys_and_values_that_are_not_lists(self):
        self.path.write_text(
            json.dumps(
                {
                    "admin": {
                        "machine": ["A", 2],
                        "item": "X",
                        "title": ["表头"],
                        "db": [],
                    },
                    "bad": ["x"],
                    "worse": "text",
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(
            quick.last("admin", self.path), {"machine": ["A", "2"], "db": []}
        )
        self.assertEqual(quick.last("bad", self.path), {})
        self.assertEqual(quick.last("worse", self.path), {})

    def test_last_of_a_missing_or_damaged_file_is_empty(self):
        self.assertEqual(quick.last("admin", self.path), {})
        for text in ("{", "[]", "5", "null"):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(quick.last("admin", self.path), {})


if __name__ == "__main__":
    unittest.main()
