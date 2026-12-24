"""Records in the older table MR_OLD3: a Report and the tick list find them, each once.

Data: the Client's real SITEDB records (tests/real_rows_support.py), read by the app's own
SqlSource; a test changes only the one value under test.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from spm_report import decode, web_dbchoice
from spm_report.sources import sql
from tests.real_rows_support import (
    DATABASE,
    ENVELOPE_NEW,
    HDM_ONLY,
    SHOCK_11,
    SHOCK_11_OLD,
    SHOCK_NEW,
    SHOCK_OLD,
    SPEED_OLD,
    RowsReport,
    at,
    form_at,
    real,
    source,
    stored_as,
)
from tests.rows_per_point_support import add_old, add_point, form


class OlderRecordsTest(RowsReport):
    def test_period_before_the_first_new_record_shows_the_older_records(self):
        src = source({1: [SHOCK_NEW]}, temperature=None)
        add_old(src, 1, [real(SHOCK_OLD)])
        self.assertEqual(
            self.seen(
                self.report(
                    form_at(["HDm"], "2024/07/23", "11:00", "11:10"), src
                )
            ),
            [("01", "HDm", "35.00", at(SHOCK_OLD))],
        )
        self.assertEqual(
            self.seen(self.report(form(["HDm"]), src)),
            [("01", "HDm", "35.40", at(SHOCK_NEW))],
        )

    def test_period_across_both_tables_has_every_record_once(self):
        src = source({4: [SHOCK_11]}, temperature=None)
        add_old(src, 4, [real(SHOCK_11_OLD), real(SHOCK_11)])
        want = [
            ("04", "HDm", "33.80", at(SHOCK_11)),
            ("04", "HDm", "33.80", at(SHOCK_11_OLD)),
        ]
        f = form(["HDm"], "2024/07/22", "2024/07/23")
        self.assertEqual(self.seen(self.report(f, src)), want)
        self.assertEqual(
            self.seen(self.report(dict(f, date_from=[""]), src)), want
        )
        self.assertEqual(
            self.seen(self.report(dict(f, date_to=[""]), src)), want
        )

    def test_period_limits_are_exact_to_the_minute(self):
        """SHOCK_OLD is at 11:07:23 and SHOCK_NEW at 11:12:23: a limit takes its whole minute."""
        src = source({1: [SHOCK_NEW]}, temperature=None)
        add_old(src, 1, [real(SHOCK_OLD)])
        for time_from, time_to, want in (
            ("11:07", "11:12", [at(SHOCK_NEW), at(SHOCK_OLD)]),
            ("11:08", "11:12", [at(SHOCK_NEW)]),
            ("11:07", "11:11", [at(SHOCK_OLD)]),
            ("11:08", "11:11", ["—"]),
        ):
            with self.subTest(f"{time_from}-{time_to}"):
                f = form_at(["HDm"], "2024/07/23", time_from, time_to)
                self.assertEqual(
                    [r[3] for r in self.seen(self.report(f, src))], want
                )
        f = form(["HDm"], "2024/05/01", "9999/12/31")
        self.assertEqual(len(self.report(f, src)), 2)

    def test_machine_with_only_older_records_is_listed_ticked_and_reported(
        self,
    ):
        src = source()
        add_point(src, 11, "    TJ", "TJ-01", technique="振动速度")
        src._conns[DATABASE].execute(
            "UPDATE MPKT_TECH SET AssInt = ? WHERE MpktInt = 11",
            (decode.parse_record(real(SPEED_OLD)).assignment,),
        )
        add_old(src, 11, [real(SPEED_OLD)])
        tj = src.list_machines(DATABASE)[-1]
        self.assertEqual(tj.no, "TJ")
        self.assertTrue(web_dbchoice.has_data(src, DATABASE, tj))
        self.assertEqual(
            self.seen(
                self.report(dict(form(["速度 RMS"]), machine=["TJ"]), src)
            ),
            [("01", "速度 RMS", "0.34", at(SPEED_OLD))],
        )

    def test_database_without_the_older_table_still_opens(self):
        src = source(old_table=False)
        for f in (
            form(),
            form(day_from="2024/07/23", day_to="2024/07/25"),
            form(day_from="2020/01/01", day_to="2020/01/02"),
        ):
            src._cache.clear()
            self.assertEqual(self.report(f, src), self.report(f))
        self.assertEqual(self.states(src), self.states(source()))


class TickListTest(RowsReport):
    def test_tick_list_counts_older_records(self):
        src = source({1: [SHOCK_NEW], 2: [ENVELOPE_NEW]}, temperature=None)
        src._conns[DATABASE].execute("DELETE FROM measva")
        self.assertEqual(
            self.states(src),
            {"HDm": "无记录", "HDc": "无记录", "HDrp": "无记录"},
        )
        src._cache.clear()
        add_old(src, 1, [real(SHOCK_OLD)])
        self.assertEqual(
            self.states(src), {"HDm": "可选", "HDc": "可选", "HDrp": "无记录"}
        )

    def test_item_in_any_stored_record_can_be_ticked_and_one_never_recorded_stays_grey(
        self,
    ):
        """SHOCK_11 and SHOCK_11_OLD are one setup's records; HDM_ONLY makes a real record
        store HDm and not HDc. The older table may hold a record also in measva."""
        no_hdc = stored_as(SHOCK_11, HDM_ONLY)
        for where in ("new", "old"):
            with self.subTest(where):
                if where == "new":
                    src = source({4: [no_hdc, SHOCK_11_OLD]}, temperature=None)
                else:
                    src = source({4: [no_hdc]}, temperature=None)
                    add_old(src, 4, [no_hdc, real(SHOCK_11_OLD)])
                self.assertEqual(
                    self.states(src), {"HDm": "可选", "HDc": "可选"}
                )
                self.assertEqual(
                    self.seen(
                        self.report(
                            form(["HDc"], "2024/07/22", "2024/07/22"), src
                        )
                    ),
                    [("04", "HDc", "20.40", at(SHOCK_11_OLD))],
                )
        src = source({4: [no_hdc]}, temperature=None)
        add_old(src, 4, [no_hdc, stored_as(SHOCK_11_OLD, HDM_ONLY)])
        self.assertEqual(self.states(src), {"HDm": "可选", "HDc": "不支持"})

    def test_item_first_recorded_after_the_search_can_be_ticked_within_ten_minutes(
        self,
    ):
        src = source({1: [stored_as(SHOCK_NEW, HDM_ONLY)]}, temperature=None)
        now = [1000.0]
        with (
            patch.object(
                sql, "time", SimpleNamespace(monotonic=lambda: now[0])
            ),
            patch.object(src, "_run", wraps=src._run) as run,
        ):
            self.assertEqual(self.states(src)["HDc"], "不支持")
            add_old(src, 1, [real(SHOCK_OLD)])
            now[0] += 30
            self.assertEqual(self.states(src)["HDc"], "不支持")
            self.assertEqual(
                [c.args[1] for c in run.call_args_list].count("older_records"),
                1,
            )
            now[0] += 600
            self.assertEqual(self.states(src)["HDc"], "可选")
            now[0] += 6000
            self.assertEqual(self.states(src)["HDc"], "可选")
            self.assertEqual(
                [c.args[1] for c in run.call_args_list].count("older_records"),
                2,
            )


if __name__ == "__main__":
    unittest.main()
