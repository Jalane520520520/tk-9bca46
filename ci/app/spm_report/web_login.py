"""The page frame, the login, set-up and forgotten-password pages."""

from __future__ import annotations

import html

from spm_report import state_files
from spm_report._version import __version__
from spm_report.roles import is_admin
from spm_report.web_css import (
    CSS,
    QUICK_CSS,
)
from spm_report.web_logo import (
    LOGO_B64,
)
from spm_report.web_password_js import checklist


def damaged_bar() -> str:
    """Names each state file found damaged since the start (ticket 50)."""
    found = state_files.notices()
    if not found:
        return ""
    return (
        "<div id=damaged class=err role=alert>"
        + "<br>".join(html.escape(n) for n in found)
        + "</div>"
    )


def page(body: str, title: str = "振动测量报告", cls: str = "") -> bytes:
    return (
        f"<!doctype html><html lang=zh-CN><head><meta charset=utf-8><title>{title}</title>"
        f"<meta name=viewport content='width=device-width,initial-scale=1'><style>{CSS}{QUICK_CSS if cls == 'app' else ''}</style></head>"
        f"<body class='{cls}'>{body}{damaged_bar()}</body></html>"
    ).encode("utf-8")


def login_page(error: str = "", ok: str = "") -> bytes:
    err = f"<div class=err>{html.escape(error)}</div>" if error else ""
    if ok:
        err = f"<div class=okmsg>{html.escape(ok)}</div>"
    return page(
        f"""<div class=ic><img src='data:image/png;base64,{LOGO_B64}' alt=''></div>
<h1>振动测量报告</h1>
<form method=post action=/login><div class=lbox>
<div class=f><input type=text name=user placeholder=账号 autocomplete=username autofocus></div>
<div class=f><input type=password name=password placeholder=密码 autocomplete=current-password><button title=登录>→</button></div>
<label class=keep><input type=checkbox id=keep checked>记住账号</label></div>{err}</form>
<a class=forgot href=/forgot>忘记管理员密码</a>
<div style='margin-top:12px;font-size:13px;opacity:.6'>版本 {__version__}</div>
<script>
(function () {{
  var u = document.querySelector('input[name=user]'), p = document.querySelector('input[name=password]'), k = document.getElementById('keep');
  try {{ var saved = localStorage.getItem('spm_user'); if (saved) {{ u.value = saved; p.focus(); }} }} catch (e) {{}}
  document.querySelector('form').addEventListener('submit', function () {{
    try {{ if (k.checked) localStorage.setItem('spm_user', u.value); else localStorage.removeItem('spm_user'); }} catch (e) {{}}
  }});
}})();
</script>""",
        cls="login",
    )


def _forgot_tip() -> str:
    from spm_report.pc_identity import M_UNREADABLE, PcCodeUnreadable

    try:
        code = _machine()
    except PcCodeUnreadable:
        return html.escape(
            M_UNREADABLE
        )  # no code to send, so no empty "机器码："
    return f"请将本机机器码发送给供应商，以获取「重设管理员.lic」证书。<br>机器码：<b>{html.escape(code)}</b>"


def forgot_page(error: str = "") -> bytes:
    err = f"<div class=err>{html.escape(error)}</div>" if error else ""
    return page(
        f"""<h1>重设管理员密码</h1><div class=tip>{_forgot_tip()}</div>
<form method=post action=/forgot enctype=multipart/form-data><div class=lbox>
<label class=f style='cursor:pointer'><input type=file name=cert accept=.lic hidden onchange="this.nextElementSibling.textContent=this.files[0]?this.files[0].name:'选择供应商提供的证书'"><span style='display:block;padding:10px 13px;color:#fff'>选择供应商提供的证书</span></label>
<div class=f><input type=password name=new placeholder=新密码 autocomplete=new-password></div>
<div class=f><input type=password name=confirm placeholder=再输一遍 autocomplete=new-password><button title=重设>→</button></div></div>{checklist("new")}{err}</form>{SEND_ONCE}
<a class=forgot href=/>返回登录</a>""",
        cls="login",
    )


# A certificate resets once: a second → while the first is on its way would come back
# as "already used" after the reset worked. Back to the page (browser cache) can send
# again.
SEND_ONCE = """<script>
(function () {
  var form = document.currentScript.previousElementSibling, sent = false;
  form.addEventListener('submit', function (e) {
    if (sent) { e.preventDefault(); return; }
    sent = true;
    form.querySelector('button').disabled = true;
  });
  window.addEventListener('pageshow', function (e) {
    if (e.persisted) { sent = false; form.querySelector('button').disabled = false; }
  });
})();
</script>"""


def certificate_refused_page(why: str) -> bytes:
    """The certificate cannot reset (expired, used, not for this PC): nothing is left to
    type here, so only why, the machine code to send for a new one, and the way back."""
    from spm_report.pc_identity import M_UNREADABLE, PcCodeUnreadable

    try:
        code = f"机器码：<b>{html.escape(_machine())}</b>"
    except PcCodeUnreadable:
        code = html.escape(M_UNREADABLE)
    return page(
        f"""<h1>重设管理员密码</h1><div class=tip>{code}</div>
<div class=err>{html.escape(why)}</div>
<a class=forgot href=/>返回登录</a>""",
        cls="login",
    )


def _machine() -> str:
    from spm_report import license as lic

    return lic.machine_code()


def setup_page(error: str = "") -> bytes:
    err = f"<div class=err>{html.escape(error)}</div>" if error else ""
    return page(
        f"""<div class=ic><img src='data:image/png;base64,{LOGO_B64}' alt=''></div>
<h1>设置管理员密码</h1>
<form method=post action=/setup><div class=lbox>
<div class=f><input type=password name=new placeholder=管理员密码 autocomplete=new-password autofocus></div>
<div class=f><input type=password name=confirm placeholder=再输一遍 autocomplete=new-password><button title=保存>→</button></div></div>{checklist("new")}{err}</form>""",
        cls="login",
    )


def db_down_page(user, why: str) -> bytes:
    fix = (
        " · <a href=/db>修改数据库连接</a>"
        if is_admin(user)
        else "（请联系管理员检查数据库连接）"
    )
    return page(
        f"<div class='wrap acc'><h2>无法连接到数据库</h2><div class=err>{html.escape(why)}</div><p><a href=/>重试</a>{fix}</p></div>"
    )
