from __future__ import annotations

import http.client
import io
import re
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from typing import NamedTuple
from unittest import mock

import docx
import pypdfium2 as pdfium

from spm_report import auth, config, quick, ui_settings, web, web_state
from spm_report.config import ReportConfig
from tests import real_export

PASSWORD = "Pw-123456"


class Reply(NamedTuple):
    status: int
    cookie: str
    text: str
    body: bytes
    location: str = ""


class LiveApp(unittest.TestCase):
    accounts = (("admin", "admin"), ("op", "operator"))

    def make_source(self, folder: Path):
        return real_export.real_source(folder)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        for target, name, value in (
            (auth, "USERS_PATH", self.d / "users.json"),
            (ui_settings, "PATH", self.d / "ui.json"),
            (ui_settings, "REPORT_DB_PATH", self.d / "report_db.json"),
            (quick, "PATH", self.d / "q.json"),
            (quick, "LAST_PATH", self.d / "last.json"),
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
            (
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.d / "pics", limits=[]),
            ),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, role in self.accounts:
            auth.set_password(name, PASSWORD, role=role)
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        self.cookie = {}
        self.start()

    def start(self, restart: bool = False):
        if restart:
            web_state.STATE.pop("made", None)
            web_state.LOGINS.clear()
        serve = web.serve.real if restart else web.serve
        self.httpd = serve("mock", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = self.d / "out"
        web_state.STATE["settings"].output_dir.mkdir(exist_ok=True)
        web_state.STATE["source"] = self.src = self.make_source(self.d)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        for name, _ in self.accounts:
            self.cookie[name] = self.login(name)

    def login(self, who: str) -> str:
        return self.req(
            "POST", "/login", {"user": who, "password": PASSWORD}
        ).cookie

    def req(self, method, path, form=None, who=None, body=None) -> Reply:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request(
            method,
            path,
            body
            if body is not None
            else urllib.parse.urlencode(form, doseq=True)
            if form is not None
            else None,
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": self.cookie.get(who, ""),
            },
        )
        r = c.getresponse()
        got = r.read()
        return Reply(
            r.status,
            (r.getheader("Set-Cookie") or "").split(";")[0],
            got.decode("utf-8", "replace"),
            got,
            r.getheader("Location") or "",
        )

    def download_link(self, page: str) -> str:
        return re.search(r"<a download href='([^']+)'>", page).group(1)

    def report_text(self, link: str, who: str) -> str:
        got = self.req("GET", link, who=who)
        self.assertEqual(got.status, 200, link)
        if got.body.startswith(b"%PDF"):
            pdf = pdfium.PdfDocument(got.body)
            return "".join(
                pdf[i].get_textpage().get_text_range() for i in range(len(pdf))
            )
        word = docx.Document(io.BytesIO(got.body))
        cells = [c.text for t in word.tables for r in t.rows for c in r.cells]
        return "\n".join([p.text for p in word.paragraphs] + cells)
