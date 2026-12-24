def test_login_post_from_foreign_origin_without_token_is_rejected(app):
    status, cookie, _ = app.req(
        "POST",
        "/login",
        {"user": "op", "password": "pw-123456"},
        headers={
            "Origin": "http://evil.example",
            "Referer": "http://evil.example/x.html",
            "Cookie": "",
        },
    )
    assert status in (400, 403) and not cookie, (
        f"foreign-origin login accepted: {status} cookie={cookie!r}"
    )
