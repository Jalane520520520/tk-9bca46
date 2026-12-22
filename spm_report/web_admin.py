"""The account, picture and database pages."""

from __future__ import annotations

import dataclasses
import html
import urllib.parse
from typing import Any, List, Optional

from spm_report import auth, config, login_guard, web_state
from spm_report.password_rule import MIN_LENGTH
from spm_report.render_word import (
    find_picture,
)
from spm_report.roles import ADMIN
from spm_report.web_form import (
    ACCEPT,
)
from spm_report.web_login import (
    page,
)
from spm_report.web_password_js import checklist

BAD_NAME = "账号名不超过 30 个字符，且不能换行"


def bad_name(name: str) -> bool:
    return len(name) > 30 or any(ord(c) < 32 for c in name)


def _topbar(user, title):
    return (
        f"<div class=top><a href=/>‹ 返回出报告</a><b>{title}</b>"
        f"<span>{html.escape(user[0])} · <a href=/logout>退出</a></span></div>"
    )


def _notes(msg, error):
    return (f"<p class='note ok'>{html.escape(msg)}</p>" if msg else "") + (
        f"<p class='note err'>{html.escape(error)}</p>" if error else ""
    )


def pictures_page(user, msg: str = "", error: str = "") -> bytes:
    src = web_state.STATE["source"]
    dbs = src.list_databases()
    db = dbs[0] if dbs else ""
    folder = config.load_report().picture_dir
    rows = ""
    for m in src.list_machines(db) if db else []:
        has = "已有图片 ✓" if find_picture(folder, m.no, db) else "还没有图片"
        rows += (
            f"<div class=row><div class=av>图</div><div class=n><b>{html.escape(m.no)}　{html.escape(m.name)}</b>"
            f"<span class=muted>{has}</span></div>"
            f"<form method=post action=/pictures/upload enctype=multipart/form-data style='margin-left:auto'>"
            f"<input type=hidden name=machine value='{html.escape(m.no)}'><input type=hidden name=db value='{html.escape(db)}'>"
            f"<input type=file name=picture accept='{ACCEPT}'> <button>上传</button></form></div>"
        )
    return page(
        f"""{_topbar(user, "测点图")}<div class=wrap>{_notes(msg, error)}
<h2>每台设备一张测点图</h2><div class=card>{rows}</div>
<p class='note muted'>选择本机图片（PNG、JPG、BMP、GIF、TIF）。图片显示在报告中设备名称下方的固定图框（8 × 5 cm）内，自动缩放。重新上传将替换原图。</p></div>""",
        "测点图",
    )


@dataclasses.dataclass(frozen=True)
class AdminDialog:
    """The account being edited on the page and what its dialog shows."""

    edit: str = ""  # the account name, "+" for a new one, "" for none
    ask: bool = False  # ask before deleting it
    pending: Any = None  # (path, fields) waiting for the Admin's password
    dialog_error: str = ""
    values: Optional[dict] = None  # what was typed, shown again


def _selected(values: dict, days: int) -> str:
    return " selected" if values.get("trial") == str(days) else ""


def _password_dialog(pending, dialog_error: str) -> str:
    """The Admin's password asked again, over the account page."""
    esc = html.escape
    path, fields = pending
    who = esc(fields.get("name", ""))
    what = {
        "/admin/adduser": f"要添加操作员“{who}”",
        "/admin/delete": f"要删除“{who}”的账号",
    }.get(path, f"要改“{who}”的账号")
    hidden = "".join(
        f"<input type=hidden name='{esc(k)}' value='{esc(v)}'>"
        for k, v in fields.items()
    )
    derr = f"<p class=err>{esc(dialog_error)}</p>" if dialog_error else ""
    # Too many wrong passwords: the wait is the one line, as on the login page.
    waits = dialog_error == login_guard.LOCKED_MESSAGE
    return (
        f"<div class=ovl><form class=dlg method=post action='{esc(path)}'><b>身份验证</b>"
        f"{'' if waits else f'<p>{what}，请输入您的密码。</p>'}{derr}{hidden}"
        f"<input type=password name=confirm_pw placeholder=你的密码 autocomplete=current-password autofocus>"
        f"<div class=bt><a class=b href=/admin>取消</a><button class=go>确认</button></div></form></div>"
    )


def admin_page(
    user,
    msg: str = "",
    error: str = "",
    sudo: bool = False,
    dialog: Optional[AdminDialog] = None,
) -> bytes:
    d = dialog or AdminDialog()
    edit, ask, pending, dialog_error = d.edit, d.ask, d.pending, d.dialog_error
    users = auth.load()["users"]
    esc = html.escape
    values = d.values or {}
    rows = ""
    for n, u in users.items():
        me = n == user[0]
        role = ("管理员" if u.get("role") == ADMIN else "操作员") + (
            " · 我" if me else ""
        )
        left = auth.trial_left(u)
        if left is not None:
            role += (
                f" · 试用 {u['trial_days']} 天，尚未登录"
                if not u.get("first_login")
                else " · 试用期已结束"
                if left.total_seconds() <= 0
                else f" · 试用剩 {left.days} 天 {left.seconds // 3600} 小时"
            )
        link = f"/admin?edit={urllib.parse.quote(n)}"
        if edit == n and ask and not me:
            rows += (
                f"<div class='ar ed'><form method=post action=/admin/delete><input type=hidden name=name value='{esc(n)}'>"
                f"<span class=q>确定删除“{esc(n)}”？删除后该账号将无法登录。</span>"
                f"<a class=b href='{link}'>取消</a><button class=del>删除</button></form></div>"
            )
        elif edit == n:
            name_box = (
                f"<b>{esc(n)}</b>"
                if me
                else f"<input type=text name=newname value='{esc(values.get('newname') or n)}' title=账号名>"
            )
            drop = "" if me else f"<a class=del href='{link}&del=1'>删除</a>"
            rows += (
                f"<div class='ar ed'><form method=post action=/admin/save><input type=hidden name=name value='{esc(n)}'>"
                f"{name_box}<input type=password name=new placeholder='新密码（留空则不修改）' autocomplete=new-password{'' if pending else ' autofocus'}>"
                f"{drop}<a class=b href=/admin>取消</a><button class=go>保存</button></form>"
                f"{checklist('new', can_be_empty=True)}</div>"
            )
        else:
            rows += (
                f"<div class=ar><b>{esc(n)}</b><span class=role>{role}</span>"
                f"<span class=act><a href='{link}'>管理</a></span></div>"
            )
    if edit == "+":
        rows += (
            f"<div class='ar ed'><form method=post action=/admin/adduser>"
            f"<input type=text name=name placeholder=账号 value='{esc(values.get('name', ''))}'{'' if pending else ' autofocus'}>"
            f"<input type=password name=password placeholder='密码（至少 {MIN_LENGTH} 位）' autocomplete=new-password>"
            f"<select name=trial title=账号类型><option value=''>正式</option>"
            f"{''.join(f'<option value={d}{_selected(values, d)}>试用 {d} 天</option>' for d in web_state.TRIAL_CHOICES)}</select>"
            f"<a class=b href=/admin>取消</a><button class=go>添加</button></form>"
            f"{checklist('password')}</div>"
        )
    else:
        rows += "<div class='ar new'><span class=act><a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div>"
    dialog_html = _password_dialog(pending, dialog_error) if pending else ""
    badge = (
        "<div class=badge>身份已验证 · 2 小时内无需重复验证</div>"
        if sudo
        else ""
    )
    return page(
        f"""{_topbar(user, "账号管理")}<div class='wrap acc'>{_notes(msg, error)}
<h2>账号</h2>{badge}<div class=card>{rows}</div>
<p class='note muted'>管理员：生成报告、修改设置、管理账号。操作员：仅可生成报告。</p></div>{dialog_html}""",
        "账号管理",
    )


DB_TESTED = {}


def db_values(f, keep_password: str = "") -> dict:
    def one(k):
        return f.get(k, [""])[0].strip()

    mode = "远端" if one("mode") == "远端" else "本机"
    host = one("host")
    return {
        "模式": mode,
        "主机": host,
        "端口": (one("port") or "1433") if mode == "远端" else "",
        "登录方式": "windows" if one("auth") == "windows" else "sql",
        "账号": one("user"),
        "密码": f.get("password", [""])[0] or keep_password,
    }


def db_page(
    user,
    values=None,
    msg: str = "",
    error: str = "",
    found: Optional[List[str]] = None,
) -> bytes:
    tested = found is not None  # found = what a passing connection test found
    s = web_state.STATE["settings"]
    v = values or {
        "模式": s.mode
        or ("本机" if not s.server or s.server.startswith(".") else "远端"),
        "主机": s.host or s.server,
        "端口": s.port,
        "登录方式": s.auth if s.mode else "sql",
        "账号": s.user,
        "密码": "",
    }
    esc = html.escape
    local = v["模式"] != "远端"
    sqlauth = v["登录方式"] != "windows"
    have_pw = bool(s.password) and not values
    ok = "".join(f"<span class=chip>{esc(n)}</span>" for n in (found or []))
    return page(
        f"""{_topbar(user, "数据库连接")}<div class='wrap acc'>{_notes(msg, error)}
<h2>SQL 数据库连接</h2><form class=card method=post action=/db/test id=dbf>
<div class=dbr><label>连接方式</label><span class=seg2><label><input type=radio name=mode value=本机{" checked" if local else ""}>本机</label>
<label><input type=radio name=mode value=远端{"" if local else " checked"}>远端主机</label></span></div>
<div class=dbr><label>服务器 *</label><input type=text name=host value='{esc(v["主机"])}' placeholder='服务器名称或 IP 地址（本机可写 .\\SQLEXPRESS）'></div>
<div class='dbr rem'><label>端口</label><input type=text name=port value='{esc(v["端口"] or "1433")}' style='width:90px;flex:none'></div>
<div class=dbr><label>身份验证</label><select name=auth><option value=sql{" selected" if sqlauth else ""}>SQL 身份验证</option>
<option value=windows{"" if sqlauth else " selected"}>Windows 身份验证</option></select></div>
<div class='dbr cred'><label>账号</label><input type=text name=user value='{esc(v["账号"])}' autocomplete=off></div>
<div class='dbr cred'><label>密码</label><input type=password name=password placeholder='{"已保存（留空则不修改）" if have_pw else ""}' autocomplete=new-password></div>
<div class=dbr style='justify-content:flex-end;gap:8px'><button>测试数据库连接</button>
<button class=go formaction=/db/save{"" if tested else ' disabled title="请先测试连接，连接成功后方可保存"'}>保存</button></div>
{f"<div class=dbr><label>能看到的库</label><span>{ok}</span></div>" if ok else ""}</form>
<p class='note muted'>远端主机：填写 Condmaster 客户端所连接的服务器名称或 IP 地址（默认端口 1433）。</p></div>
<script>
(function () {{
  var f = document.getElementById('dbf');
  function show() {{
    var loc = f.mode.value !== '远端', sql = f.auth.value === 'sql';
    f.querySelectorAll('.rem').forEach(function (e) {{ e.style.display = loc ? 'none' : ''; }});
    f.querySelectorAll('.cred').forEach(function (e) {{ e.style.display = sql ? '' : 'none'; }});
  }}
  f.addEventListener('change', function (e) {{ show(); }});
  show();
}})();
</script>""",
        "数据库连接",
    )
