import json
from unittest import mock

from spm_report import quick, web_state
from spm_report.model import Machine
from spm_report.sources import mock as mocksrc

EVIL = "\"'><img src=x onerror=alert(1)>"


def test_names_with_markup_are_encoded_in_the_main_page(app, monkeypatch):
    evil_machines = {
        "CNTV": [Machine("m1", "A-" + EVIL, "n" + EVIL)],
        "BON" + EVIL: [Machine("m3", "B1", "x")],
    }
    monkeypatch.setattr(mocksrc, "_MACHINES", evil_machines)
    import spm_report.auth as auth
    auth.set_password("u" + EVIL, "pw-123456", role="admin")
    status, cookie, _ = app.req("POST", "/login", {"user": "u" + EVIL, "password": "pw-123456"})
    app.cookie["evil"] = cookie
    # a saved quick report with a hostile name, too
    monkeypatch.setattr(quick, "load", lambda *a, **k: [{"name": "</script><script>alert(1)</script>"}])
    for who in ("evil", "admin"):
        status, _, body = app.req("GET", "/", who=who)
        html = body.decode("utf-8", "replace")
        assert status == 200
        assert "&lt;img src=x" in html, f"hostile names never reached the page for {who}"
        assert "<img src=x" not in html, f"raw tag survived for {who}"
        assert "</script><script>alert(1)" not in html
