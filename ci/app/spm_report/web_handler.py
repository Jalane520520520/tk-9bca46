"""The parts of the request handler that every route uses."""

from __future__ import annotations

import email.policy
import html
import json
import urllib.parse
from email.parser import BytesParser
from http import cookies
from http.server import BaseHTTPRequestHandler
from typing import Any

from spm_report import auth, faultlog, web
from spm_report.sources.sql import DbError
from spm_report.web_admin import (
    pictures_page,
)
from spm_report.web_login import (
    _db_down_page,
    page,
)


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


FAULT_MESSAGE = "程序发生错误，本次操作未完成。请重试；如问题仍然存在，请将本机的 desktop.log 文件发送给供应商。"


class HandlerBase(BaseHTTPRequestHandler):
    activity: Any
    open_after: bool
    print_after: bool
    log_folder: Any
    has_reply_started = False

    def _tok(self):
        tok = cookies.SimpleCookie(self.headers.get("Cookie", "")).get("s")
        return tok.value if tok else ""

    def _user(self):
        user = web.SESSIONS.get(self._tok())
        if user and auth.check_access(user[0]):
            web.SESSIONS.pop(self._tok(), None)
            return None
        return user

    def _sudo(self) -> bool:
        return (
            web.SUDO.get(self._tok(), web.datetime.datetime.min)
            > web.datetime.datetime.now()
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

    def _json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def _pic_reply(  # noqa: PLR0913
        self, user, msg: str = "", error: str = "", show: bool = False
    ):
        if self.headers.get("X-Inline"):
            return self._send(
                json.dumps(
                    {"ok": not error, "text": error or msg, "show": show}
                ).encode("utf-8")
            )
        return self._send(pictures_page(user, msg=msg, error=error))

    def _form(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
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
        route = web.POST_ROUTES.get(urllib.parse.urlparse(self.path).path)
        return bool(
            self.headers.get("X-Inline")
            or (self.command == "POST" and route and route.replies_in_json)
        )

    def _fault(self, error):
        route = f"{self.command} {urllib.parse.urlparse(self.path).path}"
        number = ""
        try:
            number = faultlog.log_fault(
                self.log_folder or faultlog.profile_dir(), route, error
            )
        except Exception:  # noqa: BLE001, S110
            pass  # the log is where a fault is told; if it cannot be written, the user still gets the page below
        if self.has_reply_started:
            return  # the reply has begun; a second one would only corrupt it
        self._drop_queued_headers()
        text = FAULT_MESSAGE + (f"（错误编号：{number}）" if number else "")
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
                    f"<div class='wrap acc'><h2>程序错误</h2><div class=err>{html.escape(text)}</div>"
                    "<p><a href=/>返回</a></p></div>"
                ),
                500,
            )
        except OSError:
            pass

    def guard(self, fn):
        activity = self.activity
        self.has_reply_started = False
        if activity is not None and not activity.enter():
            if self.command == "POST":
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
            return self._send(page("程序正在关闭，请稍候再打开。"), 503)
        try:
            return fn()
        except DbError as e:
            if self.headers.get("X-Inline"):
                return self._json(
                    {"ok": False, "text": f"无法连接到数据库：{e}"}
                )
            return self._send(_db_down_page(self._user(), str(e)), 503)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # the browser closed the connection: nothing to answer, not a fault of the app
        except Exception as e:  # noqa: BLE001
            return self._fault(e)
        finally:
            try:
                close = getattr(web.STATE.get("source"), "close", None)
                if close:
                    close()
            finally:
                if activity is not None:
                    activity.leave()
