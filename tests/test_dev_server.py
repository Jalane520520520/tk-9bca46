"""tools/dev_server.py, the app agent-browser drives: it prints an address, the
login page answers there, and the accounts it names can log in."""

import http.client
import subprocess
import sys
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DevServer(unittest.TestCase):
    def setUp(self):
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "tools" / "dev_server.py")],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        self.addCleanup(self.proc.wait, 30)
        self.addCleanup(self.proc.kill)
        self.address = self.read_address()

    def read_address(self):
        for _ in range(20):
            line = self.proc.stdout.readline()
            if line.startswith("http://"):
                return urllib.parse.urlsplit(line.split()[0])
        self.fail("tools/dev_server.py printed no address")

    def request(self, method, path, form=None):
        connection = http.client.HTTPConnection(
            self.address.hostname, self.address.port, timeout=30
        )
        connection.request(
            method,
            path,
            urllib.parse.urlencode(form) if form else None,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        reply = connection.getresponse()
        reply.read()
        connection.close()
        return reply

    def test_the_login_page_answers_at_the_printed_address(self):
        self.assertEqual(self.request("GET", "/").status, 200)

    def test_both_accounts_it_names_can_log_in(self):
        from tests.live_app import PASSWORD

        for user in ("admin", "op"):
            with self.subTest(user=user):
                reply = self.request(
                    "POST", "/login", {"user": user, "password": PASSWORD}
                )
                self.assertIn(reply.status, (200, 302, 303))
                self.assertTrue(reply.getheader("Set-Cookie"))


if __name__ == "__main__":
    unittest.main()
