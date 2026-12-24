"""Ticket 59 item 1: the licence notices a clock turned back, on one PC and offline.

The Windows event log is behind the seam clock_floor.read_clock_log; it is fed with the recorded layout in
tests/fixtures/clock_changes_2026-12-19 and with entries written in that same layout. File dates are real files
in a temp folder. Machine codes, keys and certificates are made up.
"""

import datetime
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from make_license import issue, pub_b64

from spm_report import clock_floor
from spm_report import license as lic

D = datetime.date
REAL_READ_CLOCK_LOG = (
    clock_floor.read_clock_log
)  # each test gets an empty log in its place (machine_state.py)
A = "AAAA-1111-BBBB-2222"
FIXTURE = Path(__file__).parent / "fixtures" / "clock_changes_2026-12-19"
NS = "xmlns='http://schemas.microsoft.com/win/2004/08/events/event'"


def change_event(old: str, new: str) -> str:
    """One Kernel-General event 1, in the layout wevtutil prints."""
    return (
        f"<Event {NS}><System><Provider Name='Microsoft-Windows-Kernel-General'/><EventID>1</EventID>"
        f"<TimeCreated SystemTime='{new}'/><Channel>System</Channel></System>"
        f"<EventData><Data Name='NewTime'>{new}</Data><Data Name='OldTime'>{old}</Data>"
        f"<Data Name='Reason'>2</Data></EventData></Event>"
    )


def cleared_event(when: str) -> str:
    """System event 104: the log was cleared."""
    return (
        f"<Event {NS}><System><Provider Name='Microsoft-Windows-Eventlog'/><EventID>104</EventID>"
        f"<TimeCreated SystemTime='{when}'/><Channel>System</Channel></System>"
        f"<UserData><LogFileCleared><Channel>System</Channel></LogFileCleared></UserData></Event>"
    )


class TheLog(unittest.TestCase):
    def test_the_recorded_entries_are_read_with_their_old_and_new_times(self):
        log = clock_floor.parse_events(
            (FIXTURE / "system_event_1.xml").read_text("utf-8")
        )
        self.assertEqual(len(log.changes), 20)
        newest = log.changes[0]
        self.assertEqual(newest.old, datetime.datetime(2026, 12, 8, 0, 22, 56))
        self.assertEqual(newest.new, datetime.datetime(2026, 12, 8, 0, 22, 56))
        third = log.changes[
            2
        ]  # Windows time sync: the clock put back by two seconds
        self.assertEqual(third.old, datetime.datetime(2026, 12, 8, 0, 22, 58))
        self.assertEqual(third.new, datetime.datetime(2026, 12, 8, 0, 22, 56))

    def test_event_1_entries_of_other_providers_are_not_clock_changes(self):
        other = (FIXTURE / "system_event_1_other_providers.xml").read_text(
            "utf-8"
        )
        self.assertEqual(clock_floor.parse_events(other), ([], []))
        # the same layout, from another provider, carrying times that would read as a jump back of 200 days
        lookalike = change_event(
            "2026-12-10T08:00:00.0Z", "2026-05-24T08:00:00.0Z"
        ).replace("Microsoft-Windows-Kernel-General", "Some-Other-Provider")
        mixed = lookalike + (FIXTURE / "system_event_1.xml").read_text("utf-8")
        log = clock_floor.parse_events(mixed)
        self.assertEqual(len(log.changes), 20)
        self.assertIsNone(clock_floor.floor_from_log(log))

    def test_event_104_of_another_provider_is_not_a_cleared_log(self):
        other = cleared_event("2026-12-12T10:00:00.0Z").replace(
            "Microsoft-Windows-Eventlog", "Some-Other-Provider"
        )
        self.assertEqual(clock_floor.parse_events(other).cleared, [])

    def test_windows_time_sync_putting_the_clock_back_by_seconds_is_ignored(
        self,
    ):
        log = clock_floor.parse_events(
            (FIXTURE / "system_event_1.xml").read_text("utf-8")
        )
        self.assertIsNone(clock_floor.floor_from_log(log))

    def test_a_jump_back_of_more_than_a_day_gives_the_date_the_clock_had_reached(
        self,
    ):
        log = clock_floor.parse_events(
            change_event("2026-12-10T08:00:00.0Z", "2026-11-28T08:00:00.0Z")
            + change_event("2026-12-18T09:15:05.4Z", "2026-12-18T09:15:03.4Z")
        )
        self.assertEqual(clock_floor.floor_from_log(log), D(2026, 12, 10))

    def test_a_jump_back_of_exactly_one_day_is_still_ignored(self):
        log = clock_floor.parse_events(
            change_event("2026-12-10T08:00:00.0Z", "2026-12-09T08:00:00.0Z")
        )
        self.assertIsNone(clock_floor.floor_from_log(log))

    def test_jumps_forward_say_nothing(self):
        log = clock_floor.parse_events(
            change_event("2026-12-10T08:00:00.0Z", "2027-03-01T08:00:00.0Z")
        )
        self.assertIsNone(clock_floor.floor_from_log(log))

    def test_a_cleared_log_counts_as_the_date_it_was_cleared(self):
        log = clock_floor.parse_events(cleared_event("2026-12-12T10:00:00.0Z"))
        self.assertEqual(clock_floor.floor_from_log(log), D(2026, 12, 12))

    def test_on_windows_it_asks_wevtutil_with_plain_event_id_queries(self):
        answers = {
            "/q:*[System[(EventID=1)]]": (
                FIXTURE / "system_event_1.xml"
            ).read_text("utf-8")
            + (FIXTURE / "system_event_1_other_providers.xml").read_text(
                "utf-8"
            ),
            "/q:*[System[(EventID=104)]]": "",
        }

        def run(command, **kw):
            return types.SimpleNamespace(
                stdout=answers[command[3]], returncode=0
            )

        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(
                clock_floor.subprocess, "run", side_effect=run
            ) as ran,
        ):
            log = REAL_READ_CLOCK_LOG()
        self.assertEqual(
            len(log.changes), 20
        )  # the provider is told apart here, not in the query
        # the query shape that worked on the client PC; one with Provider[@Name='...'] in it did not (quoting)
        self.assertEqual(
            [c.args[0][:4] for c in ran.call_args_list],
            [
                ["wevtutil", "qe", "System", "/q:*[System[(EventID=1)]]"],
                ["wevtutil", "qe", "System", "/q:*[System[(EventID=104)]]"],
            ],
        )

    def test_when_the_log_cannot_be_read_nothing_is_known_and_nothing_is_refused(
        self,
    ):
        for failure in (FileNotFoundError("wevtutil"), OSError("denied")):
            with (
                mock.patch.object(sys, "platform", "win32"),
                mock.patch.object(
                    clock_floor.subprocess, "run", side_effect=failure
                ),
            ):
                log = REAL_READ_CLOCK_LOG()
            self.assertEqual((log.changes, log.cleared), ([], []))

    def test_off_windows_there_is_no_log(self):
        with mock.patch.object(sys, "platform", "darwin"):
            log = REAL_READ_CLOCK_LOG()
        self.assertEqual((log.changes, log.cleared), ([], []))


class TheFiles(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def make(self, name, day, folder=None):
        path = (folder or self.folder) / name
        path.write_text("x", "utf-8")
        stamp = datetime.datetime(day.year, day.month, day.day, 12).timestamp()
        os.utime(path, (stamp, stamp))

    def test_the_newest_file_date_of_the_watched_folders_wins(self):
        other = Path(tempfile.mkdtemp())
        self.make("a.log", D(2026, 3, 1))
        self.make("b.log", D(2026, 7, 1))
        self.make("c.log", D(2026, 5, 1), other)
        self.assertEqual(
            clock_floor.newest_file_date([self.folder, other]), D(2026, 7, 1)
        )

    def test_a_missing_or_empty_folder_is_nothing_not_an_error(self):
        self.assertIsNone(
            clock_floor.newest_file_date([self.folder, self.folder / "gone"])
        )


class ThePcClockIsTurnedBack(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_b64(self.key)
        self.dir = Path(tempfile.mkdtemp())
        self.files = Path(tempfile.mkdtemp())
        self.log = clock_floor.ClockLog([], [])
        for patch in (
            mock.patch.object(
                clock_floor, "read_clock_log", side_effect=lambda: self.log
            ),
            mock.patch.object(
                clock_floor, "watched_folders", side_effect=lambda: [self.files]
            ),
            mock.patch.dict(os.environ, {"ProgramData": tempfile.mkdtemp()}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.put(issue(self.key, "测试", A, expires="2026-06-01"))

    def put(self, d):
        (self.dir / lic.LICENSE_NAME).write_text(
            json.dumps(d, ensure_ascii=False), "utf-8"
        )

    def chk(self, today):
        return lic.check(
            self.dir, today=today, public_key_b64=self.pub, machine=A
        )

    def set_file_date(self, day):
        path = self.files / "System.evtx"
        path.write_text("x", "utf-8")
        stamp = datetime.datetime(day.year, day.month, day.day, 12).timestamp()
        os.utime(path, (stamp, stamp))

    def jump_back(self, old, new):
        self.log.changes.append(
            clock_floor.ClockChange(
                datetime.datetime.fromisoformat(old),
                datetime.datetime.fromisoformat(new),
            )
        )

    def test_a_clock_set_back_after_the_end_date_is_refused_by_the_event_log(
        self,
    ):
        self.jump_back("2026-07-10T08:00:00", "2026-05-01T08:00:00")
        ok, why = self.chk(D(2026, 5, 2))
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    def test_the_same_pc_works_again_once_the_clock_is_right(self):
        self.jump_back("2026-07-10T08:00:00", "2026-05-01T08:00:00")
        self.assertFalse(self.chk(D(2026, 5, 2))[0])
        ok, why = self.chk(
            D(2026, 7, 11)
        )  # real time has caught up: this is simply expired
        self.assertFalse(ok)
        self.assertIn("已过期", why)

    def test_a_valid_certificate_on_a_pc_with_a_small_sync_correction_is_untouched(
        self,
    ):
        self.log = clock_floor.parse_events(
            (FIXTURE / "system_event_1.xml").read_text("utf-8")
        )
        self.assertTrue(self.chk(D(2026, 5, 2))[0])

    def test_a_clock_once_far_in_the_future_and_corrected_does_not_lock_the_pc_out(
        self,
    ):
        self.jump_back("2099-01-01T08:00:00", "2026-05-01T08:00:00")
        self.assertTrue(self.chk(D(2026, 5, 2))[0])

    def test_a_cleared_event_log_counts_as_the_date_it_was_cleared(self):
        self.log.cleared.append(datetime.datetime(2026, 7, 5, 10))
        ok, why = self.chk(D(2026, 5, 2))
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    def test_the_newest_file_date_stops_a_clock_turned_back_too(self):
        self.set_file_date(D(2026, 7, 1))
        ok, why = self.chk(D(2026, 5, 2))
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)
        self.assertTrue(self.chk(D(2026, 7, 1))[1].startswith("安装证书已过期"))

    def test_a_file_dated_far_in_the_future_is_not_believed(self):
        self.set_file_date(D(2099, 1, 1))
        self.assertTrue(self.chk(D(2026, 5, 2))[0])

    def test_files_dated_before_the_clock_change_nothing(self):
        self.set_file_date(D(2026, 4, 1))
        self.assertTrue(self.chk(D(2026, 5, 2))[0])

    def test_a_permanent_certificate_never_cares_about_the_clock(self):
        self.put(issue(self.key, "测试", A))
        self.jump_back("2026-07-10T08:00:00", "2026-05-01T08:00:00")
        self.assertTrue(self.chk(D(2026, 5, 2))[0])

    def test_nothing_is_remembered_for_a_far_future_date(self):
        self.put(issue(self.key, "测试", A))
        self.chk(D(2099, 1, 1))
        self.assertIsNone(lic.read_last_seen(self.dir, A, None))


if __name__ == "__main__":
    unittest.main()
