from __future__ import annotations

if __name__ == "__main__":
    # python -m spm_report.web: run the package's own copy of this module, so
    # the web_*.py parts and this file are one module and not two.
    from spm_report.web import main as _main

    _main()
    raise SystemExit

import argparse  # noqa: F401, V104
import dataclasses  # noqa: F401, V104
import datetime
import email.policy  # noqa: F401, V104
import html  # noqa: F401, V104
import json  # noqa: F401, V104
import os
import re  # noqa: F401, V104
import secrets  # noqa: F401, V104
import subprocess  # noqa: F401, V104
import sys  # noqa: F401, V104
import threading  # noqa: F401, V104
import urllib.parse
import urllib.request  # noqa: F401, V104
import webbrowser  # noqa: F401, V104
from email.parser import BytesParser  # noqa: F401, V104
from http import cookies  # noqa: F401, V104
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: F401, V104
from pathlib import Path  # noqa: F401, V104
from typing import Any, Callable, Dict, NamedTuple

from spm_report import auth, output, quick, ui_settings  # noqa: F401, V104
from spm_report._version import __version__  # noqa: F401, V104
from spm_report.config import (
    ROOT,  # noqa: F401, V104
    load_report,
    load_settings,  # noqa: F401, V104
    save_db_settings,  # noqa: F401, V104
    server_string,  # noqa: F401, V104
)
from spm_report.imask_js import IMASK_JS  # noqa: F401, V104
from spm_report.quick import parse_day  # noqa: F401, V104
from spm_report.render_report import (
    _GEOM,  # noqa: F401, V104
    BOX_H,  # noqa: F401, V104
    BOX_W,  # noqa: F401, V104
    COLS,  # noqa: F401, V104
    DEFAULT_ITEMS,  # noqa: F401, V104
    END_LINES,  # noqa: F401, V104
    ITEMS,  # noqa: F401, V104
    PAGE_WARN,  # noqa: F401, V104
    TRIAL_MARK,  # noqa: F401, V104
    WARN,  # noqa: F401, V104
    WIDTHS,  # noqa: F401, V104
    _line_tw,  # noqa: F401, V104
    build_report,  # noqa: F401, V104
    estimate_report_pages,  # noqa: F401, V104
    info_lines,  # noqa: F401, V104
    info_text,  # noqa: F401, V104
    limit_lines,  # noqa: F401, V104
    paginate_device,  # noqa: F401, V104
    row_heights,  # noqa: F401, V104
    table_rows,  # noqa: F401, V104
    th_of,  # noqa: F401, V104
    title_lines,  # noqa: F401, V104
    wrap_text,  # noqa: F401, V104
)
from spm_report.render_word import (
    PICTURE_EXTS,  # noqa: F401, V104
    save_picture,  # noqa: F401, V104
    upright_picture,
)
from spm_report.sortable_js import SORTABLE_JS  # noqa: F401, V104
from spm_report.sources import make_source  # noqa: F401, V104
from spm_report.sources.sql import DbError  # noqa: F401, V104
from spm_report.web_admin import (
    BAD_NAME,  # noqa: F401, V104
    DB_TESTED,  # noqa: F401, V104
    _bad_name,  # noqa: F401, V104
    _db_values,  # noqa: F401, V104
    _notes,  # noqa: F401, V104
    _topbar,  # noqa: F401, V104
    admin_page,
    db_page,
    pictures_page,
)
from spm_report.web_css import (
    CSS,  # noqa: F401, V104
    QUICK_CSS,  # noqa: F401, V104
)
from spm_report.web_dbchoice import (  # noqa: V104
    FALLBACK_TECH,  # noqa: F401, V104
    SHOWABLE,  # noqa: F401, V104
    _db_section,  # noqa: F401, V104
    _echoes_group,  # noqa: F401, V104
    _has_machine,  # noqa: F401, V104
    choose_db,  # noqa: F401, V104
    has_data,  # noqa: F401, V104
    measurement_catalog,  # noqa: F401, V104
    measurement_items,  # noqa: F401, V104
    operator_db,
    picture_of,
    stored_readings,  # noqa: F401, V104
    technique_names,  # noqa: F401, V104
)
from spm_report.web_form import (
    ACCEPT,  # noqa: F401, V104
    Thresholds,  # noqa: F401, V104
    estimate_text,  # noqa: F401, V104
    form_thresholds,  # noqa: F401, V104
    in_period,  # noqa: F401, V104
    parse_clock,  # noqa: F401, V104
    period_limits,  # noqa: F401, V104
    save_admin_settings,  # noqa: F401, V104
    selection,  # noqa: F401, V104
    show_day,  # noqa: F401, V104
)
from spm_report.web_handler import (
    _back_to_get,  # noqa: F401, V104
)
from spm_report.web_login import (
    _db_down_page,  # noqa: F401, V104
    _machine,  # noqa: F401, V104
    forgot_page,
    login_page,
    page,
    setup_page,
)
from spm_report.web_logo import (
    LOGO_B64,  # noqa: F401, V104
)
from spm_report.web_main_page import (
    main_page,
)
from spm_report.web_main_script import (
    main_script,  # noqa: F401, V104
)
from spm_report.web_post_admin import (
    PostAdminMixin,
)
from spm_report.web_post_login import (
    PostLoginMixin,
)
from spm_report.web_post_report import (
    PostReportMixin,
)
from spm_report.web_preview import (
    _COL_X,  # noqa: F401, V104
    END_TOP,  # noqa: F401, V104
    WARN_HTML,  # noqa: F401, V104
    _at,  # noqa: F401, V104
    _end_lines,  # noqa: F401, V104
    _picture_box,  # noqa: F401, V104
    preview_data,  # noqa: F401, V104
)
from spm_report.web_quick_js import (
    QUICK_JS,  # noqa: F401, V104
)
from spm_report.web_report import (
    _startfile,  # noqa: F401, V104
    made_file,
    made_key,  # noqa: F401, V104
    make_report,  # noqa: F401, V104
    open_file,  # noqa: F401, V104
    print_file,  # noqa: F401, V104
)
from spm_report.web_server import (  # noqa: V104
    LAUNCHER_NAME,  # noqa: F401, V104
    PING,
    PORT_FILE,  # noqa: F401, V104
    NoLicense,  # noqa: F401, V104
    _safe_console,  # noqa: F401, V104
    launcher_dirs,  # noqa: F401, V104
    main,  # noqa: F401, V104
    running_url,  # noqa: F401, V104
    serve,  # noqa: F401, V104
    write_launcher,  # noqa: F401, V104
)

SESSIONS = {}
SUDO = {}
SUDO_SECONDS = 2 * 3600
KEEP_LOGIN_SECONDS = 30 * 24 * 3600
TRIAL_CHOICES = (3, 7)


def _is_trial(user) -> bool:
    return (
        bool(user)
        and auth.trial_left(auth.load()["users"].get(user[0], {})) is not None
    )


STATE: Dict[str, Any] = {"source": None, "settings": None}
PREVIEW_MAX_PAGES = 30


class Handler(PostLoginMixin, PostReportMixin, PostAdminMixin):
    activity: Any = None
    open_after = True
    print_after = True
    # where desktop.log goes; None = the desktop window's folder
    log_folder = None

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.guard(self._do_GET)

    def _do_GET(self):
        u = urllib.parse.urlparse(self.path)
        user = self._user()
        if u.path == "/ping":
            return self._send(PING)
        if u.path == "/logout":
            SESSIONS.pop(self._tok(), None)
            SUDO.pop(self._tok(), None)
            return self._send(
                login_page(), headers={"Set-Cookie": "s=; Max-Age=0; Path=/"}
            )
        if auth.needs_setup():
            return self._send(setup_page())
        if u.path == "/forgot":
            return self._send(forgot_page())
        if not user:
            return self._send(login_page())
        if u.path == "/download":
            name = os.path.basename(
                urllib.parse.parse_qs(u.query).get("f", [""])[0]
            )
            path = made_file(name)
            if not path:
                return self._send(page("找不到文件"), 404)
            data = path.read_bytes()
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "application/pdf"
                if name.lower().endswith(".pdf")
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + urllib.parse.quote(path.name),
            )
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/pictures":
            if user[1] != "admin":
                return self._send(
                    page("仅管理员可更换测点图。<a href=/>返回</a>"), 403
                )
            return self._send(pictures_page(user))
        if u.path == "/picture":
            qs = urllib.parse.parse_qs(u.query)
            no = qs.get("m", [""])[0]
            db = (
                qs.get("db", [""])[0]
                if user[1] == "admin"
                else operator_db()[0]
            )
            pic = (
                picture_of(STATE["source"], load_report().picture_dir, no, db)
                if db or user[1] == "admin"
                else None
            )
            if not pic:
                return self._send(page("没有这张图"), 404)
            kind = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".bmp": "image/bmp",
                ".gif": "image/gif",
            }.get(pic.suffix.lower(), "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(upright_picture(pic) or pic.read_bytes())
            return
        if u.path == "/db":
            if user[1] != "admin":
                return self._send(
                    page("仅管理员可修改数据库连接。<a href=/>返回</a>"), 403
                )
            return self._send(db_page(user))
        if u.path == "/admin":
            if user[1] != "admin":
                return self._send(
                    page("仅管理员可管理账号。<a href=/>返回</a>"), 403
                )
            q = urllib.parse.parse_qs(u.query)
            return self._send(
                admin_page(
                    user,
                    edit=q.get("edit", [""])[0],
                    sudo=self._sudo(),
                    ask="del" in q,
                )
            )
        if u.path == "/demo":
            from spm_report.demo import build_demo

            now = datetime.datetime.now()  # noqa: TID251
            name = f"演示报告_测试文字行_{now.strftime('%Y%m%d-%H%M%S')}.docx"
            build_demo(STATE["settings"].output_dir / name, now)
            self.send_response(302)
            self.send_header(
                "Location", "/download?f=" + urllib.parse.quote(name)
            )
            self.end_headers()
            return
        return self._send(main_page(user))

    def do_POST(self):
        self.guard(self._do_POST)

    def _do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            f = self._form()
        except UnicodeDecodeError:
            return self._send(
                page("提交的内容无法识别，请刷新页面后重试。"), 400
            )
        if u.path == "/setup":
            return self._post_setup(f)
        if u.path == "/forgot":
            return self._post_forgot(f)
        if u.path == "/login":
            return self._post_login(f)
        user = self._user()
        if not user:
            return self._send(login_page("请先登录"), 401)
        f.pop("db_problem", None)
        if user[1] != "admin":
            f = {
                k: v
                for k, v in f.items()
                if k not in ("title", "decimals", "th_all", "th_for")
                and not k.startswith("th|")
            }
            db, why = operator_db()
            f["db"] = [db]
            if why:
                f["db_problem"] = [why]
            if u.path.startswith("/pictures"):
                return self._send(
                    page("仅管理员可更换测点图。<a href=/>返回</a>"), 403
                )
        route = POST_ROUTES.get(u.path) or (
            ADMIN_ROUTE if u.path.startswith("/admin/") else None
        )
        if route is None:
            return self._send(page("没有这个页面"), 404)
        return route.send(self, u, f, user)


class PostRoute(NamedTuple):
    send: Callable[[Handler, Any, dict, Any], Any]  # (handler, url, form, user)
    replies_in_json: bool  # the page's own script reads the reply as JSON, so an unplanned error must answer in JSON


# Every route that needs a signed-in user. Whether it replies in JSON is kept here, with the route.
POST_ROUTES = {
    "/devices": PostRoute(lambda h, u, f, user: h._post_devices(f, user), True),
    "/estimate": PostRoute(
        lambda h, u, f, user: h._post_preview(u, f, user), True
    ),
    "/preview": PostRoute(
        lambda h, u, f, user: h._post_preview(u, f, user), True
    ),
    "/generate": PostRoute(
        lambda h, u, f, user: h._post_generate(f, user), False
    ),
    "/quick/save": PostRoute(lambda h, u, f, user: h._post_quick_save(f), True),
    "/quick/print": PostRoute(
        lambda h, u, f, user: h._post_quick_print(f, user), True
    ),
    "/print": PostRoute(lambda h, u, f, user: h._post_print(f, user), True),
    "/pickdir": PostRoute(lambda h, u, f, user: h._post_pickdir(f), True),
    "/open": PostRoute(lambda h, u, f, user: h._post_open(f), True),
    "/pictures/upload": PostRoute(  # answers in JSON only when the script sends X-Inline
        lambda h, u, f, user: h._post_picture_upload(f, user), False
    ),
    "/db/test": PostRoute(lambda h, u, f, user: h._post_db(u, f, user), False),
    "/db/save": PostRoute(lambda h, u, f, user: h._post_db(u, f, user), False),
}
ADMIN_ROUTE = PostRoute(lambda h, u, f, user: h._post_admin(u, f, user), False)
