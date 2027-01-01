"""Ticket 35: every Item of every Measuring point reads, or is labelled
Unsupported (不支持) or No-record (无记录) with a named reason."""

import datetime
import unittest
from pathlib import Path

from spm_report import decode
from spm_report.item_audit import audit_items
from spm_report.measurement_catalog import (
    NEED_SAMPLE,
    NO_RECORDS,
    READABLE,
    record_bytes,
)
from tests.measurement_catalog_support import SHOCK
from tests.real_database import open_database, say
from tests.records import as_version_7, lr_hr_samples, record

SITEDB = Path(__file__).parent / "fixtures" / "sitedb_samples_2026-12-14"
WHEN = "%Y-%m-%d %H:%M:%S"

# Newest record of five techniques, as Condmaster shows them (the same values
# test_measurement_catalog.py checks record by record).
CONDMASTER_NEWEST = {
    ("1", 1, "HDm"): 35,
    ("2", 1, "HDc"): 22,
    ("10", 1, "速度 RMS"): 0.35,
    ("10", 2, "HDrp"): 21,
    ("11", 3, "HDc"): 18,
}


def sitedb_records():
    """Every record of the SITEDB copy (tests/fixtures, recorded from the
    factory Database). Read from the files, not open_database(): its records()
    keys by point and time, and point 105 stores six techniques at one time."""
    out = []
    for part in sorted(SITEDB.glob("part_*.tsv")):
        for line in part.read_text().splitlines():
            point, assignment, when, raw = line.split("\t")
            out.append(row(raw, point, int(assignment), when))
    return out


def sampled_readings():
    """The newest records of CONDMASTER_NEWEST, from the factory Database when
    it answers (open_database prints which one it used)."""
    newest = {}
    for r in sitedb_records():
        key = (r["point"], r["assignment"])
        if any(k[:2] == key for k in CONDMASTER_NEWEST):
            newest[key] = max(
                newest.get(key, r["measured_at"]), r["measured_at"]
            )
    keys = {k: when.strftime(WHEN) for k, when in newest.items()}
    raw = open_database().records(
        "SITEDB", [(p, w) for (p, _), w in keys.items()]
    )
    return [
        row(raw[point, when], point, assignment, when)
        for (point, assignment), when in keys.items()
    ]


def row(raw, point="7", assignment=1, when="2026-01-01 00:00:00"):
    return {
        "point": point,
        "assignment": assignment,
        "measured_at": datetime.datetime.strptime(when, WHEN),
        "symcache": raw,
    }


def only(verdicts, item):
    return next(v for v in verdicts if v.item == item)


class EveryItemIsListed(unittest.TestCase):
    def test_sitedb_run_lists_every_item_of_every_point(self):
        records = sitedb_records()
        verdicts = audit_items([], records)
        for v in verdicts:
            say(
                f"测点 {v.point} 技术 {v.assignment} {v.item}: {v.status} "
                f"{'' if v.reading is None else v.reading} {v.reason}"
            )
        listed = {(v.point, v.assignment) for v in verdicts}
        self.assertEqual(
            listed, {(r["point"], r["assignment"]) for r in records}
        )
        self.assertEqual(len(listed), 16)
        self.assertTrue(all(v.is_readable for v in verdicts))

    def test_five_sampled_readings_match_condmaster_five_of_five(self):
        verdicts = audit_items([], sampled_readings())
        by_item = {(v.point, v.assignment, v.item): v for v in verdicts}
        matched = 0
        for key, shown in CONDMASTER_NEWEST.items():
            tolerance = 0.5 if key[2].startswith("HD") else 0.0051
            self.assertAlmostEqual(
                by_item[key].reading, shown, delta=tolerance, msg=str(key)
            )
            matched += 1
        self.assertEqual(matched, 5)

    def test_configured_technique_with_no_record_is_listed_as_no_record(self):
        verdicts = audit_items(
            [{"point": "3", "assignment": 2, "tech_name": "HDm/HDc"}], []
        )
        self.assertEqual([v.item for v in verdicts], ["HDm", "HDc"])
        self.assertEqual({v.status for v in verdicts}, {NO_RECORDS})
        self.assertIn("测点 3 技术 2", verdicts[0].reason)

    def test_no_item_is_no_record_while_the_database_holds_a_record(self):
        broken = record(decode.SHOCK, "HDm/HDc", SHOCK, version=8)[:40]
        records = [
            *sitedb_records(),
            row(broken),
            row(None, point="8"),
        ]
        verdicts = audit_items(
            [{"point": "7", "assignment": 1, "tech_name": "HDm/HDc"}], records
        )
        held = {(r["point"], r["assignment"]) for r in records}
        for v in verdicts:
            if (v.point, v.assignment) in held:
                self.assertNotEqual(v.status, NO_RECORDS, v)

    def test_grey_items_stay_in_the_list(self):
        raw = record(decode.SHOCK, "LR HR dBm dBc", SHOCK, version=8)
        verdicts = audit_items(
            [{"point": "7", "assignment": 1, "tech_name": "LR HR dBm dBc"}],
            [row(raw)],
        )
        self.assertEqual([v.item for v in verdicts], ["LR", "HR", "dBm", "dBc"])
        self.assertEqual({v.status for v in verdicts}, {NEED_SAMPLE})

    def test_lr_hr_records_missing_from_mpkt_tech_read_under_their_number(
        self,
    ):
        lr, _, _ = lr_hr_samples()
        verdicts = audit_items([], [row(lr, assignment=5)])
        self.assertEqual([v.item for v in verdicts], ["LR", "HR"])
        self.assertTrue(all(v.is_readable for v in verdicts))
        self.assertEqual(verdicts[0].technique, "测量技术 5")

    def test_technique_without_a_name_is_listed_under_its_number(self):
        verdicts = audit_items(
            [{"point": "3", "assignment": 4, "tech_name": "  "}], []
        )
        self.assertEqual([v.item for v in verdicts], ["测量技术 4"])


class OlderRecords(unittest.TestCase):
    def test_item_missing_from_newest_record_reads_from_an_older_one(self):
        old = record(
            decode.SHOCK,
            "HDm/HDc",
            {"RPM": 745, "HDm": 31, "HDc": 12},
            measured_at=datetime.datetime(2024, 5, 1),
        )
        new = record(decode.SHOCK, "HDm/HDc", SHOCK)[:-48]
        verdicts = audit_items(
            [],
            [
                row(new, when="2026-01-01 00:00:00"),
                row(old, when="2024-05-01 00:00:00"),
            ],
        )
        self.assertEqual(only(verdicts, "HDm").reading, 30)
        older = only(verdicts, "HDc")
        self.assertEqual(older.status, READABLE)
        self.assertEqual(older.reading, 12)
        self.assertEqual(older.measured_at, datetime.datetime(2024, 5, 1))


class UnsupportedItemsNameTheirReason(unittest.TestCase):
    def reason(self, raw, title="HDm/HDc", item="HDm", assignment=1):
        verdicts = audit_items(
            [{"point": "7", "assignment": assignment, "tech_name": title}],
            [row(raw, assignment=assignment)],
        )
        v = only(verdicts, item)
        self.assertEqual(v.status, NEED_SAMPLE)
        self.assertIn("测点 7 技术", v.reason)
        self.assertIn("2026-01-01 00:00:00", v.reason)
        return v.reason

    def test_unseen_marker_bit_is_named(self):
        raw = record(
            decode.SHOCK,
            "HDm/HDc",
            {"RPM": 745},
            version=8,
            marker=bytes.fromhex("0003001902"),
        )
        self.assertIn("没见过的位 1", self.reason(raw))

    def test_truncated_record_is_named(self):
        raw = record(decode.SHOCK, "HDm/HDc", SHOCK, version=8)[:40]
        self.assertIn("记录只有 40 字节", self.reason(raw))

    def test_unknown_version_is_named(self):
        raw = b"\x09" + record(decode.SHOCK, "HDm/HDc", SHOCK)[1:]
        self.assertIn("版本 09 没见过", self.reason(raw))

    def test_lr_hr_in_version_7_is_named(self):
        old = as_version_7(lr_hr_samples()[0])
        self.assertIn(
            "类别 5 只见过版本 08",
            self.reason(old, title="LR/HR", item="LR", assignment=5),
        )

    def test_unconfirmed_shock_pulse_bits_are_named(self):
        raw = record(decode.SHOCK, "LR HR dBm dBc", SHOCK, version=8)
        why = self.reason(raw, title="LR HR dBm dBc", item="dBm")
        self.assertIn("还没用真实读数核对过", why)

    def test_value_not_stored_names_its_bit(self):
        raw = record(
            decode.VIBRATION,
            "振动速度",
            {"RPM": 745, "速度Rms": 2.5},
            marker=bytes.fromhex("00fd1f0002"),
        )
        why = self.reason(raw, title="振动速度", item="速度峰峰值")
        self.assertIn("第 13 位没置 1", why)

    def test_value_stored_but_not_a_number_does_not_claim_its_bit_is_unset(
        self,
    ):
        raw = record(
            decode.VIBRATION,
            "振动速度",
            {"RPM": 745, "速度Rms": 2.5, "速度峰峰值": float("nan")},
        )
        why = self.reason(raw, title="振动速度", item="速度峰峰值")
        self.assertNotIn("没置 1", why)
        self.assertIn("第 13 位置了 1", why)

    def test_impossible_rpm_is_named(self):
        raw = record(decode.SHOCK, "HDm/HDc", {"RPM": -1, "HDm": 3, "HDc": 1})
        self.assertIn("RPM 读出来是 -1", self.reason(raw))

    def test_record_without_symcache_is_named(self):
        self.assertIn("没有 SymCache", self.reason(None))

    def test_every_sitedb_record_decodes(self):
        for r in sitedb_records():
            decode.readable_record(record_bytes(r["symcache"]))

    def test_parse_record_still_answers_none_for_broken_records(self):
        for broken in (b"", b"\x09" * 80, b"not hex", bytes(200)):
            self.assertIsNone(decode.parse_record(broken))
            with self.assertRaises(decode.UnreadableRecord):
                decode.readable_record(broken)
