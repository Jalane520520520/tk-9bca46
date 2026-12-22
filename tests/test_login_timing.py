"""An unknown account name costs the same password hash as a real one, so the
login time does not list which names exist (ticket 79, red team ticket 60)."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from spm_report import auth
from tests.live_app import LiveApp


def _rounds_hashed(name, password, path):
    with mock.patch.object(
        auth.hashlib, "pbkdf2_hmac", wraps=auth.hashlib.pbkdf2_hmac
    ) as pbkdf2:
        auth.verify(name, password, path)
    return [c.args[3] for c in pbkdf2.call_args_list]


def _fastest_of_three(name, password, path):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        auth.verify(name, password, path)
        times.append(time.perf_counter() - start)
    return min(times)


class LoginTiming(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = Path(folder.name) / "users.json"
        auth.set_password("admin", "pw-aaaaaa", "admin", self.p)

    def test_an_unknown_name_runs_the_full_password_hash(self):
        self.assertEqual(
            _rounds_hashed("nobody", "pw-aaaaaa", self.p), [auth.ITERATIONS]
        )
        self.assertEqual(
            _rounds_hashed("admin", "wrong-pw", self.p), [auth.ITERATIONS]
        )

    def test_an_unknown_name_is_still_refused(self):
        self.assertIsNone(auth.verify("nobody", "pw-aaaaaa", self.p))
        self.assertIsNone(auth.verify("", "", self.p))

    def test_an_unknown_name_takes_about_as_long_as_a_wrong_password(self):
        known = _fastest_of_three("admin", "wrong-pw", self.p)
        unknown = _fastest_of_three("nobody", "wrong-pw", self.p)
        self.assertGreater(unknown, known / 2)


class LoginPageTiming(LiveApp):
    """The red team's check (run 50636669643), through the real login page."""

    def login_seconds(self, name):
        start = time.perf_counter()
        for _ in range(4):
            self.req("POST", "/login", {"user": name, "password": "x"})
        return time.perf_counter() - start

    def test_an_unknown_name_on_the_login_page_costs_as_much(self):
        self.login_seconds("admin")
        unknown = self.login_seconds("nosuchuser")
        known = self.login_seconds("admin")
        self.assertLess(known, unknown * 3)


if __name__ == "__main__":
    unittest.main()
