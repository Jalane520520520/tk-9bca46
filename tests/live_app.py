"""The real web server on loopback, with real accounts, over the Client's recorded Database export.

A test class that subclasses LiveApp gets a running server (the app's own `web.serve`), an Admin
called "admin", an Operator called "op" (more through `accounts`), the data of tests/real_export.py
and a request helper that sends the cookie of one account. Every file the app writes (accounts,
settings, quick reports, the Operators' Database choice) goes to a folder that is new for the test.
"""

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
    cookie: str  # the Set-Cookie value of the reply, "" when none
    text: str
    body: bytes
    location: str = ""  # the Location header of a redirect, "" when none


def pdf_text(body: bytes) -> str:
    """All the text of a PDF Report, page after page."""
    pdf = pdfium.PdfDocument(body)
    return "".join(page.get_textpage().get_text_range() for page in pdf)


class LiveApp(unittest.TestCase):
    accounts = (("admin", "admin"), ("op", "operator"))

    def make_source(self, folder: Path):
        """The data the server reads; a test class that needs more than one Database overrides this."""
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
        """Start the server; restart=True is a new run of the program: the state in memory is gone."""
        if restart:  # a new process: what the old one kept in memory is gone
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

    def req(
        self, method, path, form=None, who=None, body=None, headers=None
    ) -> Reply:
        """One request as the account `who` (nobody when None); form is a dict of lists or strings,
        body the raw bytes to send instead, headers any the request adds or replaces."""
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
                **(headers or {}),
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

    def upload_picture(
        self, database: str, machine: str, filename: str, data: bytes, who: str
    ) -> Reply:
        """The page's Point picture upload: the X-Inline request web_main_script.py sends."""
        boundary = "----spm-live-app"
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="machine"\r\n\r\n{machine}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{database}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="picture"; filename="{filename}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
            + data
            + f"\r\n--{boundary}--\r\n".encode()
        )
        return self.req(
            "POST",
            "/pictures/upload",
            who=who,
            body=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "X-Inline": "1",
            },
        )

    def download_link(self, page: str) -> str:
        """The address behind 下载报告 on a page that says a report was made."""
        return re.search(r"<a download href='([^']+)'>", page).group(1)

    def report_text(self, link: str, who: str) -> str:
        """All the text of the Word or PDF Report behind a download link, fetched as `who`."""
        got = self.req("GET", link, who=who)
        self.assertEqual(got.status, 200, link)
        if got.body.startswith(b"%PDF"):
            return pdf_text(got.body)
        word = docx.Document(io.BytesIO(got.body))
        cells = [c.text for t in word.tables for r in t.rows for c in r.cells]
        return "\n".join([p.text for p in word.paragraphs] + cells)
