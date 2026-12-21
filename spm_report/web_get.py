"""GET routes: one method per path in web_routes.GET_ROUTES."""

from __future__ import annotations

import os
import urllib.parse

from spm_report import config, web_state
from spm_report.picture_read import PictureUnreadable, picture_for_report
from spm_report.roles import is_admin
from spm_report.web_admin import AdminDialog, admin_page, db_page, pictures_page
from spm_report.web_dbchoice import operator_db, picture_of
from spm_report.web_handler import HandlerBase
from spm_report.web_login import forgot_page, login_page, page
from spm_report.web_main_page import main_page
from spm_report.web_report import made_file, make_demo
from spm_report.web_server import PING

PICTURE_KINDS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
}
WORD_KIND = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


class GetMixin(HandlerBase):
    def _get_ping(self, u, user):
        return self._send(PING)

    def _get_logout(self, u, user):
        token = self._tok()
        web_state.SESSIONS.pop(token, None)
        web_state.SUDO.pop(token, None)
        return self._send(
            login_page(), headers={"Set-Cookie": "s=; Max-Age=0; Path=/"}
        )

    def _get_forgot(self, u, user):
        return self._send(forgot_page())

    def _get_download(self, u, user):
        name = os.path.basename(
            urllib.parse.parse_qs(u.query).get("f", [""])[0]
        )
        path = made_file(name, user)
        if not path:
            return self._send(page("找不到文件"), 404)
        data = path.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/pdf" if name.lower().endswith(".pdf") else WORD_KIND,
        )
        self.send_header(
            "Content-Disposition",
            "attachment; filename*=UTF-8''" + urllib.parse.quote(path.name),
        )
        self.end_headers()
        self.wfile.write(data)

    def _get_pictures(self, u, user):
        return self._send(pictures_page(user))

    def _get_picture(self, u, user):
        qs = urllib.parse.parse_qs(u.query)
        no = qs.get("m", [""])[0]
        db = qs.get("db", [""])[0] if is_admin(user) else operator_db()[0]
        pic = (
            picture_of(
                web_state.STATE["source"],
                config.load_report().picture_dir,
                no,
                db,
            )
            if db or is_admin(user)
            else None
        )
        if not pic:
            return self._send(page("没有这张图"), 404)
        try:
            got = picture_for_report(pic)
        except PictureUnreadable:
            return self._send(page("没有这张图"), 404)
        self.send_response(200)
        self.send_header("Content-Type", got.media_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(got.data)

    def _get_db(self, u, user):
        return self._send(db_page(user))

    def _get_admin(self, u, user):
        q = urllib.parse.parse_qs(u.query)
        return self._send(
            admin_page(
                user,
                sudo=self._sudo(),
                dialog=AdminDialog(edit=q.get("edit", [""])[0], ask="del" in q),
            )
        )

    def _get_demo(self, u, user):
        self.send_response(302)
        self.send_header(
            "Location",
            "/download?f=" + urllib.parse.quote(make_demo(user, self.clock())),
        )
        self.end_headers()

    def _get_main(self, u, user):
        return self._send(main_page(user))
