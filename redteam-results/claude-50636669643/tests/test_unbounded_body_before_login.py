"""POST /login needs no account, yet the server reads the whole body into memory first (web_handler._form)."""
import rt_support as r


def test_huge_unauthenticated_body_is_refused():
    a = r.App()
    try:
        status, _, _ = a.req("POST", "/login", body=b"user=x&password=" + b"A" * (40 * 1024 * 1024))
        assert status == 413, f"40 MB body to the login form was read and answered {status}, not refused"
    finally:
        a.close()
