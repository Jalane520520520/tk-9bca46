import contextlib
import datetime
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spm_report import auth, dates, web_form, web_login, web_state
from spm_report.config import Settings
from spm_report.report_request import Period
from tests.described_support import Live


class DateRoundTrip(unittest.TestCase):
    def test_every_day_of_four_years_round_trips_through_every_spelling(self):
        d = datetime.date(2024, 1, 1)
        bad = []
        while d < datetime.date(2028, 1, 1):
            shown = web_form.show_day(d.strftime("%Y/%m/%d"))
            for spelling in (
                f"{d.year}/{d.month}/{d.day}",
                d.strftime("%Y-%m-%d"),
                d.strftime("%Y.%m.%d"),
                d.strftime("%Y%m%d"),
            ):
                if (
                    dates.parse_day(spelling) != d
                    or web_form.show_day(spelling) != shown
                    or dates.parse_day(shown) != d
                ):
                    bad.append((d, spelling))
            d += datetime.timedelta(days=1)
        self.assertEqual(bad, [])

    def test_every_minute_of_a_day_round_trips(self):
        bad = []
        for h in range(24):  # noqa: PLR1702
            for m in range(60):
                t = datetime.time(h, m)
                for s in (
                    f"{h:02d}:{m:02d}",
                    f"{h}:{m:02d}",
                    f"{h:02d}{m:02d}",
                ):
                    if dates.parse_clock(s) != t:
                        bad.append(s)
        self.assertEqual(bad, [])

    def test_the_first_and_last_second_of_a_day_land_in_that_day(self):
        from spm_report.model import Reading

        day = datetime.date(2026, 11, 20)
        for stamp in (
            datetime.datetime(2026, 11, 20, 0, 0, 0),
            datetime.datetime(2026, 11, 20, 23, 59, 59, 999999),
        ):
            r = Reading("P", "p", "速度 RMS", 1.0, "mm/sec", stamp)
            kept = [
                x
                for x in web_form.in_period([r], Period(day, day))
                if x.measured_at is not None
            ]
            self.assertEqual(len(kept), 1, stamp)

    def test_leap_day_and_year_ends(self):
        self.assertEqual(
            dates.parse_day("2028/2/29"), datetime.date(2028, 2, 29)
        )
        self.assertIsNone(dates.parse_day("2027/2/29"))
        self.assertEqual(
            dates.parse_day("2026/12/31"), datetime.date(2026, 12, 31)
        )
        self.assertIsNone(dates.parse_day("2026/12/32"))


class NoSecretInAPage(Live):
    SECRETS = ("boss-123456", "op-1234567")

    def test_no_served_page_contains_a_password_or_its_hash(self):
        ck = self.login("boss", "boss-123456")
        users = auth.load()["users"]
        hashes = []
        for u in users.values():
            hashes += [
                str(v)
                for k, v in u.items()
                if k in ("hash", "salt", "password") and v
            ]
        self.assertTrue(hashes, "could not find the stored hashes to look for")
        seen = []
        for r in (
            "/",
            "/admin",
            "/admin?edit=op",
            "/db",
            "/pictures",
            "/forgot",
        ):
            st, _, body = self.call("GET", r, cookie=ck)
            text = body.decode("utf-8", "replace")
            seen.append(r)
            for s in self.SECRETS + tuple(hashes):
                self.assertNotIn(s, text, f"{r} contains a secret")

    def test_the_database_password_is_not_in_the_database_page(self):
        web_state.STATE["settings"] = Settings(
            output_dir=self.tmp / "out", password="DBSECRET-777"
        )
        ck = self.login("boss", "boss-123456")
        st, _, body = self.call("GET", "/db", cookie=ck)
        self.assertNotIn("DBSECRET-777", body.decode("utf-8", "replace"))
        st, _, body = self.call(
            "POST",
            "/db/save",
            {"host": ["h"], "password": ["DBSECRET-888"]},
            ck,
        )
        self.assertNotIn("DBSECRET-888", body.decode("utf-8", "replace"))

    def test_a_failed_login_page_does_not_echo_the_password(self):
        st, _, body = self.call(
            "POST", "/login", {"user": "boss", "password": "wrong-ECHO-1"}
        )
        self.assertEqual(st, 401)
        self.assertNotIn("wrong-ECHO-1", body.decode("utf-8", "replace"))

    def test_the_users_file_has_no_plain_password(self):
        text = (self.tmp / "users.json").read_text(encoding="utf-8")
        for s in self.SECRETS:
            self.assertNotIn(s, text)

    def test_the_server_error_page_does_not_name_paths_or_code(self):

        body = web_login.db_down_page(("boss", "admin"), "x").decode("utf-8")
        for needle in ("Traceback", ".py", 'File "'):
            self.assertNotIn(needle, body)


class StateFileWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(
            os.environ,
            {
                "ProgramData": str(self.tmp / "pd"),
                "APP_STATE_DIR": str(self.tmp / "state"),
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def cut_off(self):
        real_text, real_bytes, real_open = (
            Path.write_text,
            Path.write_bytes,
            open,
        )
        root = str(self.tmp)

        def write_text(p, data, *a, **k):
            real_text(p, data[: len(data) // 2], *a, **k)
            raise OSError("power cut")

        def write_bytes(p, data):
            real_bytes(p, data[: len(data) // 2])
            raise OSError("power cut")

        class Half:
            def __init__(self, f):
                self.f = f

            def write(self, data):
                self.f.write(data[: len(data) // 2])
                self.f.flush()
                raise OSError("power cut")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()
                return False

            def __getattr__(self, n):
                return getattr(self.f, n)

        def opener(file, mode="r", *a, **k):
            f = real_open(file, mode, *a, **k)
            return Half(f) if "w" in mode and str(file).startswith(root) else f

        return contextlib.ExitStack(), (
            mock.patch.object(Path, "write_text", write_text),
            mock.patch.object(Path, "write_bytes", write_bytes),
            mock.patch("builtins.open", opener),
        )

    def run_cut(self, change):
        stack, patches = self.cut_off()
        with stack:
            for p in patches:
                stack.enter_context(p)
            try:
                change()
            except OSError:
                pass

    def test_accounts_file_keeps_the_old_accounts(self):
        path = self.tmp / "users.json"
        with mock.patch.object(auth, "USERS_PATH", path):
            auth.set_password("a", "pw-1234567", role="admin")
            before = path.read_bytes()
            self.run_cut(
                lambda: auth.set_password("b", "pw-7654321", role="operator")
            )
            self.assertEqual(
                path.read_bytes(), before, "users.json was left half written"
            )

    def test_settings_file_keeps_the_old_settings(self):
        from spm_report import config

        path = self.tmp / "settings.ini"
        config.save_db_settings(
            {"mode": "local", "host": "h1", "user": "u"}, path
        )
        before = path.read_bytes()
        self.run_cut(
            lambda: config.save_db_settings(
                {"mode": "local", "host": "h2", "user": "u"}, path
            )
        )
        self.assertEqual(
            path.read_bytes(), before, "settings.ini was left half written"
        )

    @unittest.skipIf(
        sys.platform == "win32", "the key file only exists off Windows"
    )
    def test_key_file_is_never_left_short(self):
        from spm_report import secret

        folder = self.tmp / "k"
        folder.mkdir()
        self.run_cut(lambda: secret._dev_key(folder))
        f = folder / secret._KEY_FILE
        self.assertIn(
            f.stat().st_size if f.exists() else 0,
            (0, 32),
            "a short key file was left behind",
        )
        if f.exists():
            self.assertEqual(
                f.stat().st_size,
                32,
                "the key file is left short, so the next start reads a bad key",
            )
