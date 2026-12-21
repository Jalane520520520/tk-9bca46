"""The main page."""

from __future__ import annotations

import html
import json
import urllib.parse

from spm_report import output, quick, ui_settings, web_dbchoice, web_state
from spm_report.imask_js import IMASK_JS
from spm_report.render_report import (
    DEFAULT_ITEMS,
    ITEMS,
)
from spm_report.report_request import PERIOD_LATEST, PERIOD_RANGE
from spm_report.roles import ADMIN
from spm_report.sortable_js import SORTABLE_JS
from spm_report.web_alarm_js import ALARM_JS
from spm_report.web_dbchoice import (
    admin_page_db,
    operator_db,
)
from spm_report.web_form import (
    ACCEPT,
    form_decimals,
    show_day,
)
from spm_report.web_login import (
    page,
)
from spm_report.web_main_script import (
    main_script,
)
from spm_report.web_quick_js import (
    QUICK_JS,
)


def main_page(
    user, msg: str = "", link: str = "", decimals=None, form=None
) -> bytes:
    name, role = user
    src = web_state.STATE["source"]
    dbs = src.list_databases()
    if form is None:
        form = quick.last(name)
        if form.get("db", [""])[0] not in dbs:
            form = {}
    if role == ADMIN:
        db = admin_page_db(dbs, form.get("db", [""])[0])
    else:
        chosen = operator_db()
        db = chosen.name
        msg = msg or chosen.problem
    if form.get("db", [""])[0] != db:
        form = {}  # what was ticked belongs to another Database
    opts = "".join(
        f"<option value='{html.escape(d)}'{' selected' if d == db else ''}>{html.escape(d)}</option>"
        for d in dbs
    )
    d_from, d_to = form.get("date_from", [""])[0], form.get("date_to", [""])[0]
    ranged = bool(d_from or d_to)
    with_time = bool(form.get("with_time", [""])[0])
    t_from, t_to = form.get("time_from", [""])[0], form.get("time_to", [""])[0]
    fmt_pdf = form.get("fmt", [""])[0] == "pdf"
    outdir = form.get("outdir", [""])[0] or str(
        web_state.STATE["settings"].output_dir
    )
    printer = form.get("printer", [""])[0]
    plist = output.printers()
    popts = "<option value=''>默认打印机</option>" + "".join(
        f"<option value='{html.escape(p)}'{' selected' if p == printer else ''}>{html.escape(p)}</option>"
        for p in plist
    )
    outsec = f"""<details open><summary><b>输出</b><span id=s_o>{"PDF" if fmt_pdf else "Word"}</span></summary>
<div class=line><label>格式</label><span class=seg2><label><input type=radio name=fmt value=docx{"" if fmt_pdf else " checked"}>Word</label><label><input type=radio name=fmt value=pdf{" checked" if fmt_pdf else ""}>PDF</label></span></div>
<div class=line><label>文件名</label><input type=text name=fname maxlength=80 placeholder='报告_日期时间'></div>
<div class=line><label>保存到</label><input type=text name=outdir id=outdir value='{html.escape(outdir)}'><button type=button class=b id=pickdir style='flex:none;margin-left:8px'>选择…</button></div>
<div class=line><label>打印机</label><select name=printer id=printer>{popts}</select></div>
<div id=printstatus role=status aria-live=polite hidden></div></details>"""
    mrows, irows = web_dbchoice.db_section(src, db, form, role)
    ui = ui_settings.load()
    th_rows = ""
    for label, unit in ITEMS:
        th = ui["thresholds"].get(label, {})
        cells = "".join(
            f"<td><input type=text name='th|{html.escape(label)}|{lv}' "
            f"value='{'' if th.get(lv) is None else ui_settings.show_number(th[lv])}'></td>"
            for lv in ui_settings.LEVELS
        )
        th_rows += f"<tr><td>{html.escape(label)}</td>{cells}</tr>"
    cards_js = json.dumps(quick.load(), ensure_ascii=False).replace(
        "</", "<\\/"
    )
    th_all = dict(ui_settings.device_map(ui, db), **{"": ui["thresholds"]})
    sel0 = " selected" if form_decimals(form, decimals) == 0 else ""
    admin = " · <a href=/admin>账号管理</a>" if role == ADMIN else ""
    note = html.escape(getattr(src, "label", "") or "")
    done = ""
    if msg:
        dl = (
            f"　<a download href='/download?f={urllib.parse.quote(link)}'>下载报告</a>"
            if link
            else ""
        )
        done = (
            f"<div id=done class='done {'ok' if link else 'err'}'>{html.escape(msg)}{dl}</div>"
            "<script>addEventListener('load',()=>document.getElementById('done').scrollIntoView({block:'nearest'}))</script>"
        )
    if role == ADMIN:
        settings = f"""<details><summary><b>数据库</b><span id=dbname>{html.escape(db)}</span></summary>
<div class=line><label>数据库</label><select name=db id=dbsel>{opts}</select><button type=button class=b id=dbgo style='flex:none;margin-left:8px'>选定</button></div><div class='cap'>{note}</div>
<div class=line><label>连接</label><a class=b href=/db>连接设置…</a></div></details>
<details><summary><b>高级选项</b><span>表头、位数、限值</span></summary>
<div class=line><label>报告表头</label><span class=tw><input type=text name=title id=title value='{html.escape(ui["title"])}'><span class=inwarn id=titlewarn{"" if not ui["title"].strip() else " hidden"}>表头为空</span></span></div>
<div class=line><label>小数位数</label><select name=decimals><option value=0{sel0}>整数</option><option value=2{"" if sel0 else " selected"}>两位小数</option></select></div>
<div class=line><label>限值用于</label><select name=th_for id=thfor><option value=''>全部设备</option></select></div><div class=cap id=thnote></div>
<input type=hidden name=th_all id=thall value='{html.escape(json.dumps(th_all, ensure_ascii=False))}'>
<table class=th><tr><th></th><th>正常</th><th>预警</th><th>停机</th></tr>{th_rows}</table></details>"""
    else:
        settings = f"<input type=hidden name=db value='{html.escape(db)}'>"
    demobar = (
        (
            "<div id=demobar style='position:fixed;left:0;top:0;z-index:9;padding:6px 14px;background:#b45309;color:#fff;font-size:16px'>"
            + (
                "当前显示的是演示数据。<a href=/db style='color:#fff;text-decoration:underline'>连接数据库</a>"
                if role == ADMIN
                else "当前显示的是演示数据，请联系管理员连接数据库。"
            )
            + "</div>"
        )
        if getattr(src, "is_mock", False)
        else ""
    )
    if getattr(src, "not_connected", False):
        demobar = (
            "<div id=demobar style='position:fixed;left:0;top:0;z-index:9;padding:6px 14px;background:#bb2227;color:#fff;font-size:16px'>未连接数据库。"
            + (
                "<a href=/db style='color:#fff;text-decoration:underline'>连接数据库</a>"
                if role == ADMIN
                else "请联系管理员连接数据库"
            )
            + "</div>"
        )
    return page(
        rf"""{demobar}<div class=preview id=preview><div class=hint>预览准备中…</div></div><div class=pager id=pager></div>
<input type=file id=picker accept='{ACCEPT}' hidden>
<form class=side method=post action=/generate>
<input type=hidden name=selection_db id=selection_db value='{html.escape(db)}'>
<div class=who>{html.escape(name)}{admin} · <a download href=/demo>演示报告</a> · <a href=/logout>退出</a></div>
<div class=sbody>
<details open id=qsec><summary><b>常用报告</b><span id=qn></span><a href=# id=qadd>新建</a></summary><div id=qs></div></details>
<details open><summary><b>设备</b><span id=s_m></span><a href=# id=all>全选</a></summary><div id=devbox>{mrows}</div></details>
<details open><summary><b>时间间隔</b><span id=s_t></span></summary>
<div class=cap>请确保软件内测量结果有数据，如果测点异常、无数据，报告会显示为“...”。</div>
<label class=ck><input type=radio name=period value={PERIOD_LATEST}{"" if ranged else " checked"}>只一条最新值</label>
<div class=ck><label><input type=radio name=period value={PERIOD_RANGE}{" checked" if ranged else ""}>时间段</label><label class=sw>带时间<input type=checkbox class=swi name=with_time value=1{" checked" if with_time else ""}></label></div>
<div class=dates id=dates><input type=text class=dt name=date_from placeholder=yyyy/mm/dd maxlength=10 autocomplete=off value='{html.escape(show_day(d_from))}'><input type=text class=tm name=time_from placeholder=00:00 autocomplete=off value='{html.escape(t_from)}'><span>–</span><input type=text class=dt name=date_to placeholder=yyyy/mm/dd maxlength=10 autocomplete=off value='{html.escape(show_day(d_to))}'><input type=text class=tm name=time_to placeholder=00:00 autocomplete=off value='{html.escape(t_to)}'></div>
</details>
<details open><summary><b>测量值（可勾选）</b><span id=s_i></span></summary><div id=itembox>{irows}</div></details>
{outsec}
{settings}
{done}</div>
<div id=warn></div>
<div class=foot><div id=pages>共 – 页</div><button type=button class=b id=prbtn>打印</button><button class=go id=gobtn autocomplete=off>生成报告</button></div></form>
<script>{ALARM_JS}</script>
{main_script(src)}
</script><script>{SORTABLE_JS}</script><script>{IMASK_JS}</script><script>/* 24 小时 HH:MM，在框里直接打、直接改（用户 11-26 不要弹窗）。配置照 imaskjs issue #53（kl3sk）原样 */
document.querySelectorAll('#dates .tm').forEach(function (element) {{ IMask(element, {{
  overwrite: true,
  autofix: 'pad',  /* 官方 guide 的 autofix 模式之一：打 930 → 09:30（true 会变成 23:0） */
  mask: 'HH:MM',
  blocks: {{
    HH: {{ mask: IMask.MaskedRange, placeholderChar: 'HH', from: 0, to: 23, maxLength: 2 }},
    MM: {{ mask: IMask.MaskedRange, placeholderChar: 'MM', from: 0, to: 59, maxLength: 2 }}
  }}
}}); }});</script><script>var CARDS = {cards_js}, DEF_ITEMS = {json.dumps(DEFAULT_ITEMS, ensure_ascii=False)};</script>
<script>{QUICK_JS}</script>""",
        cls="app",
    )
