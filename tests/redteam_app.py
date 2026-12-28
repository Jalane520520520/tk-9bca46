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

PASSWORD = "pw-123456"


class App:
    def __init__(self, folder):
        self.d = folder  # the red-team tests read it as app.d
        self.cookie = {}

    def req(self, method, path, form=None, who=None, headers=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=30
        )
        sent_headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": self.cookie.get(who, ""),
        }
        sent_headers.update(headers or {})
        connection.request(
            method,
            path,
            urllib.parse.urlencode(form, doseq=True)
            if form is not None
            else None,
            sent_headers,
        )
        reply = connection.getresponse()
        body = reply.read()
        return (
            reply.status,
            (reply.getheader("Set-Cookie") or "").split(";")[0],
            body,
        )

    def login(self, who):
        self.cookie[who] = self.req(
            "POST", "/login", {"user": who, "password": PASSWORD}
        )[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    folder = tmp_path
    (folder / "out").mkdir()
    for target, name, value in (
        (auth, "USERS_PATH", folder / "users.json"),
        (ui_settings, "PATH", folder / "ui.json"),
        (ui_settings, "REPORT_DB_PATH", folder / "report_db.json"),
        (quick, "PATH", folder / "q.json"),
        (quick, "LAST_PATH", folder / "last.json"),
        (web.Handler, "open_after", False),
        (web.Handler, "print_after", False),
        (
            config,
            "load_report",
            lambda: ReportConfig(picture_dir=folder / "pics", limits=[]),
        ),
        (license, "check", lambda *a, **k: (True, "")),
    ):
        monkeypatch.setattr(target, name, value)
    old = dict(web_state.STATE)
    auth.set_password("admin", PASSWORD, role="admin")
    auth.set_password("op", PASSWORD, role="operator")
    httpd = web.serve("mock", port=0, open_browser=False)
    web_state.STATE["settings"].output_dir = folder / "out"
    running = App(folder)
    running.port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    running.login("admin")
    running.login("op")
    yield running
    httpd.shutdown()
    web_state.STATE.clear()
    web_state.STATE.update(old)
    web_state.LOGINS.clear()
    web_state.SUDO.clear()
