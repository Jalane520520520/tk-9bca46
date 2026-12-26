"""The Report page plan: what each Machine's pages hold, the one plan Word, PDF, preview and
the page estimate draw from (ticket 71)."""

import unittest

from spm_report import page_plan as pp
from spm_report.config import ReportConfig
from spm_report.model import Machine
from tests.report_support import rd

CFG = ReportConfig(limits=["速度 RMS：报告自带的限值"])
SPEED = {"速度 RMS": {"预警": 4.5, "停机": 7.1}}
SPEED_AND_HDM = dict(SPEED, HDm={"预警": -25.0, "停机": -20.0})
LIMITS = {0: {}, 1: SPEED, 2: SPEED_AND_HDM}


def machine(no="M-1"):
    return Machine(no, no, "泵")


def quiet_rows(n):
    """n Measuring points, each one Reading below every Alarm value: n table rows."""
    return [rd(f"P{i:03d}", "速度 RMS", 1.0) for i in range(n)]


def plan(devices, thresholds=None, decimals=2):
    return pp.plan_report(
        pp.Selection(devices, ["速度 RMS", "HDm"], decimals, False, thresholds),
        CFG,
    )


class PagesAsWordSetsThem(unittest.TestCase):
    # (rows, Alarm-value lines, pages) measured in Word for the last Machine of a Report.
    MEASURED = [
        (150, 0, 3),
        (150, 2, 3),
        (30, 1, 1),
        (24, 0, 1),
        (42, 1, 2),
        (48, 1, 2),
        (10, 1, 1),
        (37, 0, 1),
        (38, 0, 2),
        (36, 1, 1),
        (37, 1, 2),
        (29, 2, 1),
        (30, 2, 2),
    ]

    def test_the_last_machine_has_the_pages_word_gives_it(self):
        for n, lines, pages in self.MEASURED:
            with self.subTest(rows=n, limits=lines):
                (one,) = plan([(machine(), quiet_rows(n))], LIMITS[lines])
                self.assertEqual(len(one.alarm_lines), lines)
                self.assertEqual(one.page_count, pages)

    def test_only_the_last_machine_can_need_a_page_for_the_signatures(self):
        first, last = plan(
            [(machine("A"), quiet_rows(38)), (machine("B"), quiet_rows(38))],
            {},
        )
        self.assertEqual(
            (first.page_count, first.has_lone_end_page), (1, False)
        )
        self.assertEqual((last.page_count, last.has_lone_end_page), (2, True))

    def test_a_machine_without_readings_still_gets_one_page(self):
        (one,) = plan([(machine(), [])], {})
        self.assertEqual((one.rows, one.page_count), ([], 1))

    def test_more_than_thirty_rows_are_set_small(self):
        self.assertFalse(plan([(machine(), quiet_rows(30))], {})[0].is_dense)
        self.assertTrue(plan([(machine(), quiet_rows(31))], {})[0].is_dense)

    def test_the_rows_on_the_pages_add_up_to_the_table(self):
        (one,) = plan([(machine(), quiet_rows(150))], {})
        self.assertEqual(sum(one.rows_per_page), 150)
        self.assertEqual(len(one.rows_per_page), 3)


class AlarmValues(unittest.TestCase):
    def test_a_machine_with_alarm_values_lists_them_with_two_decimals(self):
        (one,) = plan([(machine(), quiet_rows(1))], SPEED, decimals=0)
        self.assertEqual(
            one.alarm_lines, ["速度 RMS（mm/sec）：预警 4.50　停机 7.10"]
        )

    def test_without_alarm_values_the_report_keeps_its_own_lines(self):
        (one,) = plan([(machine(), quiet_rows(1))], None)
        self.assertEqual(one.alarm_lines, CFG.limits)

    def test_alarm_values_per_machine(self):
        per = {"A": SPEED, "B": {}}
        a, b = plan(
            [(machine("A"), quiet_rows(1)), (machine("B"), quiet_rows(1))],
            lambda no: per[no],
        )
        self.assertEqual(len(a.alarm_lines), 1)
        self.assertEqual(b.alarm_lines, [])

    def test_a_reading_at_an_alarm_value_carries_the_warning_mark(self):
        (one,) = plan([(machine(), [rd("P1", "速度 RMS", 5.0)])], SPEED)
        self.assertEqual(one.rows[0][4], "5.00 " + pp.WARN)


if __name__ == "__main__":
    unittest.main()
