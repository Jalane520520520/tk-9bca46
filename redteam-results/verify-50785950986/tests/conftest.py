"""Shared harness: the app's own web server on loopback, mock data source, licence check bypassed."""
import http.client
import sys
import threading
import urllib.parse
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from spm_report import auth, config, quick, ui_settings, web, web_state  # noqa: E402
from spm_report.config import ReportConfig  # noqa: E402

PW = "pw-123456"


class App:
    def __init__(self, d):
        self.d = d
        self.cookie = {}

    def req(self, method, path, form=None, who=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Content-Type": "application/x-www-form-urlencoded",
             "Cookie": self.cookie.get(who, "")}
        h.update(headers or {})
        c.request(method, path,
                  urllib.parse.urlencode(form, doseq=True) if form is not None else None, h)
        r = c.getresponse()
        body = r.read()
        return r.status, (r.getheader("Set-Cookie") or "").split(";")[0], body

    def login(self, who):
        self.cookie[who] = self.req("POST", "/login", {"user": who, "password": PW})[1]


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
        (config, "load_report", lambda: ReportConfig(picture_dir=d / "pics", limits=[])),
    ):
        monkeypatch.setattr(target, name, value)
    monkeypatch.setenv("SPM_STATE_DIR", str(d / "state"))
    monkeypatch.setenv("ProgramData", str(d / "pd"))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    # licence bypass in OUR harness only
    from spm_report import license
    monkeypatch.setattr(license, "check", lambda *a, **k: (True, ""))
    old = dict(web_state.STATE)
    auth.set_password("admin", PW, role="admin")
    auth.set_password("op", PW, role="operator")
    httpd = web.serve("mock", port=0, open_browser=False)
    web_state.STATE["settings"].output_dir = d / "out"
    a = App(d)
    a.port = httpd.server_address[1]
    a.httpd = httpd
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    a.login("admin")
    a.login("op")
    yield a
    httpd.shutdown()
    web_state.STATE.clear()
    web_state.STATE.update(old)
    web_state.SESSIONS.clear()
