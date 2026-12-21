import unittest

from spm_report import decode, web_dbchoice
from spm_report.config import Settings
from spm_report.model import Machine
from spm_report.sources.sql import SqlSource, check_read_only, load_queries
from tests.measurement_catalog_support import SHOCK
from tests.records import record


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
            web_dbchoice._echoes_group("HDm/HDc", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertTrue(
            web_dbchoice._echoes_group("高清包络值", "高清包络", ["HDrp"])
        )
        self.assertTrue(
            web_dbchoice._echoes_group("振动速度", "振动速度", ["速度 RMS"])
        )
        self.assertTrue(
            web_dbchoice._echoes_group("HDm、HDc", "冲击脉冲", ["HDc", "HDm"])
        )

    def test_names_that_add_information_are_kept(self):
        self.assertFalse(
            web_dbchoice._echoes_group("MP-A 技术", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertFalse(
            web_dbchoice._echoes_group("HDm/HDc/LR", "冲击脉冲", ["HDm", "HDc"])
        )
        self.assertTrue(web_dbchoice._echoes_group("", "", ["HDm"]))
        self.assertFalse(
            web_dbchoice._echoes_group(
                "1000 Hz, 1600 线数，振动速度", "振动速度", ["速度 RMS"]
            )
        )


if __name__ == "__main__":
    unittest.main()
