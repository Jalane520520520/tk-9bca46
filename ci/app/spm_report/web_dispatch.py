"""Answering a request from the route table in web_routes."""

from __future__ import annotations

import urllib.parse

from spm_report import auth
from spm_report.roles import is_admin
from spm_report.web_dbchoice import operator_db
from spm_report.web_handler import HandlerBase
from spm_report.web_login import login_page, page, setup_page
from spm_report.web_routes import (
    GET_ROUTES,
    MAIN_PAGE,
    PICTURE_BYTES,
    Access,
    Route,
    operator_form,
    post_route,
)


class RouteMixin(HandlerBase):
    def _admits_get(self, route: Route, user) -> bool:
        """True when the request may go on; otherwise the reply is already sent."""
        if route.access is Access.ALWAYS:
            return True
        if auth.needs_setup():
            self._send(setup_page())
            return False
        if route.access is Access.SIGNED_OUT:
            return True
        return self._admits(route, user)

    def _admits_body(self, route: Route) -> bool:
        """A body over the route's size, or with no number for its length, is refused
        before any of it is read, login or not; the connection is then closed."""
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = -1
        if 0 <= size <= route.max_bytes:
            return True
        self.close_connection = True
        if size < 0:
            why, status = "提交的内容无法识别，请刷新页面后重试。", 400
        elif route.max_bytes == PICTURE_BYTES:
            why, status = "图片超过 15 MB，请压缩后重试", 413
        else:
            why, status = "提交的内容太大，请刷新页面后重试。", 413
        if self.headers.get("X-Inline"):
            self._json({"ok": False, "text": why})
        else:
            self._send(page(why), status)
        return False

    def _admits(self, route: Route, user, login=("", 200)) -> bool:
        """`login` is the (note, status) of the login page shown to nobody."""
        if not user:
            self._send(login_page(login[0]), login[1])
            return False
        if route.access is Access.ADMIN and not is_admin(user):
            self._send(page(route.denied), 403)
            return False
        return True

    def _do_GET(self):
        u = urllib.parse.urlparse(self.path)
        user = self._user()
        route = GET_ROUTES.get(u.path, MAIN_PAGE)
        if not self._admits_get(route, user):
            return None
        return getattr(self, route.handler)(u, user)

    def _do_POST(self):
        u = urllib.parse.urlparse(self.path)
        route = post_route(u.path)
        if not self._admits_body(route):
            return None
        try:
            f = self._form()
        except UnicodeDecodeError:
            return self._send(
                page("提交的内容无法识别，请刷新页面后重试。"), 400
            )
        if route.access is Access.ALWAYS:
            return getattr(self, route.handler)(u, f, None)
        user = self._user()
        if not self._admits(route, user, ("请先登录", 401)):
            return None
        f.pop("db_problem", None)
        if not is_admin(user):
            f = operator_form(f, *operator_db())
        return getattr(self, route.handler)(u, f, user)

    def _post_not_found(self, u, f, user):
        return self._send(page("没有这个页面"), 404)
