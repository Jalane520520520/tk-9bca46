"""The red-team harness (redteam-results/verify-50785950986/tests/conftest.py) as an `app` fixture,
so a red-team test the ticket names runs here as written: the app's own web server on loopback,
the mock data source, an Admin "admin" and an Operator "op" signed in, licence check bypassed."""

from __future__ import annotations

import http.client
import threading
import urllib.parse

import pytest

from spm_report import auth, config, license, quick, ui_settings, web, web_state
from spm_report.config import ReportConfig

PW = "pw-123456"


class App:
    def __init__(self, d):
        self.d = d
        self.cookie = {}

    def req(self, method, path, form=None, who=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": self.cookie.get(who, ""),
        }
        h.update(headers or {})
        c.request(
            method,
            path,
            urllib.parse.urlencode(form, doseq=True)
            if form is not None
            else None,
            h,
        )
        r = c.getresponse()
        body = r.read()
        return r.status, (r.getheader("Set-Cookie") or "").split(";")[0], body

    def login(self, who):
        self.cookie[who] = self.req(
            "POST", "/login", {"user": who, "password": PW}
        )[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    d = tmp_path
    (d / "out").mkdir()
    for target, name, value in (
        (auth, "USERS_PATH", d / "users.json"),
        (ui_settings, "PATH", d / "ui.json"),
        (ui_settings, "REPORT_DB_PATH", d / "report_db.json"),
        (quick, "PATH", d / "q.json"),
        (quick, "LAST_PATH", d / "last.json"),
        (web.Handler, "open_after", False),
        (web.Handler, "print_after", False),
        (
            config,
            "load_report",
            lambda: ReportConfig(picture_dir=d / "pics", limits=[]),
        ),
        (license, "check", lambda *a, **k: (True, "")),
    ):
        monkeypatch.setattr(target, name, value)
    old = dict(web_state.STATE)
    auth.set_password("admin", PW, role="admin")
    auth.set_password("op", PW, role="operator")
    httpd = web.serve("mock", port=0, open_browser=False)
    web_state.STATE["settings"].output_dir = d / "out"
    a = App(d)
    a.port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    a.login("admin")
    a.login("op")
    yield a
    httpd.shutdown()
    web_state.STATE.clear()
    web_state.STATE.update(old)
    web_state.LOGINS.clear()
    web_state.SUDO.clear()
