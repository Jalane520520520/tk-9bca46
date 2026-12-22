"""Shared harness: the real web server on loopback, every state file in a temp folder."""
from __future__ import annotations

import http.client
import tempfile
import threading
import urllib.parse
from pathlib import Path
from unittest import mock

from spm_report import auth, config, quick, ui_settings, web, web_state
from spm_report.config import ReportConfig
from spm_report.sources.mock import MockSource

PW = "pw-123456"


class App:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.patches = []
        for target, name, value in (
            (auth, "USERS_PATH", self.d / "users.json"),
            (ui_settings, "PATH", self.d / "ui.json"),
            (ui_settings, "REPORT_DB_PATH", self.d / "report_db.json"),
            (quick, "PATH", self.d / "q.json"),
            (quick, "LAST_PATH", self.d / "last.json"),
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
            (config, "load_report", lambda: ReportConfig(picture_dir=self.d / "pics", limits=[])),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.patches.append(p)
        p = mock.patch.dict("os.environ", {"SPM_STATE_DIR": str(self.d / "state")})
        p.start()
        self.patches.append(p)
        auth.set_password("admin", PW, role="admin")
        auth.set_password("op", PW, role="operator")
        auth.set_password("op2", PW, role="operator")
        self.old = dict(web_state.STATE)
        web_state.STATE["settings"] = config.Settings(output_dir=self.d / "out")
        web_state.STATE["settings"].output_dir.mkdir()
        web_state.STATE["source"] = MockSource()
        web_state.SESSIONS.clear()
        self.httpd = web._page_server()(("127.0.0.1", 0), web.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        for p in self.patches:
            p.stop()
        web_state.STATE.clear()
        web_state.STATE.update(self.old)
        self.tmp.cleanup()

    def req(self, method, path, form=None, cookie="", body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Content-Type": "application/x-www-form-urlencoded", "Cookie": cookie}
        h.update(headers or {})
        data = body if body is not None else (
            urllib.parse.urlencode(form, doseq=True) if form is not None else None)
        c.request(method, path, data, h)
        r = c.getresponse()
        got = r.read()
        return r.status, (r.getheader("Set-Cookie") or "").split(";")[0], got.decode("utf-8", "replace")

    def login(self, who, pw=PW):
        st, ck, _ = self.req("POST", "/login", {"user": who, "password": pw})
        return st, ck
