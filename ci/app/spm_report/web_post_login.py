"""POST routes: set up, forgotten password, log in."""

from __future__ import annotations

from spm_report import (
    auth,
    login_guard,
    password_rule,
    request_origin,
    web_state,
)
from spm_report.sources import DbError
from spm_report.web_handler import HandlerBase
from spm_report.web_login import (
    certificate_refused_page,
    db_down_page,
    forgot_page,
    login_page,
    setup_page,
)
from spm_report.web_main_page import main_page

FOREIGN_PAGE = (
    "此登录请求不是从本软件的登录页发出的，未登录。请在本软件的登录页重新登录。"
)


class PostLoginMixin(HandlerBase):
    def _post_setup(self, u, f, user):
        if not auth.needs_setup():
            return self._send(login_page(ok="管理员密码已设置，请直接登录"))
        new, confirm = f.get("new", [""])[0], f.get("confirm", [""])[0]
        try:
            password_rule.check(new)
        except password_rule.WeakPassword as e:
            return self._send(setup_page(str(e)), 400)
        if new != confirm:
            return self._send(
                setup_page("两次输入的密码不一致，请重新输入"), 400
            )
        auth.setup_admin(new)
        return self._send(login_page(ok="设置完成，请使用 admin 和新密码登录"))

    def _post_forgot(self, u, f, user):
        new, confirm = f.get("new", [""])[0], f.get("confirm", [""])[0]
        cert = self.files.get("cert", ("", b""))[1]
        if not cert:
            return self._send(forgot_page("请先选择供应商提供的重设证书"), 400)
        if new != confirm:
            return self._send(
                forgot_page("两次输入的密码不一致，请重新输入"), 400
            )
        try:
            name = auth.reset_with_certificate(cert, new)
        except password_rule.WeakPassword as e:  # fixable here: the form again
            return self._send(forgot_page(str(e)), 400)
        except ValueError as e:  # the certificate itself: nothing to type here
            return self._send(certificate_refused_page(str(e)), 403)
        return self._send(
            login_page(ok=f"密码已重设，请使用 {name} 和新密码登录")
        )

    def _post_login(self, u, f, user):
        try:
            request_origin.check_sent_by_this_app(self.headers)
        except request_origin.ForeignPage:
            return self._send(login_page(FOREIGN_PAGE), 403)
        name, pw = (
            f.get("user", [""])[0].strip(),
            f.get("password", [""])[0],
        )
        password_hash = web_state.password_hash(
            name
        )  # before the check: see Login
        try:
            role = login_guard.verify(name, pw, self.clock())
        except login_guard.MustWait as e:
            return self._send(login_page(str(e)), 429)
        except login_guard.WrongPassword:
            return self._send(
                login_page(
                    "账号或密码错误。如浏览器自动填入了旧密码，请清空后重新输入。"
                ),
                401,
            )  # 浏览器会自动填已存的旧密码，网页关不掉（MDN），只能提示（真机 11-02）
        why = auth.check_access(name, first=True)
        if why:
            return self._send(login_page(why), 403)
        tok = web_state.start_session(
            web_state.Login(name, role, password_hash, self.clock())
        )
        try:
            body = main_page((name, role))
        except DbError as e:
            body = db_down_page((name, role), str(e))
        return self._send(
            body,
            headers={
                "Set-Cookie": f"s={tok}; HttpOnly; Path=/; Max-Age={web_state.KEEP_LOGIN_SECONDS}; SameSite=Strict"
            },
        )
