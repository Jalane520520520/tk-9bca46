"""The parts of the request handler that every route uses."""

from __future__ import annotations

import datetime
import email.policy
import html
import json
import time
import urllib.parse
from email.parser import BytesParser
from http import cookies
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable

from spm_report import auth, faultlog, messages, web_state
from spm_report.faultlog import logger
from spm_report.sources import DbError
from spm_report.web_admin import (
    pictures_page,
)
from spm_report.web_login import (
    db_down_page,
    page,
)
from spm_report.web_routes import JSON_ROUTES


def _back_to_get(path: str, body: bytes) -> bytes:
    p = urllib.parse.urlparse(path).path
    home = next(
        (
            h
            for h in ("/admin", "/db", "/pictures")
            if p == h or p.startswith(h + "/")
        ),
        "/",
    )
    js = f"<script>history.replaceState(null,'','{home}')</script>".encode()
    i = body.rfind(b"</body>")
    return (
        body[:i] + js + body[i:]
        if i >= 0
        else body.rstrip()[:-7] + js + b"</html>"
    )


class BadLength(ValueError):
    """A request's Content-Length is not a number of bytes."""


# A refused body is read and dropped for at most this long: the client sends the whole body
# before it reads the answer, and an unread body closed under it resets the connection.
DRAIN_SECONDS = 10


class HandlerBase(BaseHTTPRequestHandler):
    activity: Any
    open_after: bool
    print_after: bool
    log_folder: Any
    clock: Callable[[], datetime.datetime]
    has_reply_started = False

    def _tok(self):
        tok = cookies.SimpleCookie(self.headers.get("Cookie", "")).get("s")
        return tok.value if tok else ""

    def _user(self):
        data = auth.load()
        user = web_state.session(self._tok(), self.clock(), data["users"])
        if user and auth.check_access(user[0], data=data):
            web_state.end_session(self._tok())
            return None
        return user

    def _sudo(self) -> bool:
        return (
            web_state.SUDO.get(self._tok(), datetime.datetime.min)
            > self.clock()
        )

    def _send(self, body: bytes, status=200, headers=None):
        if self.command == "POST" and body.rstrip().endswith(b"</html>"):
            body = _back_to_get(self.path, body)
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.has_reply_started = True
        super().end_headers()

    def _json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def _pic_reply(
        self, user, msg: str = "", error: str = "", show: bool = False
    ):
        if self.headers.get("X-Inline"):
            return self._json(
                {"ok": not error, "text": error or msg, "show": show}
            )
        return self._send(pictures_page(user, msg=msg, error=error))

    def _body_size(self) -> int:
        """The body's declared length; BadLength when it is not a number."""
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            raise BadLength from None
        if size < 0:
            raise BadLength
        return size

    def _drop_body(self, size: int) -> None:
        """Read a refused body, after its answer is sent, and keep none of it, so a browser that
        is still sending gets the answer; one that takes longer than DRAIN_SECONDS is cut off."""
        self.close_connection = True
        deadline = time.monotonic() + DRAIN_SECONDS
        try:
            while size > 0 and (left := deadline - time.monotonic()) > 0:
                self.connection.settimeout(left)
                got = self.rfile.read(min(size, 64 * 1024))
                if not got:
                    return
                size -= len(got)
        except OSError:
            return

    def _form(self):
        raw = self.rfile.read(self._body_size())
        ctype = self.headers.get("Content-Type", "")
        if ctype.startswith("multipart/form-data"):
            msg = BytesParser(policy=email.policy.default).parsebytes(
                b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + raw
            )
            form, files = {}, {}
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if part.get_filename():
                    files[name] = (
                        part.get_filename(),
                        part.get_payload(decode=True) or b"",
                    )
                else:
                    form.setdefault(name, []).append(part.get_content().strip())
            self.files = files
            return form
        self.files = {}
        text = raw.decode("utf-8")
        form = urllib.parse.parse_qs(text)
        if "title" not in form and "title" in urllib.parse.parse_qs(
            text, keep_blank_values=True
        ):
            form["title"] = [""]
        return form

    def _drop_queued_headers(self):
        # http.server keeps the status line and headers of a reply in this list until end_headers() sends them,
        # and has no public way to take them back. An error between send_response() and end_headers() would
        # otherwise put the error page's status line behind the half-made one. (tests/test_unexpected_errors.py
        # fails if a Python version renames it.)
        self._headers_buffer = []

    def _replies_in_json(self) -> bool:
        return bool(
            self.headers.get("X-Inline")
            or (
                self.command == "POST"
                and urllib.parse.urlparse(self.path).path in JSON_ROUTES
            )
        )

    def _route(self) -> str:
        """'METHOD /path', without the query string (it can hold what was typed)."""
        return f"{self.command} {urllib.parse.urlparse(self.path).path}"

    def _fault(self, number):
        if self.has_reply_started:
            return  # the reply has begun; a second one would only corrupt it
        self._drop_queued_headers()
        text = messages.FAULT + messages.FAULT_NUMBER.format(number=number)
        try:
            if self._replies_in_json():
                return self._json(
                    {
                        "ok": False,
                        "text": text,
                        "warn": True,
                        "total": 0,
                        "per": {},
                        "html": f"<div class=hint>{html.escape(text)}</div>",
                    }
                )
            return self._send(
                page(
                    f"<div class='wrap acc'><h2>{messages.FAULT_HEADING}</h2>"
                    f"<div class=err>{html.escape(text)}</div>"
                    f"<p><a href=/>{messages.BACK}</a></p></div>"
                ),
                500,
            )
        except OSError:
            pass

    def guard(self, fn):
        activity = self.activity
        self.has_reply_started = False
        if activity is not None and not activity.enter():
            self.close_connection = True  # a body is not read while closing
            return self._send(page(messages.CLOSING), 503)
        try:
            return fn()
        except DbError as e:
            if self.headers.get("X-Inline"):
                return self._json(
                    {
                        "ok": False,
                        "text": messages.DATABASE_UNREACHABLE.format(reason=e),
                    }
                )
            return self._send(db_down_page(self._user(), str(e)), 503)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # the browser closed the connection: nothing to answer, not a fault of the app
        except (
            Exception
        ):  # nobody planned for it: logged with a number the page shows
            number = faultlog.new_fault_number()
            logger.exception(
                "fault %s %s",
                number,
                self._route(),
                extra={"folder": self.log_folder or faultlog.profile_dir()},
            )
            return self._fault(number)
        finally:
            try:
                web_state.close_source()
            finally:
                if activity is not None:
                    activity.leave()
