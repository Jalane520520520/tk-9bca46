"""POST routes: picture upload, database test and save, account pages."""

from __future__ import annotations

import dataclasses
import datetime
import functools
import os

from spm_report import auth, config, login_guard, password_rule, web_state
from spm_report.config import (
    server_string,
)
from spm_report.faultlog import logger
from spm_report.picture_read import (
    PictureUnreadable,
    check_picture,
)
from spm_report.render_word import (
    PICTURE_EXTS,
    save_picture,
)
from spm_report.roles import OPERATOR
from spm_report.sources import check_connection, make_source
from spm_report.web_admin import (
    BAD_NAME,
    DB_TESTED,
    AdminDialog,
    admin_page,
    bad_name,
    db_page,
    db_values,
)
from spm_report.web_dbchoice import (
    SHOWABLE,
    machine_db,
)
from spm_report.web_handler import HandlerBase
from spm_report.web_login import (
    page,
)
from spm_report.web_routes import PICTURE_LIMIT, PICTURE_TOO_BIG


def _first(f, k):
    return f.get(k, [""])[0]


class PostAdminMixin(HandlerBase):
    def _admin_done(
        self, user, msg: str = "", error: str = "", edit: str = "", values=None
    ):
        dialog = AdminDialog(edit=edit, values=values)
        return self._send(
            admin_page(user, msg, error, sudo=True, dialog=dialog)
        )

    def _post_picture_upload(self, u, f, user):
        no = f.get("machine", [""])[0]
        fname, data = self.files.get("picture", ("", b""))
        ext = os.path.splitext(fname)[1].lower()
        db = machine_db(web_state.STATE["source"], no, f.get("db", [""])[0])
        if db is None:
            return self._pic_reply(user, error="未找到该设备")
        if ext not in PICTURE_EXTS or not data:
            return self._pic_reply(
                user, error="请选择图片文件（PNG、JPG、BMP、GIF、TIF）"
            )
        try:
            from docx.image.image import Image as DocxImage

            DocxImage.from_blob(data)
        except Exception:  # an uploaded file can be broken any way
            logger.exception("picture_upload_unreadable")
            return self._pic_reply(user, error="该文件不是有效的图片")
        if len(data) > PICTURE_LIMIT:
            return self._pic_reply(user, error=PICTURE_TOO_BIG)
        try:
            check_picture(data)
        except PictureUnreadable:
            return self._pic_reply(user, error="该图片已损坏，请重新选择")
        folder = config.load_report().picture_dir
        save_picture(
            folder, db, no, ext, data
        )  # 存进设备所在的库：报告按那个库找图
        return self._pic_reply(
            user, msg=f"{no} 的测点图已保存", show=ext in SHOWABLE
        )

    def _post_db(self, u, f, user):
        tested = DB_TESTED.get(self._tok())
        vals = db_values(
            f,
            keep_password=tested.get("密码", "")
            if u.path == "/db/save" and tested
            else web_state.STATE["settings"].password,
        )
        if not vals["主机"]:
            return self._send(
                db_page(user, vals, error="请输入服务器名称或 IP 地址")
            )
        if u.path == "/db/test":
            trial = dataclasses.replace(
                web_state.STATE["settings"],
                source="sql",
                mode=vals["模式"],
                host=vals["主机"],
                port=vals["端口"],
                auth=vals["登录方式"],
                user=vals["账号"],
                password=vals["密码"],
                databases=[],
                server=server_string(vals["模式"], vals["主机"], vals["端口"]),
            )
            try:
                found = check_connection(trial)
            except RuntimeError as e:
                DB_TESTED.pop(self._tok(), None)
                return self._send(db_page(user, vals, error=str(e)))
            DB_TESTED[self._tok()] = dict(vals, 数据库=", ".join(found))
            return self._send(
                db_page(
                    user,
                    vals,
                    msg=f"连接成功，{len(found)} 个库",
                    found=found,
                )
            )
        done_vals = DB_TESTED.get(self._tok())
        if not done_vals or {k: done_vals[k] for k in vals} != vals:
            return self._send(
                db_page(
                    user,
                    vals,
                    error="请先测试连接，连接成功后方可保存。修改设置后需重新测试。",
                ),
                409,
            )
        config.save_db_settings(done_vals)
        DB_TESTED.pop(self._tok(), None)
        web_state.STATE["settings"] = config.load_settings()
        web_state.STATE["source"] = make_source(web_state.STATE["settings"])
        return self._send(
            db_page(user, msg="已保存。生成报告将使用此数据库连接。")
        )

    def _open_account_changes(self, user, pw: str) -> None:
        """The Admin's own password opens account changes for a while. Raises
        MustWait or WrongPassword."""
        login_guard.verify(user[0], pw, self.clock())
        web_state.SUDO[self._tok()] = self.clock() + datetime.timedelta(
            seconds=web_state.SUDO_SECONDS
        )

    def _password_dialog(self, u, f, user, why: str):
        """The Admin's password is asked again, with what they were changing kept."""
        one = functools.partial(_first, f)
        fields = {
            k: one(k)
            for k in ("name", "newname", "new", "password", "trial")
            if k in f
        }
        dialog = AdminDialog(
            "+" if u.path == "/admin/adduser" else one("name"),
            u.path == "/admin/delete",
            (u.path, fields),
            why,
            fields,
        )
        return self._send(admin_page(user, dialog=dialog), 403)

    def _post_admin(self, u, f, user):
        try:
            return self._admin_change(u, f, user)
        except password_rule.WeakPassword as e:  # the form again, as typed
            one = functools.partial(_first, f)
            adding = u.path == "/admin/adduser"
            return self._admin_done(
                user,
                error=str(e),
                edit="+" if adding else one("name").strip(),
                values={k: one(k) for k in ("name", "newname", "trial")},
            )

    def _admin_change(self, u, f, user):
        one = functools.partial(_first, f)
        if u.path not in ("/admin/save", "/admin/delete", "/admin/adduser"):
            return self._send(page("页面不存在"), 404)
        if not self._sudo():
            if not one("confirm_pw"):  # the dialog opens empty
                return self._password_dialog(u, f, user, "")
            try:
                self._open_account_changes(user, one("confirm_pw"))
            except (login_guard.MustWait, login_guard.WrongPassword) as e:
                return self._password_dialog(u, f, user, str(e))
        done = functools.partial(self._admin_done, user)
        users = auth.load()["users"]
        if u.path == "/admin/save":
            name, newname, new = (
                one("name").strip(),
                one("newname").strip(),
                one("new"),
            )
            if name not in users:
                return done(error="账号不存在")
            if name == user[0]:
                newname = ""
            if new:
                password_rule.check(new)  # WeakPassword: see _post_admin
            if newname and bad_name(newname):
                return done(edit=name, error=BAD_NAME)
            if newname and newname != name and newname in users:
                return done(edit=name, error="该账号已存在")
            changed = []
            if new:
                auth.set_password(name, new)
                if name == user[0]:
                    web_state.keep_session(self._tok())
                changed.append("密码")
            if newname and newname != name:
                auth.rename(name, newname)
                login_guard.forget(name)
                login_guard.forget(newname)
                changed.append(f"账号名改成 {newname}")
                name = newname
            return done(
                msg=f"{name}：{'、'.join(changed)}已保存"
                if changed
                else "没有改动"
            )
        if u.path == "/admin/delete":
            name = one("name").strip()
            if name not in users or name == user[0]:
                return done(error="无法删除该账号")
            auth.delete(name)
            login_guard.forget(name)
            return done(msg=f"已删除 {name}")
        if u.path == "/admin/adduser":
            name, pw = one("name").strip(), one("password")
            if not name:
                return done(edit="+", error="请输入账号")
            password_rule.check(pw)
            if bad_name(name):
                return done(edit="+", error=BAD_NAME)
            if name in users:
                return done(edit="+", error="该账号已存在")
            login_guard.forget(name)  # guesses made before it was an account
            days = one("trial")
            if days.isdigit() and int(days) in web_state.TRIAL_CHOICES:
                auth.add_trial(name, pw, int(days))
                return done(
                    msg=f"已添加试用账号 {name}（有效期 {days} 天，自首次登录起计算）"
                )
            auth.set_password(name, pw, role=OPERATOR)
            return done(msg=f"已添加操作员 {name}")
        return self._send(page("页面不存在"), 404)
