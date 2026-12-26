"""A live app server on the Client's real Database export (tests/real_export.py, ticket 38)."""

import http.server
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from spm_report import auth, config, quick, ui_settings, web, web_state
from spm_report.config import ReportConfig, Settings
from tests import real_export

MARK = "ZXQ"


EVIL = f"<{MARK} id=x>&\"'</script><{MARK}2>"


class Live(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "pics").mkdir()
        env = mock.patch.dict(
            os.environ,
            {
                "ProgramData": str(self.tmp / "pd"),
                "APP_STATE_DIR": str(self.tmp / "state"),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCALAPPDATA", None)
        self.src = real_export.real_source(self.tmp / "export")
        old = dict(web_state.STATE)
        web_state.STATE["source"] = self.src
        web_state.STATE["settings"] = Settings(output_dir=self.tmp / "out")
        web_state.STATE.pop("made", None)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        web_state.LOGINS.clear()
        web_state.SUDO.clear()
        for p in (
            mock.patch.object(auth, "USERS_PATH", self.tmp / "users.json"),
            mock.patch.object(ui_settings, "PATH", self.tmp / "ui.json"),
            mock.patch.object(
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.tmp / "pics"),
            ),
            mock.patch.object(quick, "last", lambda name: {}),
        ):
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("boss", "boss-123456", role="admin")
        auth.set_password("op", "op-1234567", role="operator")
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), web.Handler
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def call(self, method, path, form=None, cookie="", raw=None, headers=None):
        data = (
            raw
            if raw is not None
            else (
                urllib.parse.urlencode(form, doseq=True).encode()
                if form is not None
                else None
            )
        )
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Cookie": cookie, **(headers or {})},
        )
        opener = urllib.request.build_opener(NoRedirect)
        try:
            r = opener.open(req, timeout=20)
            return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            return 0, {}, f"{type(e).__name__}: {e}".encode()

    def login(self, name, pw):
        st, h, _ = self.call("POST", "/login", {"user": name, "password": pw})
        self.assertEqual(st, 200, f"login as {name}")
        return h.get("Set-Cookie", "").split(";")[0]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None
