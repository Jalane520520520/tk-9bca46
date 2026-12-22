"""One table: which handler answers a path and who may ask (S-21)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Access(Enum):
    ALWAYS = "always"  # before the set-up and login checks
    SIGNED_OUT = "signed_out"  # after the set-up check, no login needed
    USER = "user"  # any signed-in account
    ADMIN = "admin"  # Admin only; an Operator gets `denied` with a 403


FORM_BYTES = 1024 * 1024  # the largest form, a page's own fields, is a few KB
PICTURE_LIMIT = 15 * 1024 * 1024  # the largest picture an Admin may upload
PICTURE_TOO_BIG = f"图片超过 {PICTURE_LIMIT // (1024 * 1024)} MB，请压缩后重试"
UNREADABLE = "提交的内容无法识别，请刷新页面后重试。"
TOO_BIG = "提交的内容太大，请刷新页面后重试。"


@dataclass(frozen=True)
class Route:
    handler: str
    access: Access = Access.USER
    denied: str = ""
    json: bool = False  # the page's script reads the reply as JSON
    max_bytes: int = FORM_BYTES  # a larger body is refused before it is read
    too_big: str = TOO_BIG  # what the refusal says


NO_PICTURE_RIGHT = "仅管理员可更换测点图。<a href=/>返回</a>"
NO_DB_RIGHT = "仅管理员可修改数据库连接。<a href=/>返回</a>"
NO_ACCOUNT_RIGHT = "仅管理员可管理账号。<a href=/>返回</a>"

MAIN_PAGE = Route("_get_main")
GET_ROUTES = {
    "/ping": Route("_get_ping", Access.ALWAYS),
    "/logout": Route("_get_logout", Access.ALWAYS),
    "/forgot": Route("_get_forgot", Access.SIGNED_OUT),
    "/download": Route("_get_download"),
    "/pictures": Route("_get_pictures", Access.ADMIN, NO_PICTURE_RIGHT),
    "/picture": Route("_get_picture"),
    "/db": Route("_get_db", Access.ADMIN, NO_DB_RIGHT),
    "/admin": Route("_get_admin", Access.ADMIN, NO_ACCOUNT_RIGHT),
    "/demo": Route("_get_demo"),
}

NOT_FOUND = Route("_post_not_found")
POST_ROUTES = {
    "/setup": Route("_post_setup", Access.ALWAYS),
    "/forgot": Route("_post_forgot", Access.ALWAYS),
    "/login": Route("_post_login", Access.ALWAYS),
    "/devices": Route("_post_devices", json=True),
    "/estimate": Route("_post_preview", json=True),
    "/preview": Route("_post_preview", json=True),
    "/generate": Route("_post_generate"),
    "/quick/save": Route("_post_quick_save", json=True),
    "/quick/print": Route("_post_quick_print", json=True),
    "/print": Route("_post_print", json=True),
    "/pickdir": Route("_post_pickdir", json=True),
    "/open": Route("_post_open", json=True),
    "/pictures/upload": Route(
        "_post_picture_upload",
        Access.ADMIN,
        NO_PICTURE_RIGHT,
        max_bytes=PICTURE_LIMIT + FORM_BYTES,  # the picture and its form
        too_big=PICTURE_TOO_BIG,
    ),
    "/db/test": Route("_post_db", Access.ADMIN, NO_DB_RIGHT),
    "/db/save": Route("_post_db", Access.ADMIN, NO_DB_RIGHT),
}
POST_PREFIXES = {
    "/admin/": Route("_post_admin", Access.ADMIN, NO_ACCOUNT_RIGHT),
}
# The routes whose failure must answer in JSON, not in a page.
JSON_ROUTES = frozenset(p for p, r in POST_ROUTES.items() if r.json)


def post_route(path: str) -> Route:
    if path in POST_ROUTES:
        return POST_ROUTES[path]
    for prefix, route in POST_PREFIXES.items():
        if path.startswith(prefix):
            return route
    return NOT_FOUND


def operator_form(f, db: str, why: str) -> dict:
    """An Operator's form: the Admin's settings dropped, the chosen database fixed."""
    kept = {
        k: v
        for k, v in f.items()
        if k not in ("title", "decimals", "th_all", "th_for")
        and not k.startswith("th|")
    }
    kept["db"] = [db]
    if why:
        kept["db_problem"] = [why]
    return kept
