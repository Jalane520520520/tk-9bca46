"""Ticket 32: one start with a wrong future clock must not expire a dated certificate for good.

All machine codes, keys and certificates below are made up for the test.
"""

import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from make_license import issue, pub_b64

from spm_report import license as lic
from spm_report.sealed import seal

A = "AAAA-1111-BBBB-2222"
D = datetime.date


class ClockTest(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_b64(self.key)
        self.dir = Path(tempfile.mkdtemp())
        self._pd = os.environ.get("ProgramData")
        os.environ["ProgramData"] = tempfile.mkdtemp()
        self.addCleanup(
            lambda: (
                os.environ.pop("ProgramData", None)
                if self._pd is None
                else os.environ.__setitem__("ProgramData", self._pd)
            )
        )

    def put(self, d):
        (self.dir / lic.LICENSE_NAME).write_text(
            json.dumps(d, ensure_ascii=False), "utf-8"
        )

    def chk(self, today):
        return lic.check(
            self.dir, today=today, public_key_b64=self.pub, machine=A
        )

    def saved(self):
        return lic.read_last_seen(self.dir, A, None)

    def import_(self, d):
        src = Path(tempfile.mkdtemp()) / "new.lic"
        src.write_text(json.dumps(d), "utf-8")
        return lic.import_license(src, self.dir, self.pub, A)

    # ---- the fix ----

    def test_wrong_future_clock_once_then_corrected_certificate_works_again(
        self,
    ):
        self.put(issue(self.key, "测试", A, expires="2027-06-30"))
        self.assertTrue(self.chk(D(2026, 12, 15))[0])
        ok, why = self.chk(
            D(2099, 1, 1)
        )  # the clock really says 2099: not valid on that start
        self.assertFalse(ok)
        self.assertIn("已过期", why)
        ok, why = self.chk(D(2026, 12, 16))  # clock corrected
        self.assertTrue(ok, why)
        self.assertEqual(self.saved(), D(2026, 12, 16))

    def test_already_stuck_pc_recovers_without_a_new_certificate(self):
        # the state an older version left behind after one start with the clock at 2099
        self.put(issue(self.key, "测试", A, expires="2027-06-30"))
        lic.write_last_seen(
            self.dir, A, datetime.date.fromisoformat("2099-01-01")
        )
        ok, why = self.chk(D(2026, 12, 15))
        self.assertTrue(ok, why)

    def test_renewed_certificate_can_be_imported_after_a_wrong_clock(self):
        today = datetime.date.today()
        self.put(
            issue(
                self.key,
                "测试",
                A,
                expires=(today + datetime.timedelta(days=5)).isoformat(),
            )
        )
        lic.write_last_seen(
            self.dir, A, datetime.date.fromisoformat("2099-01-01")
        )  # the stuck state
        ok, msg = self.import_(
            issue(
                self.key,
                "测试",
                A,
                expires=(today + datetime.timedelta(days=300)).isoformat(),
            )
        )
        self.assertTrue(ok, msg)
        self.assertTrue(self.chk(today)[0])

    def test_good_saved_date_is_kept_when_another_copy_holds_the_wrong_one(
        self,
    ):
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        self.assertFalse(
            self.chk(D(2026, 1, 5))[0]
        )  # real start after the end date: saved in every copy
        body = {
            "last_seen": "2099-01-01",
            "seal": seal(lic.LAST_SEEN, A, "2099-01-01"),
        }
        (self.dir / lic.STATE_NAME).write_text(
            json.dumps(body), "utf-8"
        )  # one copy now carries the wrong date
        ok, why = self.chk(
            D(2026, 1, 1)
        )  # the wrong date is ignored, the good copy still blocks the rewind
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    # ---- protection that must still hold ----

    def test_expired_certificate_is_still_refused(self):
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        ok, why = self.chk(D(2026, 1, 5))
        self.assertFalse(ok)
        self.assertIn("安装证书已过期（到期日 2026-01-02）", why)
        self.assertFalse(self.chk(D(2026, 6, 1))[0])

    def test_turning_the_clock_back_after_expiry_still_gives_no_extra_time(
        self,
    ):
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        self.assertTrue(self.chk(D(2026, 1, 1))[0])
        self.assertFalse(self.chk(D(2026, 1, 5))[0])
        for back in (D(2026, 1, 1), D(2025, 6, 1), D(2026, 1, 4)):
            ok, why = self.chk(back)
            self.assertFalse(ok, back)
            self.assertIn(
                "已过期"
                if back > D(2026, 1, 2)
                else "系统日期早于本机已记录的日期",
                why,
            )

    def test_clock_back_is_still_refused_up_to_a_year_after_the_end_date(self):
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        late = D(2026, 1, 2) + datetime.timedelta(days=366)
        self.assertFalse(self.chk(late)[0])
        ok, why = self.chk(D(2026, 1, 1))
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    def test_a_certificate_for_another_pc_is_still_refused_with_a_stuck_state(
        self,
    ):
        self.put(
            issue(self.key, "测试", "CCCC-3333-DDDD-4444", expires="2027-06-30")
        )
        lic.write_last_seen(
            self.dir, A, datetime.date.fromisoformat("2099-01-01")
        )
        ok, why = self.chk(D(2026, 12, 15))
        self.assertFalse(ok)
        self.assertIn(lic.M_OTHER, why)

    def test_edited_certificate_end_date_is_still_refused(self):
        d = issue(self.key, "测试", A, expires="2026-01-02")
        d["expires"] = "2099-01-01"
        self.put(d)
        self.assertEqual(self.chk(D(2026, 1, 1))[1], lic.M_BAD)

    def test_editing_one_saved_copy_does_not_reset_the_clock_guard(self):
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        self.assertFalse(self.chk(D(2026, 1, 5))[0])
        (self.dir / lic.STATE_NAME).write_text(
            json.dumps({"last_seen": "2020-01-01", "seal": "0" * 64}), "utf-8"
        )
        ok, why = self.chk(
            D(2026, 1, 1)
        )  # the copy under ProgramData still holds 2026-01-05
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    def test_end_date_at_the_end_of_the_calendar_does_not_crash(self):
        self.put(issue(self.key, "测试", A, expires="9999-12-31"))
        self.assertTrue(self.chk(D(2026, 12, 15))[0])

    def test_certificate_without_end_date_is_unaffected(self):
        self.put(issue(self.key, "测试", A))
        self.assertTrue(self.chk(D(2099, 1, 1))[0])
        self.assertTrue(self.chk(D(2026, 12, 15))[0])

    def test_dated_certificate_replacing_a_permanent_one_ignores_a_2099_state(
        self,
    ):
        self.put(issue(self.key, "测试", A))
        self.chk(D(2099, 1, 1))  # saves 2099 under a permanent certificate
        self.put(issue(self.key, "测试", A, expires="2027-06-30"))
        self.assertTrue(self.chk(D(2026, 12, 15))[0])

    # ---- the trade, written down so it is visible ----

    def test_known_trade_first_start_over_a_year_after_the_end_date_leaves_no_evidence(
        self,
    ):
        # Decided 2026-12-19 (ticket 59): a date more than a year past the end date is not believed, wherever it
        # comes from (saved date, event log, file dates). Believing it would refuse a valid certificate for good
        # after one start with a clock set years ahead. So a PC nobody started for over a year after the end date
        # can still turn the clock back once; the clock-change log (tests/test_clock_floor.py) is what closes most of that.
        self.put(issue(self.key, "测试", A, expires="2026-01-02"))
        self.assertTrue(self.chk(D(2026, 1, 1))[0])
        ok, why = self.chk(D(2028, 1, 5))
        self.assertFalse(ok)
        self.assertIn("已过期", why)
        self.assertTrue(self.chk(D(2026, 1, 1))[0])

    def test_known_trade_wrong_date_less_than_a_year_past_the_end_date_still_expires(
        self,
    ):
        self.put(issue(self.key, "测试", A, expires="2026-06-30"))
        self.assertFalse(self.chk(D(2026, 9, 1))[0])
        ok, why = self.chk(D(2026, 6, 1))
        self.assertFalse(ok)
        self.assertIn(
            "系统日期早于本机已记录的日期", why
        )  # the clock is before the end date but after a saved later date: set back, not expired


if __name__ == "__main__":
    unittest.main()
