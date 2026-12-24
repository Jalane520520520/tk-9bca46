import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    render_layout,
    ui_settings,
    web_dbchoice,
    web_form,
    web_preview,
)
from spm_report.config import ReportConfig
from spm_report.model import Machine, Reading
from spm_report.sources import DbError
from tests.real_export import (
    DATABASE,
    RENAMED,
    SECOND,
    Databases,
    real_machine,
    real_source,
)
from tests.web_support import VELOCITY, D, F, Web, png, save_admin_limits, vel


class Thresholds(Web):
    def setUp(self):
        super().setUp()
        save_admin_limits()

    def test_a_device_with_its_own_numbers_uses_them_and_the_rest_use_the_shared_set(
        self,
    ):
        th = web_form.Thresholds({"all": 1}, {"M-1": {"own": 2}})
        self.assertEqual(th("M-1"), {"own": 2})
        self.assertEqual(th("M-2"), {"all": 1})
        self.assertEqual((th.glob, th.per), ({"all": 1}, {"M-1": {"own": 2}}))

    def test_nothing_in_the_form_means_what_was_saved(self):
        ui = ui_settings.load()
        ui["device_thresholds"] = {"M-1": {"速度 RMS": {"正常": 1.0}}}
        ui_settings.save(ui)
        th = web_form.form_thresholds({})
        self.assertEqual(th("M-1")["速度 RMS"], {"正常": 1.0})
        self.assertEqual(
            th("M-2")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )

    def test_the_window_numbers_win_over_the_saved_ones(self):
        got = json.dumps(
            {
                "": {"速度 RMS": {"正常": "1", "预警": "2", "停机": "3"}},
                "M-1": {"速度 RMS": {"停机": "9.5"}},
            }
        )
        th = web_form.form_thresholds({"th_all": [got]})
        self.assertEqual(
            th("M-2")["速度 RMS"], {"正常": 1.0, "预警": 2.0, "停机": 3.0}
        )
        self.assertEqual(th("M-1")["速度 RMS"], {"停机": 9.5})
        self.assertEqual(th("M-1")["HDm"], {})

    def test_not_numbers_are_dropped(self):
        got = json.dumps(
            {"": {"速度 RMS": {"正常": "abc", "预警": "nan", "停机": "inf"}}}
        )
        th = web_form.form_thresholds({"th_all": [got]})
        self.assertEqual(th("M-5")["速度 RMS"], {})

    def test_unreadable_window_data_keeps_what_was_saved(self):
        for bad in ("{oops", "[1,2]", "5", '"x"'):
            with self.subTest(bad):
                th = web_form.form_thresholds({"th_all": [bad]})
                self.assertEqual(
                    th("M-1")["速度 RMS"],
                    {"正常": 2.8, "预警": 4.5, "停机": 7.2},
                )
                self.assertEqual(th.per, {})

    def test_an_empty_window_value_clears_nothing_extra(self):
        th = web_form.form_thresholds({"th_all": [""]})
        self.assertEqual(
            th("M-1")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )

    def test_a_blank_device_key_is_not_a_device(self):
        got = json.dumps({"": {}, "M-1": {"速度 RMS": {"正常": 1}}})
        th = web_form.form_thresholds({"th_all": [got]})
        self.assertEqual(list(th.per), ["M-1"])

    def test_device_keys_are_cut_at_128_characters_and_non_tables_ignored(self):
        got = json.dumps(
            {"x" * 200: {"速度 RMS": {"正常": 1}}, "M-2": "no", "M-3": []}
        )
        th = web_form.form_thresholds({"th_all": [got]})
        self.assertEqual(list(th.per), ["x" * 128])

    def test_one_table_in_an_old_window_is_the_shared_set(self):
        f = {
            "title": ["x"],
            "th|速度 RMS|正常": ["5"],
            "th|速度 RMS|预警": [""],
            "th|速度 RMS|停机": ["abc"],
        }
        saved = ui_settings.load()["thresholds"]["速度 RMS"].get("停机")
        th = web_form.form_thresholds(f)
        # empty removes the limit; "abc" keeps the saved one (P-20, ticket 49)
        want = {"正常": 5.0, **({} if saved is None else {"停机": saved})}
        self.assertEqual(th.glob["速度 RMS"], want)
        self.assertEqual(th.per, {})

    def test_a_form_without_title_or_th_all_does_not_touch_the_saved_numbers(
        self,
    ):
        th = web_form.form_thresholds({"th|速度 RMS|正常": ["5"]})
        self.assertEqual(th.glob["速度 RMS"]["正常"], 2.8)


class Estimate(Web):
    def test_pages_for_one_and_for_several_devices(self):
        self.assertEqual(
            web_form.estimate_text(F()),
            {"text": "预计 1 页", "warn": False, "total": 1},
        )
        got = web_form.estimate_text(F(machine=("M-1", "M-2")))
        self.assertEqual(
            got,
            {
                "text": "预计 2 页（M-1 1 页，M-2 1 页）",
                "warn": False,
                "total": 2,
            },
        )

    def test_a_problem_becomes_the_text_with_no_pages(self):
        self.assertEqual(
            web_form.estimate_text(F(db="")),
            {"text": "预计页数：请先选择数据库", "warn": False, "total": 0},
        )
        self.assertEqual(
            web_form.estimate_text(F(machine=())),
            {
                "text": "预计页数：请至少选择一台设备和一个测量值",
                "warn": False,
                "total": 0,
            },
        )

    def test_more_pages_than_the_warning_limit_adds_the_reminder(self):
        with mock.patch.object(render_layout, "PAGE_WARN", 1):
            got = web_form.estimate_text(F(machine=("M-1", "M-2")))
        self.assertTrue(got["warn"])
        self.assertEqual(
            got["text"],
            "预计 2 页（M-1 1 页，M-2 1 页）。超过 1 页，打印前请确认",
        )

    def test_exactly_the_limit_is_still_fine(self):
        with mock.patch.object(render_layout, "PAGE_WARN", 2):
            got = web_form.estimate_text(F(machine=("M-1", "M-2")))
        self.assertFalse(got["warn"])
        self.assertEqual(got["text"], "预计 2 页（M-1 1 页，M-2 1 页）")

    def test_the_limit_is_ten_pages(self):
        self.assertEqual(render_layout.PAGE_WARN, 10)

    def test_a_long_period_runs_over_ten_pages_and_warns(self):
        many = [
            vel(1.0 + i / 100, D(2026, 11, 1) + datetime.timedelta(hours=i))
            for i in range(700)
        ]
        self.src.by_no["M-1"] = many
        got = web_form.estimate_text(
            F(date_from="2026/11/01", date_to="2026/12/31")
        )
        self.assertGreater(got["total"], 10)
        self.assertTrue(got["warn"])
        self.assertTrue(got["text"].endswith("。超过 10 页，打印前请确认"))
        self.assertTrue(got["text"].startswith(f"预计 {got['total']} 页"))


class HasMachine(unittest.TestCase):
    """Which Database holds a Machine, on the Client's real Databases (tests/real_export.py):
    D-00001 is only in DATABASE, its renamed copy RENAMED only in SECOND."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.src = Databases(self.folder)
        self.asked = []
        readable = self.src.list_machines

        def list_machines(database):
            self.asked.append(database)
            return readable(database)

        self.src.list_machines = list_machines

    def renamed_in_first(self, old, new):
        """DATABASE with Machine `old` numbered `new`: the recorded copies have no such number."""
        self.src.copies[DATABASE] = real_source(
            self.folder / "renamed",
            edit=lambda name, text: (
                text.replace(old, new) if name == "设备表.csv" else text
            ),
        )

    def test_found_in_the_page_database_or_any_other(self):
        has = web_dbchoice._has_machine
        self.assertTrue(has(self.src, "D-00001", DATABASE))
        self.assertTrue(has(self.src, RENAMED, DATABASE))
        self.assertTrue(has(self.src, RENAMED))
        self.assertFalse(has(self.src, "M-77", DATABASE))

    def test_the_database_that_holds_a_machine_is_named(self):
        self.assertEqual(web_dbchoice.machine_db(self.src, RENAMED), SECOND)
        self.assertEqual(
            web_dbchoice.machine_db(self.src, "D-00001", SECOND), DATABASE
        )

    def test_a_machine_in_both_databases_belongs_to_the_page_database(self):
        for db in (DATABASE, SECOND):
            with self.subTest(db):
                self.assertEqual(
                    web_dbchoice.machine_db(self.src, "YM-7001A", db), db
                )

    def test_the_page_database_is_asked_first(self):
        web_dbchoice._has_machine(self.src, RENAMED, SECOND)
        self.assertEqual(self.asked, [SECOND])
        self.asked.clear()
        web_dbchoice._has_machine(self.src, "D-00001", DATABASE)
        self.assertEqual(self.asked, [DATABASE])

    def test_the_other_databases_are_asked_once_each(self):
        web_dbchoice._has_machine(self.src, "none", SECOND)
        self.assertEqual(self.asked, [SECOND, DATABASE])

    def test_a_database_that_cannot_be_read_is_skipped(self):
        readable = self.src.list_machines

        def list_machines(database):
            if database == DATABASE:
                raise DbError("没有权限")
            return readable(database)

        self.src.list_machines = list_machines
        self.assertTrue(web_dbchoice._has_machine(self.src, RENAMED, DATABASE))
        self.assertFalse(
            web_dbchoice._has_machine(self.src, "D-00001", DATABASE)
        )

    def test_names_with_path_characters_are_refused_unless_the_database_has_them(
        self,
    ):
        # Picture files are named by render_word._safe, so `/ : ..` cannot leave the folder;
        # a machine numbered P-1/2 is a real machine (P-22, ticket 49).
        for no in (
            "",
            "a/b",
            "a\\b",
            "a:b",
            "a*b",
            "a?b",
            'a"b',
            "a<b",
            "a>b",
            "a|b",
            "..",
            "x..y",
        ):
            with self.subTest(no):
                self.assertFalse(
                    web_dbchoice._has_machine(self.src, no, DATABASE)
                )
        self.renamed_in_first("D-00001", "P-1/2")
        self.assertTrue(web_dbchoice._has_machine(self.src, "P-1/2", DATABASE))

    def test_a_name_with_a_dot_or_space_is_fine(self):
        self.renamed_in_first("D-00001", "A 1.2")
        self.assertTrue(web_dbchoice._has_machine(self.src, "A 1.2", DATABASE))


class TechniqueNames(unittest.TestCase):
    def test_reads_the_database_names(self):
        class S:
            def techniques(self, db):
                return {2: "振动速度 " + db}

        self.assertEqual(
            web_dbchoice.technique_names(S(), "d"), {2: "振动速度 d"}
        )

    def test_a_source_without_names_or_a_read_error_gives_nothing(self):
        class Boom:
            def techniques(self, db):
                raise DbError("x")

        self.assertEqual(web_dbchoice.technique_names(object(), "d"), {})
        self.assertEqual(web_dbchoice.technique_names(Boom(), "d"), {})

    def test_no_database_asks_nothing(self):
        class S:
            def techniques(self, db):
                raise AssertionError("must not be asked")

        self.assertEqual(web_dbchoice.technique_names(S(), ""), {})

    def test_fallback_names(self):
        self.assertEqual(
            web_dbchoice.FALLBACK_TECH,
            {1: "HDm/HDc", 2: "振动速度", 4: "高清包络值"},
        )


class Echoes(unittest.TestCase):
    def test_what_is_a_repeat(self):
        yes = [
            ("", "振动速度", []),
            ("振动速度", "振动速度", []),
            ("HDm/HDc", "冲击脉冲", ["HDm", "HDc"]),
            ("高清包络值", "高清包络", ["HDrp"]),
            ("高清包络", "高清包络", []),
            ("HDm、HDc", "x", ["HDm", "HDc"]),
            ("HDm，HDc", "x", ["HDm", "HDc"]),
            ("HDm,HDc", "x", ["HDm", "HDc"]),
            ("  ", "x", []),
            ("振动速度测量值", "振动速度", []),
            ("振动速度技术", "振动速度", []),
            ("速度 -", "速度", []),
            ("x", "", []),
            ("振动速度 /", "振动速度", []),
        ]
        for name, tech, labels in yes:
            with self.subTest((name, tech)):
                self.assertTrue(web_dbchoice._echoes_group(name, tech, labels))

    def test_what_is_worth_showing(self):
        no = [
            ("现场一号线", "振动速度", ["速度 RMS"]),
            ("HDm/LR", "冲击脉冲", ["HDm", "HDc"]),
            ("振动速度（备用）", "振动速度", []),
            ("HDm/HDc", "x", ["HDm"]),
            ("高清包络二", "高清包络", []),
        ]
        for name, tech, labels in no:
            with self.subTest((name, tech)):
                self.assertFalse(web_dbchoice._echoes_group(name, tech, labels))

    def test_the_slash_variants_are_split_into_labels(self):
        self.assertTrue(web_dbchoice._echoes_group("A/B", "x", ["A", "B"]))
        self.assertFalse(web_dbchoice._echoes_group("A/B", "x", ["A"]))
        self.assertFalse(web_dbchoice._echoes_group("A/C", "x", ["A", "B"]))


class Catalog(Web):
    def test_the_source_catalog_is_used_as_given(self):
        self.assertIs(
            web_dbchoice.measurement_catalog(self.src, "db1"), VELOCITY
        )

    def test_an_older_source_builds_groups_from_its_technique_names(self):
        class Old:
            def techniques(self, db):
                return {2: "振动速度"}

        got = web_dbchoice.measurement_catalog(Old(), "d")
        self.assertEqual([g["name"] for g in got], ["振动速度"])
        self.assertIn("速度 RMS", [v["label"] for v in got[0]["values"]])
        self.assertEqual(web_dbchoice.measurement_catalog(object(), "d"), [])

    def test_items_are_the_supported_values_with_their_unit(self):
        self.assertEqual(
            web_dbchoice.measurement_items(self.src, "db1"),
            [("速度 RMS", "mm/sec")],
        )

    def test_unsupported_values_are_not_offered_and_the_first_unit_wins(self):
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "a",
                "reason": "",
                "values": [
                    {
                        "key": "1",
                        "label": "速度 RMS",
                        "unit": "mm/sec",
                        "supported": True,
                        "reason": "",
                    },
                    {
                        "key": "2",
                        "label": "位移 Rms",
                        "unit": "µm",
                        "supported": False,
                        "reason": "不支持",
                    },
                ],
            },
            {
                "kind": 2,
                "assignment": 3,
                "name": "b",
                "reason": "",
                "values": [
                    {
                        "key": "3",
                        "label": "速度 RMS",
                        "unit": "in/s",
                        "supported": True,
                        "reason": "",
                    },
                    {
                        "key": "4",
                        "label": "HDrp",
                        "unit": "dB",
                        "supported": True,
                        "reason": "",
                    },
                ],
            },
        ]
        self.assertEqual(
            web_dbchoice.measurement_items(self.src, "db1"),
            [("速度 RMS", "mm/sec"), ("HDrp", "dB")],
        )

    def test_has_data(self):
        m1, m2 = self.src.machines["db1"]
        self.assertTrue(web_dbchoice.has_data(self.src, "db1", m1))
        self.src.by_no["M-2"] = [Reading("P1", "x", "", None, "", None)]
        self.assertFalse(web_dbchoice.has_data(self.src, "db1", m2))
        self.src.by_no["M-2"] = []
        self.assertFalse(web_dbchoice.has_data(self.src, "db1", m2))
        self.src.by_no["M-2"] = [
            Reading("P1", "x", "", None, "", None),
            vel(0.0, D(2026, 1, 1)),
        ]
        self.assertTrue(web_dbchoice.has_data(self.src, "db1", m2))


class PictureBox(Web):
    def box(self, no="M-1"):
        return web_preview._picture_box(
            real_machine(no=no, db="db1"),
            ReportConfig(picture_dir=self.tmp / "pics"),
        )

    def test_no_picture_shows_the_placeholder(self):
        self.assertEqual(
            self.box(), "<div class=ph style='top:2.33cm'>［测点图位置］</div>"
        )

    def test_a_wide_picture_fills_the_width_and_is_centred(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(40, 10))
        self.assertEqual(
            self.box(),
            "<img src='/picture?m=M-1&db=db1' style='left:4.700cm;top:1.500cm;"
            "width:8.000cm;height:2.000cm'>",
        )

    def test_a_tall_picture_is_cut_down_to_the_five_centimetre_height(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(10, 40))
        self.assertEqual(
            self.box(),
            "<img src='/picture?m=M-1&db=db1' style='left:8.075cm;top:0.000cm;"
            "width:1.250cm;height:5.000cm'>",
        )

    def test_a_picture_exactly_eight_by_five_keeps_its_size(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(80, 50))
        self.assertIn("width:8.000cm;height:5.000cm", self.box())

    def test_tif_cannot_be_shown_in_the_browser(self):
        (self.tmp / "pics" / "M-1.tif").write_bytes(b"II*\x00")
        self.assertEqual(
            self.box(),
            "<div class=ph style='top:2.33cm'>［TIF 图片无法在此预览，不影响报告输出］</div>",
        )
        (self.tmp / "pics" / "M-1.tif").unlink()
        (self.tmp / "pics" / "M-1.TIFF").write_bytes(b"II*\x00")
        self.assertIn("TIF 图片无法在此预览", self.box())

    def test_a_broken_picture_asks_for_a_new_upload(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(b"not a picture")
        self.assertEqual(
            self.box(),
            "<div class=ph style='top:2.33cm'>［测点图 M-1.png 无法读取，请重新上传］</div>",
        )

    def test_the_address_is_url_quoted_and_carries_the_database(self):
        (self.tmp / "pics" / "A B.png").write_bytes(png(40, 10))
        self.assertIn("src='/picture?m=A%20B&db=db1'", self.box("A B"))
        got = web_preview._picture_box(
            Machine("1", "A B", "泵"),
            ReportConfig(picture_dir=self.tmp / "pics"),
        )
        self.assertIn("src='/picture?m=A%20B&db='", got)


if __name__ == "__main__":
    unittest.main()
