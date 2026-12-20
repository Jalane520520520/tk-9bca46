"""An Admin resets an Operator's password (e.g. after a leak); the old session cookie keeps working."""
import rt_support as r


def test_old_session_dies_when_password_is_reset():
    a = r.App()
    try:
        _, op = a.login("op")
        _, adm = a.login("admin")
        assert a.req("GET", "/", cookie=op)[0] == 200
        s, _, body = a.req("POST", "/admin/save", {"name": "op", "new": "brand-new-pw", "confirm_pw": r.PW}, cookie=adm)
        assert "已保存" in body
        assert a.req("GET", "/", cookie=op)[2].count("name=password") > 0 or a.req("GET", "/", cookie=op)[0] != 200, \
            "the cookie issued before the password reset still opens the main page"
    finally:
        a.close()
