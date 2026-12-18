import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spm_report import quick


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
