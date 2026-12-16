"""Layout, version 07:  version(1) record no(4) point(0x80+n, 1 byte) 01 3b assignment(4)
family(1) 01 01 name length(1, 0x80 flag) name(UTF-16LE) +106 bytes, date(double) marker(5) values(float32...)"""

import datetime
import struct
import unittest
from pathlib import Path

from spm_report import decode
from tests.records import as_version_7, lr_hr_samples

SHOCK, VIBRATION, ENVELOPE = 4, 0, 7
# Shock marker 00 01 00 19 02 stores bits 0, 16, 19, 20, 25: RPM first, HDm third, HDc fourth.
SHOCK_MARKER = bytes.fromhex("0001001902")


def raw(
    *,
    family=SHOCK,
    title="HD",
    assignment=5,
    days=45000.0,
    marker=SHOCK_MARKER,
    values=(),
    length_byte=None,
    separator=b"\x01\x01",
):
    if length_byte is None:
        length_byte = 0x80 | len(title)
    b = (
        bytes([7])
        + struct.pack("<i", 7)
        + bytes([0x81])
        + b"\x01\x3b"
        + struct.pack("<i", assignment)
    )
    b += (
        bytes([family])
        + separator
        + bytes([length_byte])
        + title.encode("utf-16le")
    )
    b += bytes(106) + struct.pack("<d", days) + marker
    for v in values:
        b += struct.pack("<f", v)
    return b + bytes(8)


class RecordHeader(unittest.TestCase):
    def test_a_well_formed_record_reads_back_what_was_put_in(self):
        rec = decode.parse_record(raw(title="HD", assignment=5, days=45000.0))
        self.assertEqual(
            (rec.assignment, rec.family, rec.title), (5, SHOCK, "HD")
        )
        self.assertEqual(rec.measured_at, datetime.datetime(2023, 3, 15))

    def test_name_length_byte_without_its_0x80_flag_is_not_a_record(self):
        self.assertIsNone(
            decode.parse_record(raw(title="HD", length_byte=0x02))
        )
        self.assertIsNone(
            decode.parse_record(raw(title="HD", length_byte=0x05))
        )

    def test_wrong_separator_before_the_name_length_is_not_a_record(self):
        self.assertIsNone(decode.parse_record(raw(separator=b"\x01\x02")))
        self.assertIsNone(decode.parse_record(raw(separator=b"\x00\x01")))

    def test_both_the_separator_and_the_length_flag_must_be_right(self):
        self.assertIsNone(
            decode.parse_record(raw(separator=b"\x02\x01", length_byte=0x82))
        )
        self.assertIsNone(
            decode.parse_record(raw(separator=b"\x01\x01", length_byte=0x02))
        )

    def test_title_is_read_as_utf16_little_endian(self):
        self.assertEqual(
            decode.parse_record(raw(title="冲击HD")).title, "冲击HD"
        )

    def test_long_point_number_form_is_read_too(self):
        # point number >= 64 is written as 00 + 4 bytes
        b = (
            bytes([7])
            + struct.pack("<i", 7)
            + b"\x00"
            + struct.pack("<i", 100)
            + b"\x01\x3b"
            + struct.pack("<i", 9)
        )
        b += (
            bytes([SHOCK, 1, 1, 0x82])
            + "HD".encode("utf-16le")
            + bytes(106)
            + struct.pack("<d", 45000.0)
        )
        b += SHOCK_MARKER + bytes(20)
        rec = decode.parse_record(b)
        self.assertEqual((rec.assignment, rec.title), (9, "HD"))


class MeasurementDate(unittest.TestCase):
    def test_just_inside_the_lower_end(self):
        rec = decode.parse_record(raw(days=30000.5))
        self.assertEqual(rec.measured_at, datetime.datetime(1982, 2, 18, 12, 0))

    def test_the_lower_end_itself_is_not_a_date(self):
        self.assertIsNone(decode.parse_record(raw(days=30000.0)))
        self.assertIsNone(decode.parse_record(raw(days=0.0)))

    def test_just_inside_the_upper_end(self):
        rec = decode.parse_record(raw(days=79999.5))
        self.assertEqual(rec.measured_at, datetime.datetime(2119, 1, 10, 12, 0))

    def test_the_upper_end_and_beyond_are_not_dates(self):
        self.assertIsNone(decode.parse_record(raw(days=80000.0)))
        self.assertIsNone(decode.parse_record(raw(days=80000.5)))
        self.assertIsNone(decode.parse_record(raw(days=1e300)))


class StoredValues(unittest.TestCase):
    def test_values_follow_the_marker_in_bit_order_and_float32_noise_is_cleaned(
        self,
    ):
        data = raw(values=(1500.1, 9.0, 42.5, 31.25, 7.0))
        self.assertEqual(
            decode.decode_symcache(data),
            {"RPM": 1500.1, "HDm": 42.5, "HDc": 31.25},
        )

    def test_assignment_must_match_when_given(self):
        data = raw(assignment=5, values=(1500.0, 9.0, 42.5, 31.25, 7.0))
        self.assertEqual(
            decode.decode_symcache(data, assignment=5)["HDm"], 42.5
        )
        self.assertEqual(
            decode.decode_symcache(data, assignment="5")["HDm"], 42.5
        )
        self.assertEqual(decode.decode_symcache(data, assignment=6), {})

    def test_hex_text_input_gives_the_same_values(self):
        data = raw(values=(1500.0, 9.0, 42.5, 31.25, 7.0))
        self.assertEqual(
            decode.decode_symcache(data.hex()), decode.decode_symcache(data)
        )
        self.assertEqual(decode.decode_symcache("not hex"), {})

    def test_unknown_measurement_class_gives_nothing_not_an_error(self):
        data = raw(family=9, values=(1500.0, 9.0, 42.5, 31.25, 7.0))
        self.assertIsNotNone(decode.parse_record(data))
        self.assertEqual(decode.decode_symcache(data), {})
        self.assertEqual(decode.offsets(9, SHOCK_MARKER), {})


class MarkerShape(unittest.TestCase):
    def test_good_marker_gives_positions_in_bytes(self):
        self.assertEqual(
            decode.offsets(SHOCK, SHOCK_MARKER), {"RPM": 0, "HDm": 8, "HDc": 12}
        )

    def test_marker_not_starting_with_zero_is_not_read(self):
        self.assertEqual(decode.offsets(SHOCK, bytes.fromhex("0101001902")), {})

    def test_marker_of_the_wrong_length_is_not_read(self):
        self.assertEqual(decode.offsets(SHOCK, bytes.fromhex("00010019")), {})
        self.assertEqual(
            decode.offsets(SHOCK, bytes.fromhex("000100190200")), {}
        )
        self.assertEqual(decode.offsets(SHOCK, b""), {})

    def test_a_bit_never_seen_in_the_field_makes_the_whole_marker_unread(self):
        self.assertEqual(decode.offsets(SHOCK, bytes.fromhex("0003001902")), {})
        self.assertEqual(decode.offsets(SHOCK, bytes.fromhex("00010019ff")), {})

    def test_highest_bit_is_counted(self):
        self.assertEqual(
            decode.offsets(SHOCK, bytes.fromhex("0001000080")), {"RPM": 0}
        )


REAL_SHOCK_ROW = (
    Path(__file__).parent / "fixtures" / "sitedb_samples_2026-12-14.tsv"
)
PLACED = {14: 111.5, 15: 222.5, 17: 333.5, 18: 444.5}


def synthetic_with_markers_14_15_17_18(extra_bit=None):
    """SYNTHETIC. No real shock pulse (category 4) record carries markers 14, 15,
    17 or 18 yet (real category 5 records do, see LrHrRecords).
    Built from the first real SITEDB shock pulse record (marker bits 0, 16, 19,
    20, 27: RPM, one unread value, HDm, HDc, one unread value): bits 14, 15, 17
    and 18 are switched on in its marker and one float32 is put in the value
    list at each bit's place. Every real byte and value is kept."""
    if not REAL_SHOCK_ROW.exists():  # 客户数据不放进 GitHub 仓库
        raise unittest.SkipTest(f"没有 {REAL_SHOCK_ROW.name}")
    real = bytes.fromhex(
        REAL_SHOCK_ROW.read_text(encoding="utf8")
        .splitlines()[0]
        .split("\t")[-1]
    )
    rec = decode.parse_record(real)
    assert rec is not None and rec.marker == bytes.fromhex("0001001908")
    mask = int.from_bytes(rec.marker[1:], "little")
    for bit in PLACED:
        mask |= 1 << bit
    if extra_bit is not None:
        mask |= 1 << extra_bit
    stored = [bit for bit in range(32) if mask >> bit & 1]
    old_stored = [0, 16, 19, 20, 27]
    old = {
        bit: real[rec.rpm_at + 4 * i : rec.rpm_at + 4 * i + 4]
        for i, bit in enumerate(old_stored)
    }
    floats = b""
    for bit in stored:
        floats += old.get(bit) or struct.pack("<f", PLACED.get(bit, 1.0))
    head = real[: rec.rpm_at - 5] + b"\x00" + mask.to_bytes(4, "little")
    tail = real[rec.rpm_at + 4 * len(old_stored) :]
    return real, head + floats + tail


class ShockMarkersNotYetConfirmed(unittest.TestCase):
    """What markers 14, 15, 17, 18 hold in a shock pulse (category 4) record is not
    proven. In real category 5 records 17, 18 are LR, HR and 14, 15 are the unit
    log's SC_LR, SC_HR, not dBm, dBc. Such a category 4 record is kept, HDm and
    HDc are read as before, and the four raw values are given only as unconfirmed."""

    def test_record_with_the_four_markers_still_gives_its_confirmed_values(
        self,
    ):
        real, data = synthetic_with_markers_14_15_17_18()
        confirmed = decode.decode_symcache(real)
        self.assertEqual(set(confirmed), {"RPM", "HDm", "HDc"})
        got = decode.decode_symcache(data)
        for name in ("RPM", "HDm", "HDc"):
            self.assertEqual(got[name], confirmed[name])

    def test_the_four_raw_values_are_given_by_marker_number_as_unconfirmed(
        self,
    ):
        _, data = synthetic_with_markers_14_15_17_18()
        got = decode.decode_symcache(data)
        self.assertEqual(
            {k: v for k, v in got.items() if k.startswith("unconfirmed_")},
            {f"unconfirmed_{bit}": v for bit, v in PLACED.items()},
        )

    def test_none_of_them_reaches_a_report_as_a_value(self):
        from spm_report import measurement_catalog

        real, data = synthetic_with_markers_14_15_17_18()
        _, values = measurement_catalog.read_record(data)
        _, real_values = measurement_catalog.read_record(real)
        self.assertEqual(values, real_values)
        self.assertEqual(set(values), {"RPM", "HDm", "HDc"})

    def test_any_other_unseen_marker_still_rejects_the_whole_record(self):
        _, data = synthetic_with_markers_14_15_17_18(extra_bit=21)
        self.assertEqual(decode.decode_symcache(data), {})

    def test_the_four_markers_are_not_accepted_in_other_measurement_classes(
        self,
    ):
        marker = b"\x00" + (0x1 | 1 << 14).to_bytes(4, "little")
        self.assertEqual(decode.offsets(VIBRATION, marker), {})
        self.assertEqual(decode.offsets(ENVELOPE, marker), {})


class LrHrRecords(unittest.TestCase):
    """Measurement category 5 (LR/HR HD), three real records of one factory point
    (12-16). LR and HR are marker bits 17 and 18; the unit's own log gives the same
    numbers. Bits 14 and 15 are the log's SC_LR and SC_HR, never dBm or dBc."""

    LOGGED = [
        (datetime.datetime(2026, 12, 16, 15, 51, 22), -14.6, -18.4),
        (datetime.datetime(2026, 12, 16, 16, 21, 22), -10.0, -16.6),
    ]

    def test_both_real_records_give_the_lr_and_hr_of_the_unit_log(self):
        from spm_report import measurement_catalog

        first, _, second = lr_hr_samples()
        for data, (at, lr, hr) in zip((first, second), self.LOGGED):
            with self.subTest(str(at)):
                self.assertEqual(decode.parse_record(data).measured_at, at)
                expected = {"RPM": 340.0, "LR": lr, "HR": hr}
                self.assertEqual(decode.decode_symcache(data), expected)
                fields, values = measurement_catalog.read_record(data)
                self.assertEqual(fields, [("LR", "LR", ""), ("HR", "HR", "")])
                self.assertEqual(values, expected)

    def test_version_7_category_5_is_not_read(self):
        """No version 07 sample of category 5 exists; its layout is unknown."""
        from spm_report import measurement_catalog

        first, shock, second = lr_hr_samples()
        self.assertEqual(
            measurement_catalog.read_record(as_version_7(shock))[1],
            {"RPM": 340.0, "HDm": -16.6, "HDc": -28.7},
        )
        for data in (first, second):
            self.assertEqual(decode.decode_symcache(as_version_7(data)), {})
            self.assertEqual(
                measurement_catalog.read_record(as_version_7(data)), ([], {})
            )

    def test_category_4_record_of_the_same_point_is_read_as_before(self):
        from spm_report import measurement_catalog

        shock = lr_hr_samples()[1]
        self.assertEqual(
            decode.decode_symcache(shock),
            {"RPM": 340.0, "HDm": -16.6, "HDc": -28.7},
        )
        fields, _ = measurement_catalog.read_record(shock)
        self.assertEqual([key for key, _, _ in fields], ["HDm", "HDc"])


class LooksValid(unittest.TestCase):
    def test_a_normal_speed_is_valid(self):
        self.assertTrue(decode.looks_valid({"RPM": 1500.0}))
        self.assertTrue(decode.looks_valid({"RPM": 1.0}))
        self.assertTrue(decode.looks_valid({"RPM": 0.5}))
        self.assertTrue(decode.looks_valid({"RPM": 99999.5}))

    def test_zero_missing_or_astronomical_speed_means_the_position_was_wrong(
        self,
    ):
        self.assertFalse(decode.looks_valid({"RPM": 0.0}))
        self.assertFalse(decode.looks_valid({"HDm": 40.0}))
        self.assertFalse(decode.looks_valid({}))
        self.assertFalse(decode.looks_valid({"RPM": 100000.0}))
        self.assertFalse(decode.looks_valid({"RPM": 100000.5}))
        self.assertFalse(decode.looks_valid({"RPM": -5.0}))


if __name__ == "__main__":
    unittest.main()
