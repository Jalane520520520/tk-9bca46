"""Layout, version 07:  version(1) record no(4) point(0x80+n, 1 byte) 01 3b assignment(4)
family(1) 01 01 name length(1, 0x80 flag) name(UTF-16LE) +106 bytes, date(double) marker(5) values(float32...)"""

import datetime
import struct
import unittest

from spm_report import decode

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
