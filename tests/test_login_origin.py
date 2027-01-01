"""A login is taken only from a page of this app (ticket 83): what the browser's Origin and
Sec-Fetch-Site headers say decides, read by spm_report.request_origin."""

from __future__ import annotations

import pytest

from spm_report.request_origin import ForeignPage, check_sent_by_this_app

HOST = "127.0.0.1:8765"


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": HOST},
        {"Host": HOST, "Origin": f"http://{HOST}"},
        {"Host": "localhost:8765", "Origin": "http://localhost:8765"},
        {
            "Host": HOST,
            "Origin": f"http://{HOST}",
            "Sec-Fetch-Site": "same-origin",
        },
        {"Host": HOST, "Sec-Fetch-Site": "none"},
    ],
)
def test_a_request_from_this_app_or_with_no_browser_headers_goes_on(headers):
    check_sent_by_this_app(headers)


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": HOST, "Origin": "http://evil.example"},
        {"Host": HOST, "Origin": "null"},
        {"Host": HOST, "Origin": "http://127.0.0.1:9999"},
        {"Host": HOST, "Origin": "http://localhost:8765"},
        {"Host": HOST, "Sec-Fetch-Site": "cross-site"},
        {"Host": HOST, "Sec-Fetch-Site": "same-site"},
        {
            "Host": HOST,
            "Origin": f"http://{HOST}",
            "Sec-Fetch-Site": "cross-site",
        },
    ],
)
def test_a_request_a_foreign_page_sent_is_refused(headers):
    with pytest.raises(ForeignPage):
        check_sent_by_this_app(headers)


def test_the_login_page_of_this_app_still_logs_in(app):
    status, cookie, _ = app.req(
        "POST",
        "/login",
        {"user": "op", "password": "pw-123456"},
        headers={
            "Origin": f"http://127.0.0.1:{app.port}",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert status == 200 and cookie.startswith("s=")


def test_a_foreign_login_says_where_to_log_in_and_sets_no_cookie(app):
    status, cookie, body = app.req(
        "POST",
        "/login",
        {"user": "op", "password": "pw-123456"},
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert (status, cookie) == (403, "")
    assert "请在本软件的登录页重新登录" in body.decode("utf-8")
