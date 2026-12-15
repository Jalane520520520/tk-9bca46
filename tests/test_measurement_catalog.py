import csv
import datetime
import re
import unittest
from pathlib import Path

from spm_report import decode, web
from spm_report import measurement_catalog as catalog
from spm_report.config import Settings, load_settings
from spm_report.model import Machine, Reading
from spm_report.render_report import table_rows
from spm_report.sources.csvdump import NOTES, CsvSource
from spm_report.sources.sql import SqlSource, check_read_only, load_queries
from tests.records import record

SHOCK = {"RPM": 745, "HDm": 30, "HDc": 20}
OTHER_DBS = (
    Path(__file__).parent / "fixtures" / "other_db_samples_2026-12-15.tsv"
)
SITEDB = Path(__file__).parent / "fixtures" / "sitedb_samples_2026-12-14.tsv"


class CatalogTest(unittest.TestCase):
    def record(self, assignment, title, cut=None):
        raw = record(decode.SHOCK, title, SHOCK, assignment)
        return {
            "assignment": assignment,
            "tech_name": title,
            "symcache": raw[:cut],
        }

    def test_real_export_contains_four_groups_not_four_decoders(self):
        source = CsvSource()
        groups = source.measurement_catalog("BONM")
        self.assertEqual([g["assignment"] for g in groups], [1, 2, 3, 4])
        self.assertEqual(
            [v["label"] for v in groups[0]["values"]], ["HDm", "HDc"]
        )
        self.assertEqual(
            [v["key"] for v in groups[2]["values"]],
            ["位移Rms", "速度Rms", "加速度Rms", "速度峰值", "速度峰峰值"],
        )
        self.assertEqual(
            [v["supported"] for v in groups[2]["values"]], [True] * 5
        )

    def test_same_assignment_distinct_variants_are_not_collapsed(self):
        tech = [
            {"assignment": 1, "tech_name": "HDm/HDc"},
            {"assignment": 1, "tech_name": "LR HR dBm dBc"},
        ]
        groups = catalog.build_catalog(
            tech, [self.record(1, t["tech_name"]) for t in tech]
        )
        self.assertEqual(len(groups), 2)
        self.assertTrue(all(v["supported"] for v in groups[0]["values"]))
        self.assertEqual(
            [v["label"] for v in groups[1]["values"]],
            ["LR", "HR", "dBm", "dBc"],
        )
        self.assertTrue(all(not v["supported"] for v in groups[1]["values"]))
        self.assertIsNone(catalog.kind_of("LR HR dBm dBc", decode.SHOCK))

    def test_empty_database_does_not_invent_standard_groups(self):
        self.assertEqual(catalog.build_catalog([], []), [])

    def test_only_real_record_fields_can_be_enabled(self):
        groups = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}],
            [self.record(1, "HDm/HDc", -48)],
        )
        self.assertEqual(
            [(v["label"], v["supported"]) for v in groups[0]["values"]],
            [("HDm", True), ("HDc", False)],
        )

    def test_configured_but_unmeasured_fields_explicitly_disabled(self):
        groups = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}], []
        )
        self.assertTrue(all(not v["supported"] for v in groups[0]["values"]))
        self.assertTrue(
            all(v["reason"] == catalog.NO_RECORDS for v in groups[0]["values"])
        )

    def test_bad_hex_does_not_enable_fields(self):
        groups = catalog.build_catalog(
            [],
            [{"assignment": 1, "tech_name": "HDm/HDc", "symcache": "not hex"}],
        )
        self.assertTrue(all(not v["supported"] for v in groups[0]["values"]))

    def test_known_assignment_with_unknown_family_not_guessed(self):
        self.assertIsNone(catalog.kind_of("随便起的名字", 9))
        self.assertIsNone(catalog.kind_of("随便起的名字"))

    def test_family_comes_from_the_record_not_the_assignment_number(self):
        # SITEDB：序号 1 在有的测点是冲击脉冲，在有的测点是振动速度。
        shock = record(
            decode.SHOCK, "现场起的名字", SHOCK, assignment=1, version=8
        )
        speed = record(
            decode.VIBRATION,
            "现场起的名字",
            {"RPM": 745, "速度Rms": 2.5},
            assignment=1,
            version=8,
        )
        groups = catalog.build_catalog(
            [],
            [
                {"assignment": 1, "tech_name": "现场起的名字", "symcache": b}
                for b in (shock, speed)
            ],
        )
        self.assertEqual([g["kind"] for g in groups], [1, 2])
        self.assertEqual(
            catalog.read_record(speed, "现场起的名字")[1]["速度Rms"], 2.5
        )

    def test_unverified_marker_enables_nothing(self):
        raw = record(
            decode.SHOCK,
            "高清冲击脉冲",
            SHOCK,
            version=8,
            marker=bytes.fromhex("ffffffffff"),
        )
        self.assertIsNotNone(decode.parse_record(raw))
        self.assertEqual(decode.decode_symcache(raw), {})
        groups = catalog.build_catalog(
            [],
            [{"assignment": 1, "tech_name": "高清冲击脉冲", "symcache": raw}],
        )
        self.assertTrue(all(not v["supported"] for v in groups[0]["values"]))

    def test_sitedb_site_records_carry_their_own_time_and_assignment(self):
        rows = [line.split("\t") for line in SITEDB.read_text().splitlines()]
        self.assertEqual(len(rows), 32)
        for _, assignment, when, raw in rows:
            rec = decode.parse_record(bytes.fromhex(raw))
            self.assertIsNotNone(rec)
            self.assertEqual(rec.assignment, int(assignment))
            gap = rec.measured_at - datetime.datetime.strptime(
                when, "%Y-%m-%d %H:%M:%S"
            )
            self.assertLessEqual(abs(gap.total_seconds()), 2)

    def test_sitedb_values_match_what_condmaster_shows(self):
        shown = {
            ("1", "2024-07-23 11:12:23"): {"RPM": 1493.7, "HDm": 35, "HDc": 7},
            ("1", "2024-07-23 11:07:23"): {"RPM": 1493.9, "HDm": 35, "HDc": 6},
            ("2", "2024-07-23 11:10:57"): {"RPM": 1493.8, "HDm": 36, "HDc": 22},
            ("2", "2024-07-23 11:05:57"): {"RPM": 1493.9, "HDm": 35, "HDc": 22},
            ("11", "2024-07-23 09:56:51"): {
                "RPM": 1493.8,
                "HDm": 34,
                "HDc": 18,
            },
            ("11", "2024-07-22 17:13:07"): {
                "RPM": 1494.2,
                "HDm": 34,
                "HDc": 20,
            },
            ("10", "2024-07-22 15:47:36"): {
                "位移Rms": 1.10,
                "速度Rms": 0.35,
                "加速度Rms": 1.99,
                "速度峰值": 2.26,
                "速度峰峰值": 3.70,
            },
            ("10", "2024-07-22 15:07:17"): {
                "位移Rms": 1.14,
                "速度Rms": 0.34,
                "加速度Rms": 1.82,
                "速度峰值": 1.46,
                "速度峰峰值": 2.92,
            },
            ("11", "2024-07-23 09:53:03"): {
                "位移Rms": 0.68,
                "速度Rms": 0.25,
                "加速度Rms": 1.58,
                "速度峰值": 1.23,
                "速度峰峰值": 2.45,
            },
            ("11", "2024-07-22 17:10:55"): {
                "位移Rms": 0.66,
                "速度Rms": 0.28,
                "加速度Rms": 1.99,
                "速度峰值": 1.27,
                "速度峰峰值": 2.41,
            },
            ("10", "2024-07-22 16:30:56"): {"RPM": 1494.0, "HDrp": 21},
            ("10", "2024-07-22 16:25:51"): {"RPM": 1494.0, "HDrp": 21},
            ("11", "2024-07-23 09:52:50"): {"RPM": 1493.6, "HDrp": 23},
            ("11", "2024-07-22 17:14:44"): {"RPM": 1494.2, "HDrp": 25},
            ("51", "2024-07-23 10:07:57"): {"RPM": 1500.0, "HDrp": 36},
            ("51", "2024-07-23 09:40:13"): {"RPM": 1500.0, "HDrp": -8},
        }
        rows = {
            (p, when): raw
            for p, _, when, raw in (
                l.split("\t")
                for l in SITEDB.read_text().splitlines()  # noqa: E741
            )
        }
        for key, expected in shown.items():
            got = decode.decode_symcache(rows[key])
            for name, value in expected.items():
                tolerance = (
                    0.5
                    if name.startswith("HD")
                    else 0.051
                    if name == "RPM"
                    else 0.0051
                )
                self.assertAlmostEqual(
                    got[name], value, delta=tolerance, msg=f"{key} {name}"
                )

    def test_records_of_the_other_databases_are_read(self):
        want = {
            4: {"RPM", "HDm", "HDc"},
            7: {"RPM", "HDrp"},
            0: {
                "RPM",
                "位移Rms",
                "速度Rms",
                "加速度Rms",
                "速度峰值",
                "速度峰峰值",
            },
        }
        rows = [
            line.split("\t")
            for line in OTHER_DBS.read_text(encoding="utf-8").splitlines()
        ]
        self.assertTrue(rows)
        for db, tech, point, when, raw in rows:
            with self.subTest(db=db, tech=tech):
                rec = decode.parse_record(bytes.fromhex(raw))
                got = decode.decode_symcache(raw)
                self.assertEqual(set(got), want[rec.family])
                self.assertTrue(decode.looks_valid(got))
                if rec.family == 4:
                    self.assertGreater(got["HDm"], got["HDc"])
                if rec.family == 0:
                    self.assertLessEqual(got["速度Rms"], got["速度峰值"])
                    self.assertLessEqual(got["速度峰值"], got["速度峰峰值"])

    def test_unknown_stored_value_is_not_guessed(self):
        raw = record(
            decode.SHOCK,
            "高清冲击脉冲",
            SHOCK,
            version=8,
            marker=bytes.fromhex("0003001902"),
        )
        self.assertEqual(decode.decode_symcache(raw), {})

    def test_real_140_records_decoder_does_not_fabricate_unsupported_fields(
        self,
    ):
        with (NOTES / "所有测点最近两条data.csv").open(
            encoding="utf-8-sig"
        ) as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 140)
        for row in rows:
            got = catalog.read_record(
                row["symcache_hex"], row.get("TechName", "")
            )[1]
            self.assertFalse({"LR", "HR", "dBm", "dBc"} & got.keys())
            if row["AssignmentInt"] == "3":
                self.assertEqual(
                    set(got),
                    {
                        "RPM",
                        "位移Rms",
                        "速度Rms",
                        "加速度Rms",
                        "速度峰值",
                        "速度峰峰值",
                    },
                )

    def test_acceleration_matches_original_condmaster_excel(self):
        from tools.check_measurement_truth import matched_truth

        try:
            _, matches = matched_truth()
        except ImportError:
            self.skipTest(
                "openpyxl is needed only for original Excel verification"
            )
        checked = 0
        for truth, raw in matches:
            if raw["AssignmentInt"] != "3":
                continue
            got = decode.decode_symcache(raw["symcache_hex"], 3)
            for key, column in [
                ("RPM", "RPM1"),
                ("位移Rms", "位移, Rms (RMS)"),
                ("速度Rms", "速度, Rms (RMS)"),
                ("加速度Rms", "加速度, Rms (RMS)"),
            ]:
                self.assertAlmostEqual(got[key], truth[column], places=4)
            checked += 1
        self.assertEqual(checked, 8)

    def test_acceleration_choice_does_not_merge_with_velocity_readings(self):
        source = CsvSource()
        groups = source.measurement_catalog("BONM")
        speed = {v["label"] for v in groups[1]["values"]}
        accel = {v["label"] for v in groups[2]["values"] if v["supported"]}
        self.assertFalse(speed & accel)
        self.assertEqual(len(accel), 5)
        m = next(m for m in source.list_machines("BONM") if m.no == "YM-7001")
        rows = source.readings("BONM", m)
        label = next(
            v["label"] for v in groups[2]["values"] if v["key"] == "速度Rms"
        )
        table = table_rows(rows, [label])
        self.assertEqual(table[0][4], "0.01")

    def test_unverified_technique_does_not_claim_zero_measurements(self):
        class Unknown(DatabaseChoicesTest.Source):
            def measurement_catalog(self, db):
                return catalog.build_catalog(
                    [{"assignment": 9, "tech_name": "现场新技术"}], []
                )

        _, html = web._db_section(Unknown(), "HD", {}, "admin")
        self.assertNotIn("（0 项）", html)
        self.assertIn("无记录", html)

    def test_window_uses_fang_category_names_and_plain_value_names(self):
        _, html = web._db_section(CsvSource(), "BONM", {}, "admin")
        heads = re.findall(r"<div class=cap><b>([^<]+)</b>", html)
        self.assertEqual(
            heads, ["冲击脉冲", "振动速度", "振动加速度", "高清包络"]
        )
        self.assertNotIn("· 加速度技术", html)
        self.assertIn("value='速度 RMS（加速度）'>速度 RMS<", html)
        self.assertIn("100 阶次, 1600 线数，HDm/HDc", html)

    def test_shock_pulse_lists_all_six_and_only_verified_are_tickable(self):
        groups = catalog.display_groups(CsvSource().measurement_catalog("BONM"))
        sp = groups[0]
        self.assertEqual(
            [v["label"] for v in sp["values"]],
            ["HDm", "HDc", "LR", "HR", "dBm", "dBc"],
        )
        self.assertEqual(
            [v["supported"] for v in sp["values"]],
            [True, True, False, False, False, False],
        )
        self.assertTrue(
            all(v["reason"] == catalog.NO_RECORDS for v in sp["values"][2:])
        )
        self.assertNotIn("HDrp", [v["label"] for v in sp["values"]])
        self.assertEqual(
            catalog.category(4, "100 阶次, 3200 线数，高清包络值"), "高清包络"
        )
        self.assertEqual(
            catalog.category(3, "5000 Hz, 6400 线数，振动加速度"), "振动加速度"
        )

    def test_acceleration_decoder_rejects_wrong_record_header(self):
        self.assertEqual(decode.decode_symcache(bytes(240), 3), {})

    def test_nonfinite_and_truncated_data_not_reported_as_numbers(self):
        raw = record(
            decode.SHOCK,
            "HDm/HDc",
            {"RPM": 745, "HDm": float("nan"), "HDc": float("inf")},
        )
        self.assertEqual(decode.decode_symcache(raw, 1), {"RPM": 745.0})
        self.assertEqual(decode.decode_symcache("bad hex", 1), {})
        self.assertEqual(decode.decode_symcache(b"", 1), {})


class DatabaseChoicesTest(unittest.TestCase):
    def setUp(self):
        self.old = dict(web.STATE)
        self.addCleanup(self.restore)
        web.STATE["settings"] = load_settings()

    def restore(self):
        web.STATE.clear()
        web.STATE.update(self.old)

    class Source:
        def list_databases(self):
            return ["HD", "LR", "EMPTY"]

        def list_machines(self, db):
            return [Machine("1", "M", "机组")]

        def readings(self, db, m):
            return [
                Reading(
                    "P", "测点", "HDm", 10, "HDn", datetime.datetime(2026, 1, 1)
                )
            ]

        def measurement_catalog(self, db):
            if db == "EMPTY":
                return []
            title = "HDm/HDc" if db == "HD" else "LR HR dBm dBc"
            return catalog.build_catalog(
                [{"assignment": 1, "tech_name": title}],
                [
                    {
                        "assignment": 1,
                        "tech_name": title,
                        "symcache": record(decode.SHOCK, title, SHOCK),
                    }
                ],
            )

    def test_database_switch_changes_choices_not_just_header(self):
        src = self.Source()
        _, hd = web._db_section(src, "HD", {}, "admin")
        _, lr = web._db_section(src, "LR", {}, "admin")
        self.assertIn("value='HDm' checked", hd)
        self.assertIn("value='HDm' disabled", lr)
        for label in ("LR", "HR", "dBm", "dBc"):
            self.assertIn(f"value='{label}' disabled", lr)
            self.assertIn(f"value='{label}' disabled", hd)
        self.assertIn("不支持", lr)
        self.assertNotIn("value='HDm' checked", lr)
        _, empty = web._db_section(src, "EMPTY", {}, "admin")
        self.assertNotIn("name=item", empty)
        self.assertIn("未配置测量技术", empty)

    def test_manually_submitted_unverified_or_stale_field_is_rejected(self):
        web.STATE["source"] = self.Source()
        for db, label in [("LR", "LR"), ("LR", "HDm"), ("EMPTY", "HDrp")]:
            result, why = web.selection(
                {
                    "db": [db],
                    "machine": ["M"],
                    "item": [label],
                    "period": ["latest"],
                }
            )
            self.assertIsNone(result)
            self.assertIn("无数据", why)

    def test_any_verified_source_item_reaches_report_with_its_unit(self):
        t = datetime.datetime(2026, 1, 1)
        rows = table_rows([Reading("P", "测点", "LR", 12.34, "dB", t)], ["LR"])
        self.assertEqual(rows[0][2:5], ["LR", "dB", "12.34"])

    def test_true_empty_real_adapter_has_no_fallback(self):
        class Empty:
            def techniques(self, db):
                return {}

        self.assertEqual(web.measurement_catalog(Empty(), "x"), [])


class SqlCatalogTest(unittest.TestCase):
    def test_queries_include_technique_three_without_legacy_filter(self):
        queries = load_queries()
        self.assertNotIn("IN (1, 2, 4)", queries["measurements"])
        self.assertIn("TechName", queries["measurements"])
        for sql in queries.values():
            check_read_only(sql)

    def test_sql_catalog_preserves_unverified_acceleration(self):
        src = SqlSource(Settings(), {})
        data = {
            "techniques": [{"assignment": 3, "tech_name": "振动加速度"}],
            "measurement_catalog": [
                {"assignment": 3, "tech_name": "振动加速度", "symcache": b"raw"}
            ],
        }
        calls = []
        src._run = lambda db, name, params=(): (calls.append(name), data[name])[
            1
        ]
        result = src.measurement_catalog("site")
        self.assertEqual(result[0]["assignment"], 3)
        self.assertTrue(result[0]["values"])
        self.assertTrue(
            all(
                not v["supported"] and v["reason"] == "不支持"
                for v in result[0]["values"]
            )
        )
        src.measurement_catalog("site")
        self.assertEqual(calls, ["techniques", "measurement_catalog"])

    def test_sql_decoder_does_not_relabel_lr_as_hdm(self):
        src = SqlSource(Settings(), {})
        src._run = lambda db, name, params=(): (
            [{"point_id": 1, "point_no": "P", "point_name": "测点"}]
            if name == "points"
            else [
                {
                    "point_id": 1,
                    "assignment": 1,
                    "tech_name": "LR HR dBm dBc",
                    "symcache": record(decode.SHOCK, "LR HR dBm dBc", SHOCK),
                    "measured_at": None,
                }
            ]
        )
        rows = src.readings("site", Machine("M", "M", "机组"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].technique, "")
        self.assertIsNone(rows[0].value)


class DuplicateNoteTest(unittest.TestCase):
    def test_echoing_names_are_dropped(self):
        self.assertTrue(
            web._echoes_group("HDm/HDc", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertTrue(web._echoes_group("高清包络值", "高清包络", ["HDrp"]))
        self.assertTrue(web._echoes_group("振动速度", "振动速度", ["速度 RMS"]))
        self.assertTrue(
            web._echoes_group("HDm、HDc", "冲击脉冲", ["HDc", "HDm"])
        )

    def test_names_that_add_information_are_kept(self):
        self.assertFalse(
            web._echoes_group("MP-A 技术", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertFalse(
            web._echoes_group("HDm/HDc/LR", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertTrue(web._echoes_group("", "", ["HDm"]))
        self.assertFalse(
            web._echoes_group(
                "1000 Hz, 1600 线数，振动速度", "振动速度", ["速度 RMS"]
            )
        )


if __name__ == "__main__":
    unittest.main()
