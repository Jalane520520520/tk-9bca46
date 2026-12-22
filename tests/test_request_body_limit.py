"""A request body over its route's limit is refused (413) before it is read, with nobody
logged in too: a 40 MB login form used to be read into memory in full (ticket 78,
issue #83). A picture upload keeps its own, larger limit."""

import http.client
import json
import socket
import unittest

from tests.live_app import LiveApp


class BodyLimit(LiveApp):
    def declare(self, path, length, sent=b"user=x&password="):
        """Send the headers of a body of `length` bytes but only the first few:
        a server that reads before refusing waits for the rest and never answers."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(
                f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                "Content-Type: application/x-www-form-urlencoded\r\n"
                f"Content-Length: {length}\r\n\r\n".encode()
                + sent
            )
            try:
                reply = s.recv(4096)
            except TimeoutError:
                return "no answer: the server was still reading the body"
        return reply.split(b"\r\n", 1)[0].decode()

    def test_a_40_mb_login_form_is_refused_before_it_is_read(self):
        self.assertIn(" 413 ", self.declare("/login", 40 * 1024 * 1024))

    def test_a_40_mb_login_form_sent_in_full_gets_the_refusal(self):
        """The red team's test (run 50636669643): the client sends all 40 MB, then reads."""
        reply = self.req(
            "POST",
            "/login",
            body=b"user=x&password=" + b"A" * (40 * 1024 * 1024),
        )
        self.assertEqual(reply.status, 413)

    def test_a_picture_upload_over_its_limit_is_refused_before_it_is_read(self):
        self.assertIn(
            " 413 ", self.declare("/pictures/upload", 40 * 1024 * 1024)
        )

    def test_a_length_that_is_not_a_number_is_refused(self):
        self.assertIn(" 400 ", self.declare("/login", "lots"))

    def send(self, path, body, inline=False):
        """The whole body, as a browser sends it; the reply's status and text."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if inline:
            headers["X-Inline"] = "1"
        c.request("POST", path, body, headers)
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_a_page_that_reads_json_gets_json_back(self):
        status, text = self.send(
            "/quick/save", b"cards=" + b"x" * (2 * 1024 * 1024)
        )
        self.assertEqual(status, 413)
        self.assertEqual(
            json.loads(text),
            {"ok": False, "text": "提交的内容太大，请刷新页面后重试。"},
        )

    def test_an_inline_picture_over_the_limit_says_so(self):
        status, text = self.send(
            "/pictures/upload", b"x" * (17 * 1024 * 1024), inline=True
        )
        self.assertEqual(
            (status, json.loads(text)["text"]),
            (413, "图片超过 15 MB，请压缩后重试"),
        )

    def test_an_ordinary_login_still_works(self):
        self.assertEqual(
            self.req("POST", "/login", {"user": "op", "password": "x"}).status,
            401,
        )


if __name__ == "__main__":
    unittest.main()
