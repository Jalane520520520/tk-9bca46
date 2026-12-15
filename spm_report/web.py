from __future__ import annotations

import argparse
import dataclasses
import datetime
import email.policy
import html
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from email.parser import BytesParser
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from spm_report import auth, output, quick, ui_settings
from spm_report._version import __version__
from spm_report.config import (
    ROOT,
    load_report,
    load_settings,
    save_db_settings,
    server_string,
)
from spm_report.imask_js import IMASK_JS
from spm_report.quick import parse_day
from spm_report.render_report import (
    _GEOM,
    BOX_H,
    BOX_W,
    COLS,
    DEFAULT_ITEMS,
    END_LINES,
    ITEMS,
    PAGE_WARN,
    TRIAL_MARK,
    WARN,
    WIDTHS,
    _line_tw,
    build_report,
    estimate_report_pages,
    info_lines,
    info_text,
    limit_lines,
    paginate_device,
    row_heights,
    table_rows,
    th_of,
    title_lines,
    wrap_text,
)
from spm_report.render_word import (
    PICTURE_EXTS,
    find_picture,
    save_picture,
    upright_picture,
)
from spm_report.sortable_js import SORTABLE_JS
from spm_report.sources import make_source
from spm_report.sources.sql import DbError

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
LOGO_B64 = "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"

CSS = """
*{box-sizing:border-box}
body{margin:0;font:16px/1.45 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;color:#262626;background:#ececec}
a{color:#bb2227;text-decoration:none}
:focus-visible{outline:2px solid #bb2227;outline-offset:2px}
::selection{background:#f8dadd;color:#262626}
input[type=text],input[type=password],input[type=date],select{font:inherit;background:#fff;border:0;border-radius:6px;padding:4px 9px;
 box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 1px 1px rgba(0,0,0,.12);min-height:25px;width:100%}
input[type=checkbox],input[type=radio]{accent-color:#bb2227;margin:0 8px 0 0;width:16px;height:16px;flex:none}
button,.b{font:inherit;background:#fff;color:#262626;border:0;border-radius:6px;padding:4px 16px;cursor:pointer;
 box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 1px 1px rgba(0,0,0,.12)}
button.go{background:#bb2227;color:#fff}
.muted{color:#6e6e6e}.err{color:#d70015}.ok{color:#1f8a5b}
/* 出报告：左预览、右设置栏（A1，照打印窗口） */
body.app{position:fixed;inset:0;display:flex;overflow:hidden;min-height:0}
.preview,.side,.sbody{min-height:0}
.preview{flex:1;background:#525659;overflow:auto;padding:24px 0 64px;text-align:center}
.sheet{width:21cm;height:29.7cm;background:#fff;margin:0 auto 16px;position:relative;text-align:left;box-shadow:0 1px 6px rgba(0,0,0,.5);
 font-family:"SimSun","Songti SC","STSong",serif;color:#000;overflow:hidden;line-height:1}
.sheet div{position:absolute;white-space:nowrap}.sheet .hd{font-size:8pt;color:#7f7f7f;left:1.8cm}
.sheet .ttl{left:0;width:21cm;text-align:center;font:bold 18pt "SimHei","Heiti SC","PingFang SC",sans-serif;top:2.5cm}
.sheet .box{left:1.8cm;width:17.4cm;border:.5pt solid #000;top:4.1cm}.sheet .box img{position:absolute}
.sheet .ph{left:0;width:17.4cm;text-align:center;font-size:10pt;color:#a6a6a6}
.sheet .lim{left:0;width:17.4cm;text-align:center;font-size:11pt}
.sheet .th{font-size:10pt;font-weight:bold}.sheet .rule{left:1.8cm;width:17.4cm;border-top:.75pt solid #000}
.sheet .end{left:1.8cm;font-size:10.5pt}
.pager{position:fixed;bottom:16px;background:rgba(32,33,36,.9);color:#fff;padding:7px 16px;border-radius:18px;transform:translateX(-50%)}
.hint{color:#d0d0d0;margin-top:120px;font-size:18px}
.side{width:467px;flex:none;display:flex;flex-direction:column;border-left:1px solid #c8c8c8;background:#ececec}
.who{padding:10px 20px 0;text-align:right;color:#6e6e6e;font-size:15px}
.sbody{flex:1;overflow:auto;padding:10px 20px 8px}
details{border-bottom:1px solid #d0d0d0;padding:10px 0}details:last-of-type{border:0}
summary{display:flex;font-weight:600;cursor:pointer;list-style:none}summary::-webkit-details-marker{display:none}
summary:before{content:"›";width:14px;color:#6e6e6e}details[open]>summary:before{content:"⌄"}
summary b{flex:1}summary span{font-weight:400;color:#6e6e6e}details[open]>summary{margin-bottom:7px}
.ck{display:flex;align-items:center;padding:3px 0 3px 18px}.ck span{margin-left:auto;color:#6e6e6e}.ck.off{color:#a0a0a0}
.two{display:grid;grid-template-columns:1fr 1fr}.codes{margin:14px auto;max-width:300px}.code{font-family:Consolas,monospace;font-size:22px;letter-spacing:2px;background:#f7f2f2;border-radius:6px;padding:8px 0;margin:6px 0;text-align:center}.bigbtn{display:block;max-width:300px;margin:12px auto 0;background:#bb2227;color:#fff;text-decoration:none;text-align:center;padding:11px 0;border-radius:8px}.cap{color:#6e6e6e;font-size:15px;margin:7px 0 1px 18px}.cap:first-of-type{margin-top:0}
.dates{display:flex;gap:5px;align-items:center;padding:4px 0 0 18px;white-space:nowrap}.dates input{flex:1 1 0;min-width:0;width:auto;padding:4px 5px;font-size:15px}.dates.dim{opacity:.45}
.dates input.tm{flex:0 0 3.9em;text-align:center}input.swi:disabled{opacity:.45}.dates input::-webkit-calendar-picker-indicator{display:none}
/* 时间段：“带时间”开关在选项旁边（照 Apple 日历的“全天”） */
.ck .sw{margin-left:auto;display:flex;align-items:center;color:#555;font-size:15px}.ck>label{display:flex;align-items:center}
input.swi{appearance:none;-webkit-appearance:none;width:28px;height:17px;border-radius:9px;background:#c7c7c7;position:relative;margin:0 0 0 6px;cursor:pointer;flex:none}
input.swi:after{content:"";position:absolute;left:2px;top:2px;width:13px;height:13px;border-radius:50%;background:#fff;transition:left .12s}
input.swi:checked{background:#bb2227}input.swi:checked:after{left:13px}
/* 设备行：最后一个小方格是测点图；多个现场时按现场分组 */
.thumb{width:32px;height:22px;border-radius:3px;margin-left:8px;flex:none;box-shadow:inset 0 0 0 .5px #b4b4b4;background:#fff center/cover no-repeat;
 display:flex;align-items:center;justify-content:center;color:#bb2227;font-size:14px;font-style:normal;cursor:pointer}.thumb.has{color:#6e6e6e}
.grp{display:flex;align-items:center;padding:3px 0;cursor:pointer}.grp .tw{width:14px;color:#6e6e6e;font-style:normal;flex:none}.grp .tw:before{content:"⌄"}
.grp.c .tw:before{content:"›"}.grp.c+.gbody{display:none}.grp b{font-weight:600}.grp span{margin-left:auto;color:#6e6e6e}.gbody .ck{padding-left:36px}
summary a{font-weight:400;margin-left:10px}
.line{display:flex;align-items:center;margin:0 0 8px 18px}.tw{flex:1;min-width:0;position:relative;display:flex}.inwarn{position:absolute;left:10px;top:50%;transform:translateY(-50%);color:#d70015;pointer-events:none}.line>label{width:81px;color:#3c3c3c;flex:none}
table.th{border-collapse:separate;border-spacing:4px;margin-left:14px}table.th th{font-weight:400;color:#6e6e6e;font-size:15px}
table.th input{width:76px;min-height:21px;padding:1px 6px;text-align:center}table.th td{vertical-align:baseline}.thbad{color:#d70015;font-size:13px;text-align:center;white-space:pre}
.done{margin:10px 0 0;padding:8px 10px;background:#fff;border-radius:6px}
.foot{padding:12px 20px;display:flex;align-items:center;gap:10px;border-top:1px solid #d0d0d0}
#pages{margin-right:auto;font-size:17px;font-weight:600}#warn{padding:0 20px 8px;color:#d70015;font-size:15px}
/* 登录：一个框（照 Apple ID） */
body.login{height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff;
 background:radial-gradient(120% 90% at 20% 10%,#c9474c 0,#9e1c21 38%,#661115 78%,#3f0a0c 100%)}
body.login .ic{width:72px;height:72px}body.login .ic img{width:72px;height:72px;display:block;filter:drop-shadow(0 6px 16px rgba(0,0,0,.35))}
body.login h1{font-size:27px;font-weight:600;letter-spacing:4px;margin:14px 0 20px;text-indent:4px}
.lbox{width:320px}.lbox .f{display:flex;background:rgba(255,255,255,.2);border-radius:6px;margin-bottom:8px;box-shadow:inset 0 -1.5px 0 rgba(255,255,255,.75)}
.lbox .f:focus-within{background:rgba(255,255,255,.3);box-shadow:inset 0 -2px 0 #fff}
.lbox input[type=text],.lbox input[type=password]{flex:1;min-width:0;width:auto;background:none;box-shadow:none;border:0;outline:0;color:#fff;font-size:18px;padding:9px 13px;min-height:0}
.lbox input::placeholder{color:rgba(255,255,255,.8)}
.lbox input:-webkit-autofill{-webkit-text-fill-color:#fff;caret-color:#fff;transition:background-color 99999s}
.lbox button{background:none;box-shadow:none;color:#fff;font-size:21px;padding:0 13px}
body.login .keep{margin-top:10px;color:rgba(255,255,255,.85);font-size:15px;display:flex;align-items:center;justify-content:center}
body.login a.forgot{display:block;margin-top:14px;color:#fff;opacity:.75;font-size:16px}body.login .keep input{accent-color:#fff;margin-right:6px}body.login .codes{max-width:340px;width:100%}body.login .code{color:#1d1d1f;background:#fff;font-size:20px;letter-spacing:1px;white-space:nowrap;padding:9px 12px;user-select:all}body.login .bigbtn{width:100%;max-width:340px;background:#fff;color:#bb2227;font-weight:600}body.login .forgot{display:block;text-align:center;margin-top:10px;color:#fff;font-size:15px;text-decoration:underline}
body.login .okmsg{margin-top:14px;font-size:16px;background:rgba(31,138,91,.85);border-radius:6px;padding:5px 12px;text-align:center}body.login .tip{font-size:15px;opacity:.85;margin:-10px 0 14px;text-align:center}body.login .err,body.login .okmsg{max-width:320px;box-sizing:border-box}body.login .err{margin-top:14px;font-size:16px;color:#bb2227;background:#fff;border-radius:6px;padding:5px 12px;text-align:center}
/* 账号、测点图：名单（照 Mac 的“用户与群组”） */
.top{background:#f6f6f6;border-bottom:1px solid #d0d0d0;padding:12px 28px;display:flex;align-items:center}.top b{font-size:18px}
.top a{margin-right:18px}.top span{margin-left:auto;color:#6e6e6e}
.wrap{width:760px;max-width:94vw;margin:28px auto}.card{background:#fff;border-radius:10px;box-shadow:0 0 0 .5px rgba(0,0,0,.12);margin-bottom:16px}
.row{display:flex;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:.5px solid #dcdcdc}.row:last-child{border:0}
.av{width:34px;height:34px;border-radius:50%;background:linear-gradient(#b9bec6,#8d939c);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:600;margin-right:12px;flex:none}
.row .n b{display:block;font-size:17px}.row details{margin-left:auto;border:0;padding:0;text-align:right}
.row summary{display:inline-block;font-weight:400;background:#fff;border-radius:6px;padding:4px 16px;box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 1px 1px rgba(0,0,0,.12)}
.row summary:before,.row details[open]>summary:before{content:none}.row details[open]{flex-basis:100%;margin-top:10px}.row details form{display:flex;gap:8px;justify-content:flex-end;margin-top:8px}
.row details form input{width:170px}
/* 账号 S-B：矮行名单，每行一个“管理”；点了这一行原地变成输入框（E-A）；点保存那一下才问管理员密码 */
.wrap.acc{width:690px}.acc .card{margin-bottom:10px}
.ar{display:flex;align-items:center;padding:6px 14px;border-bottom:.5px solid #e0e0e0;min-height:38px;gap:8px}.ar:last-child{border:0}
.ar>b{width:185px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ar .role{color:#6e6e6e}
.ar .act{margin-left:auto;display:flex;gap:8px;align-items:center}.ar.new{background:#fafafa;border-radius:0 0 10px 10px}
.b{display:inline-block;white-space:nowrap}.del{color:#d70015}
.ar.ed{background:#fdf3f3;box-shadow:inset 0 0 0 1.5px #bb2227;border-radius:8px}
.ar form{display:flex;gap:8px;align-items:center;flex:1;min-width:0}.ar form input[type=text]{width:150px;flex:none}
.ar form input[type=password]{flex:1;min-width:110px}.ar form .q{flex:1}.ar button{white-space:nowrap;flex:none}
.dbr{display:flex;align-items:center;gap:10px;padding:8px 16px;border-bottom:.5px solid #e6e6e6}.dbr:last-child{border:0}.dbr>label{width:80px;flex:none;color:#3c3c3c}
.dbr input[type=text],.dbr input[type=password],.dbr select{flex:1}.seg2 label{margin-right:16px}.chip{display:inline-block;background:#f8eaea;border-radius:5px;padding:1px 8px;margin:2px 4px 2px 0}
button:disabled{opacity:.45;cursor:default}
.badge{display:inline-block;background:#e6f4ea;color:#1e7b34;border-radius:5px;padding:2px 10px;font-size:15px;margin:0 0 10px 4px}
.ovl{position:fixed;inset:0;background:rgba(0,0,0,.28);display:flex;align-items:center;justify-content:center}
.dlg{background:#fff;border-radius:12px;box-shadow:0 10px 36px rgba(0,0,0,.3);padding:18px 20px 16px;width:356px;text-align:center}
.dlg b{display:block;font-size:17px;margin-bottom:4px}.dlg p{margin:0 0 10px;color:#666;font-size:15px}
.dlg .bt{display:flex;gap:8px;justify-content:flex-end;margin-top:12px}.wrap h2{font-size:16px;color:#6e6e6e;font-weight:600;margin:0 0 8px 4px}.note{margin:0 4px 14px}
"""

QUICK_CSS = """
#qs .q{user-select:none;-webkit-user-select:none;position:relative;display:flex;align-items:center;gap:7px;padding:3px 0 3px 18px;cursor:pointer;border-radius:6px;overflow:hidden;transition:transform .12s,background .15s}
#qs .q:hover{background:rgba(0,0,0,.045)}#qs .q:active{transform:scale(.96)}#qs .q.ghost{opacity:.35}
.q.floating{transition:none!important;animation:none!important;background:#fff;box-shadow:0 8px 20px rgba(0,0,0,.2);opacity:1!important;cursor:grabbing;display:flex;align-items:center;gap:7px;padding:3px 0 3px 18px;border-radius:6px;overflow:hidden}
.q .chip{flex:none;width:16px;height:16px;border-radius:4px;display:flex;align-items:center;justify-content:center;box-shadow:0 1px 3px rgba(0,0,0,.18);position:relative;z-index:1}
.q .chip svg{width:11px;height:11px;display:block;flex:none}
.q .nm{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;position:relative;z-index:1}
.q .n{margin-left:auto;color:#6e6e6e;position:relative;z-index:1;flex:none}.q .x{width:20px;text-align:right;color:#a0a0a0;font-size:14px;opacity:0;position:relative;z-index:1;flex:none}.q:hover .x{opacity:1}
.q .fill{position:absolute;left:0;top:0;bottom:0;width:0;opacity:.16;border-radius:6px}
.q.busy .fill{animation:fill 6s cubic-bezier(.1,.7,.3,1) forwards}@keyframes fill{to{width:92%}}.q.busy .x{visibility:hidden}
.q input{flex:1;min-width:0;font:inherit;border:0;border-radius:5px;padding:1px 6px;background:#fff;box-shadow:0 0 0 2px var(--c1);outline:0;position:relative;z-index:1;min-height:0;width:auto}
.q.new{animation:grow .28s cubic-bezier(.2,.9,.3,1.3)}@keyframes grow{from{opacity:0;transform:scale(.7)}to{opacity:1;transform:scale(1)}}
.q.typing .chip{animation:breathe 1.1s ease-in-out infinite}@keyframes breathe{50%{transform:scale(1.18);box-shadow:0 0 0 4px var(--glow)}}
.q.pop{animation:pop .45s cubic-bezier(.2,.9,.3,1.4)}@keyframes pop{0%{transform:scale(1)}40%{transform:scale(1.07);background:var(--glow)}100%{transform:scale(1)}}
#qs .empty{color:#6e6e6e;font-size:15px;padding:2px 0 2px 18px}
.g0{--c1:#7b3fd1;--glow:rgba(142,79,224,.18);background:linear-gradient(180deg,#a66bf0,#7b3fd1)}
.g1{--c1:#20a854;--glow:rgba(43,179,94,.18);background:linear-gradient(180deg,#45d07a,#20a854)}
.g2{--c1:#f0643e;--glow:rgba(245,116,63,.18);background:linear-gradient(180deg,#ff9a75,#f0643e)}
.g3{--c1:#2463e0;--glow:rgba(47,120,245,.18);background:linear-gradient(180deg,#5a9bff,#2463e0)}
.g4{--c1:#f59a12;--glow:rgba(242,161,15,.18);background:linear-gradient(180deg,#ffc35c,#f59a12)}
.g5{--c1:#e2509a;--glow:rgba(226,80,154,.18);background:linear-gradient(180deg,#f77fb8,#e2509a)}
.g6{--c1:#13b2a6;--glow:rgba(19,178,166,.18);background:linear-gradient(180deg,#3fd2c7,#13b2a6)}
.g7{--c1:#64808f;--glow:rgba(100,128,143,.18);background:linear-gradient(180deg,#8fa7b8,#64808f)}
.g8{--c1:#5560d8;--glow:rgba(85,96,216,.18);background:linear-gradient(180deg,#7b86f2,#5560d8)}
.g9{--c1:#a87a4c;--glow:rgba(168,122,76,.18);background:linear-gradient(180deg,#c79b6d,#a87a4c)}
/* 打印完的提示条（照 Material 的 snackbar：一句话 + 一个动作），在预览区下方居中 */
.snack{position:fixed;left:calc((100vw - 467px)/2);transform:translateX(-50%) translateY(20px);bottom:68px;min-width:344px;max-width:calc(100vw - 520px);
 background:#323232;color:rgba(255,255,255,.87);border-radius:4px;padding:14px 8px 14px 16px;display:flex;align-items:center;gap:24px;
 box-shadow:0 3px 5px -1px rgba(0,0,0,.2),0 6px 10px rgba(0,0,0,.14);opacity:0;transition:.25s;pointer-events:none;z-index:9}
.snack.on{opacity:1;transform:translateX(-50%) translateY(0);pointer-events:auto}
.snack b{font-weight:400;flex:1}.snack a{color:#ffb3b6;font-weight:600;letter-spacing:.5px;padding:6px 8px;border-radius:4px;cursor:pointer;white-space:nowrap}
.snack a:hover{background:rgba(255,179,182,.12)}
"""

QUICK_JS = r"""
(function () {
  var form = document.querySelector('form.side'), Q = document.getElementById('qs');
  var PR = '<svg viewBox="0 0 24 24" fill="#fff"><path d="M7 3h10v4H7zM5 8h14a2 2 0 0 1 2 2v6h-4v4H7v-4H3v-6a2 2 0 0 1 2-2zm4 7v3h6v-3z"/></svg>';
  function q(sel) { return [].slice.call(form.querySelectorAll(sel)); }
  function post(url, data) {
    return fetch(url, {method: 'POST', body: new URLSearchParams(data)}).then(function (r) { return r.json(); }); }
  // 提示条：一句话 + 一个动作（打开文件 / 撤销）
  var snack = document.createElement('div'); snack.className = 'snack'; snack.innerHTML = '<b></b><a></a>'; document.body.appendChild(snack);
  var st, act = null;
  snack.querySelector('a').onclick = function () { var f = act; snack.classList.remove('on'); if (f) f(); };
  window.spmToast = function (t, l, f) { toast(t, l, f); };
  function toast(text, label, fn) {
    snack.querySelector('b').textContent = text; var a = snack.querySelector('a');
    a.textContent = label || ''; a.style.display = label ? '' : 'none'; act = fn || null;
    snack.classList.add('on'); clearTimeout(st); st = setTimeout(function () { snack.classList.remove('on'); }, 8000); }
  // 现在窗口里勾的
  function boxes() { return q('input[name=machine]'); }
  function ticked() { return boxes().filter(function (b) { return b.checked; }).map(function (b) { return b.value; }); }
  function snap() {
    var per = (q('input[name=period]:checked')[0] || {}).value || 'latest', s = {
      db: (form.querySelector('[name=db]') || {}).value || '', m: ticked(),
      items: q('input[name=item]:checked').map(function (b) { return b.value; }), period: per };
    if (form.decimals) s.decimals = form.decimals.value;
    if (per === 'range') { s.from = form.date_from.value; s.to = form.date_to.value;
      if (form.with_time.checked) { s.with_time = true; s.time_from = form.time_from.value; s.time_to = form.time_to.value; } }
    return s; }
  function devName(no) {   // 设备行的字是「编号　名称」，默认名用名称（老员工认名字不认编号）
    var b = boxes().filter(function (x) { return x.value === no; })[0];
    var tn = b && b.nextSibling && b.nextSibling.nodeType === 3 ? b.nextSibling.textContent : no;
    return (tn.split('　')[1] || no).trim(); }
  function days(s) { var a = Date.parse(s.from), b = Date.parse(s.to); return isNaN(a) || isNaN(b) ? 1 : Math.max(Math.round((b - a) / 864e5), 0) + 1; }
  function defName(s) {   // 默认名 = 哪几台 + 和平时不一样的地方（测量值、时间段）
    var m = s.m, all = boxes().filter(function (b) { return !b.closest('.off'); }).map(function (b) { return b.value; });
    var dev = m.length === all.length && all.every(function (x) { return m.indexOf(x) >= 0; }) ? '全部设备'
      : m.length === 1 ? devName(m[0]) : m.length === 2 ? devName(m[0]) + '、' + devName(m[1]) : devName(m[0]) + '、' + devName(m[1]) + ' 等';
    var parts = [dev], it = s.items || DEF_ITEMS;
    if (it.slice().sort().join() !== DEF_ITEMS.slice().sort().join()) parts.push(it.length <= 2 ? it.join('、') : it.length + ' 个测量值');
    if (s.period === 'range') parts.push('最近 ' + days(s) + ' 天');   // 点的时候按天数推到今天（定期出报告要最新的那一段）
    return parts.join(' · '); }
  function save() { post('/quick/save', {cards: JSON.stringify(CARDS)}).then(function (d) { if (!d.ok) toast(d.text); })
    .catch(function () { toast('常用报告保存失败，请重试'); }); }
  var NCOL = 10;
  function nextColor() { var used = CARDS.map(function (c) { return c.color; });
    for (var k = 0; k < NCOL; k++) if (used.indexOf(k) < 0) return k; return CARDS.length % NCOL; }
  function row(c) { var d = document.createElement('div'); d.className = 'q'; var g = 'g' + (c.color || 0);
    d.title = '点一下：用最新数据打印。拖动：排序。双击：改名';
    d.innerHTML = '<i class="fill ' + g + '"></i><span class="chip ' + g + '">' + PR + '</span><span class=nm></span><span class=n>' + c.m.length + ' 台</span><span class=x title=删除>✕</span>';
    d.querySelector('.nm').textContent = c.name; return d; }
  function draw(popIdx) {
    Q.innerHTML = ''; document.getElementById('qn').textContent = CARDS.length ? CARDS.length + ' 个' : '';
    if (!CARDS.length) Q.innerHTML = '<div class=empty>选择设备后点击「新建」保存为常用报告，之后可一键打印</div>';
    CARDS.forEach(function (c, i) {
      var d = row(c), clickT; d.dataset.i = i; if (i === popIdx) d.classList.add('pop'); Q.appendChild(d);
      d.onclick = function (e) {
        if (dragging) return;
        if (e.target.classList.contains('x')) {   // 删除：不弹确认框，提示条上能撤销（照 Gmail）
          var gone = CARDS.splice(i, 1)[0]; save(); draw();
          toast('已删除「' + gone.name + '」', '撤销', function () { CARDS.splice(i, 0, gone); save(); draw(i); }); return; }
        if (d.classList.contains('busy') || d.querySelector('input')) return;
        clearTimeout(clickT); clickT = setTimeout(function () { printCard(c, i, d); }, 250); };
      d.ondblclick = function () { clearTimeout(clickT); edit(d, i); }; }); }
  function applyCard(c, t) {   // 打的是哪几台、哪几天，窗口里也勾成那样（同一个库时）
    var dbEl = form.querySelector('[name=db]'); if (dbEl && c.db && dbEl.value !== c.db) return;
    boxes().forEach(function (b) { b.checked = c.m.indexOf(b.value) >= 0; });
    var it = c.items && c.items.length ? c.items : DEF_ITEMS;
    q('input[name=item]').forEach(function (b) { b.checked = it.indexOf(b.value) >= 0; });
    q('input[name=period]').forEach(function (r) { r.checked = r.value === (c.period || 'latest'); });
    if (form.decimals) form.decimals.value = c.decimals || '2';   // 以前存的没记位数，打出来是两位小数
    if (t) { form.with_time.checked = !!t.with_time;
      ['date_from', 'date_to', 'time_from', 'time_to'].forEach(function (k) { form[k].value = t[k]; }); }
    form.dispatchEvent(new Event('change')); }
  function printCard(c, i, d) {
    d.classList.add('busy'); if (c.period !== 'range') applyCard(c);   // 时间段推到哪几天由服务器算，等它回话
    post('/quick/print', {i: i, printer: (form.querySelector('select[name=printer]') || {}).value || ''}).then(function (r) {
      d.classList.remove('busy'); if (r.range) applyCard(c, r.range);
      toast(r.text, r.file ? (/\.pdf$/i.test(r.file) ? '打开 PDF' : '打开 WORD') : '', r.file ? function () { post('/open', {f: r.file}); } : null); })
    .catch(function () { d.classList.remove('busy'); toast('打印失败：程序无响应，请重试'); }); }
  function edit(d, i) {   // 在这一行里直接写名字：灰字是默认名，一打字就没了；不写直接回车 = 用默认名
    var isNew = i >= CARDS.length, nm = d.querySelector('.nm'), inp = document.createElement('input'), done = false;
    var def = defName(isNew ? snap() : CARDS[i]);
    inp.placeholder = def; inp.value = !isNew && CARDS[i].name !== def ? CARDS[i].name : '';
    nm.replaceWith(inp); d.classList.add('typing'); inp.focus(); inp.select();
    function finish(ok) {
      if (done) return; done = true;
      if (ok && isNew) { var s = snap(); s.name = inp.value.trim() || defName(s); s.color = +d.dataset.color; CARDS.push(s); save(); return draw(CARDS.length - 1); }
      if (ok) { CARDS[i].name = inp.value.trim() || defName(CARDS[i]); save(); return draw(i); }
      draw(); }
    inp.onkeydown = function (e) {
      if (e.key === 'Enter') { e.preventDefault(); finish(true); }   // 不让回车把整个窗口提交成「生成报告」
      if (e.key === 'Escape') { e.preventDefault(); finish(false); } };
    inp.onblur = function () { finish(true); }; }
  form.addEventListener('change', function () {   // 开着名字框改勾选：灰字默认名、台数跟着变
    var inp = Q.querySelector('.q.new input'); if (!inp) return;
    inp.placeholder = defName(snap()); inp.parentNode.querySelector('.n').textContent = ticked().length + ' 台'; });
  document.getElementById('qadd').onclick = function (e) {
    e.preventDefault(); e.stopPropagation();
    if (Q.querySelector('.q.new')) return Q.querySelector('.q.new input').focus();
    var s = snap(); if (!s.m.length) return toast('请先选择设备');
    if (!s.items.length) return toast('请先选择测量值');
    document.getElementById('qsec').open = true;
    var em = Q.querySelector('.empty'); if (em) em.remove();
    var color = nextColor(), d = row({name: '', m: s.m, color: color}); d.dataset.color = color; d.classList.add('new'); Q.appendChild(d); edit(d, CARDS.length); };
  // 排序：照 SortableJS 的做法——鼠标按下后动了 4 像素才算拖，没动就是点击；触屏按住 300ms 才拖；别的行 150ms 让开
  var dragging = false;
  Sortable.create(Q, {animation: 150, forceFallback: true, fallbackOnBody: true, fallbackTolerance: 4, delay: 300, delayOnTouchOnly: true,
    draggable: '.q', filter: 'input,.x', preventOnFilter: false, ghostClass: 'ghost', fallbackClass: 'floating',
    onStart: function (ev) { dragging = true; var left0 = ev.item.getBoundingClientRect().left, fixed = false;
      function align() { var f = document.querySelector('.floating'); if (!f || fixed) return; fixed = true;   // 浮起来那一行对齐回原来的左边
        f.style.left = (parseFloat(f.style.left) + left0 - f.getBoundingClientRect().left) + 'px'; }
      document.addEventListener('pointermove', align); document.addEventListener('mousemove', align);
      ev.item._unalign = function () { document.removeEventListener('pointermove', align); document.removeEventListener('mousemove', align); }; },
    onEnd: function (ev) { if (ev.item._unalign) ev.item._unalign();
      if (Q.querySelector('.q.new')) { setTimeout(function () { dragging = false; }, 0); return; }
      CARDS = [].map.call(Q.querySelectorAll('.q'), function (c) { return CARDS[+c.dataset.i]; }); save();
      setTimeout(function () { draw(); dragging = false; }, 0); } });
  draw();

  // 报警值跟着设备走（PLAN D ③）：「用于」选全部设备或某一台；没单独设过的设备跟着全部设备走
  var thfor = document.getElementById('thfor'), thall = document.getElementById('thall');
  if (!thfor) return;
  var TH = JSON.parse(thall.value || '{}'), LV = ['正常', '预警', '停机'];
  function cells() { return q('input[name^="th|"]'); }
  function num(text) {   // 空格子 null，认不出 undefined；1,000 分不清是一千还是一，不猜
    var v = text.normalize('NFKC').trim().replace(/−/g, '-').replace(/[。｡]/g, '.');
    if (v === '') return null;
    if (/^[+-]?[1-9]\d{0,2},\d{3}$/.test(v)) return undefined;
    v = v.replace(/^([^,.]*),([^,.]*)$/, '$1.$2');
    return isFinite(+v) ? +v : undefined; }
  function mark(c, bad) { var el = c.parentNode.querySelector('.thbad');
    if (!bad) { if (el) el.remove(); return; }
    if (!el) { el = document.createElement('div'); el.className = 'thbad'; c.parentNode.appendChild(el); }
    el.textContent = '请填数字' + (c._last == null ? '' : '\n仍用 ' + c._last); el.scrollIntoView({block: 'nearest'}); }
  function readTable() { var o = {}; cells().forEach(function (c) { var p = c.name.split('|'), v = num(c.value);
    mark(c, v === undefined); if (v === undefined) v = c._last;
    o[p[1]] = o[p[1]] || {}; if (v != null) o[p[1]][p[2]] = v; }); return o; }
  function keep(c) { var v = num(c.value); if (v !== undefined) c._last = v; }
  function norm(o) { var out = {}; Object.keys(o || {}).sort().forEach(function (k) { var r = o[k] || {}, rr = {};
    LV.forEach(function (l) { if (r[l] != null) rr[l] = r[l]; }); if (Object.keys(rr).length) out[k] = rr; }); return JSON.stringify(out); }
  function fillTable(o) { cells().forEach(function (c) { var p = c.name.split('|'), v = ((o || {})[p[1]] || {})[p[2]]; c.value = v == null ? '' : v; keep(c); mark(c, false); }); }
  function note() { var no = thfor.value, el = document.getElementById('thnote');
    if (!no) { el.textContent = ''; return; }
    if (!TH[no]) { el.textContent = '与全部设备相同；在此修改仅对本设备生效'; return; }
    el.innerHTML = '本设备已单独设置 · <a href=# id=threset>恢复为全部设备设置</a>';
    document.getElementById('threset').onclick = function (e) { e.preventDefault(); delete TH[no]; fillTable(TH['']); sync(); }; }
  function sync() { thall.value = JSON.stringify(TH); note(); fillOptions(); form.dispatchEvent(new Event('change')); }
  function fillOptions() {   // 设备跟着现在的库走（换库后也对）
    var cur = thfor.value, html = '<option value="">全部设备</option>';
    boxes().forEach(function (b) { var tn = b.nextSibling && b.nextSibling.nodeType === 3 ? b.nextSibling.textContent : b.value;
      html += '<option value="' + b.value.replace(/"/g, '&quot;') + '">' + tn.replace(/&/g, '&amp;').replace(/</g, '&lt;') + (TH[b.value] ? '（单独设了）' : '') + '</option>'; });
    thfor.innerHTML = html; thfor.value = cur; if (thfor.value !== cur) { thfor.value = ''; fillTable(TH['']); } }
  thfor.addEventListener('change', function (e) { e.stopPropagation(); fillTable(TH[thfor.value] || TH['']); note(); });
  document.querySelector('table.th').addEventListener('input', function () {
    var no = thfor.value, v = readTable();
    if (!no) TH[''] = v; else if (norm(v) === norm(TH[''])) delete TH[no]; else TH[no] = v;
    thall.value = JSON.stringify(TH); note(); });
  cells().forEach(function (c) { keep(c); c.addEventListener('change', function () { keep(c); }); });
  new MutationObserver(fillOptions).observe(document.getElementById('devbox'), {childList: true});
  thall.addEventListener('reload', function () {   // 换库：限值跟着这个库走
    TH = JSON.parse(thall.value || '{}'); thfor.value = ''; fillTable(TH['']); fillOptions(); note(); });
  fillOptions(); note();
})();
"""


def page(body: str, title: str = "振动测量报告", cls: str = "") -> bytes:
    return (
        f"<!doctype html><html lang=zh-CN><head><meta charset=utf-8><title>{title}</title>"
        f"<meta name=viewport content='width=device-width,initial-scale=1'><style>{CSS}{QUICK_CSS if cls == 'app' else ''}</style></head>"
        f"<body class='{cls}'>{body}</body></html>"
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


def forgot_page(error: str = "") -> bytes:
    err = f"<div class=err>{html.escape(error)}</div>" if error else ""
    return page(
        f"""<h1>重设管理员密码</h1><div class=tip>请将本机机器码发送给供应商，以获取「重设管理员.lic」证书。<br>机器码：<b>{html.escape(_machine())}</b></div>
<form method=post action=/forgot enctype=multipart/form-data><div class=lbox>
<label class=f style='cursor:pointer'><input type=file name=cert accept=.lic hidden onchange="this.nextElementSibling.textContent=this.files[0]?this.files[0].name:'选择供应商提供的证书'"><span style='display:block;padding:10px 13px;color:#fff'>选择供应商提供的证书</span></label>
<div class=f><input type=password name=new placeholder='新密码（至少 6 位）' autocomplete=new-password></div>
<div class=f><input type=password name=confirm placeholder=再输一遍 autocomplete=new-password><button title=重设>→</button></div></div>{err}</form>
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
<div class=tip>首次使用，请为管理员账号 admin 设置密码（至少 6 位），之后使用该账号和密码登录。</div>
<form method=post action=/setup><div class=lbox>
<div class=f><input type=password name=new placeholder='管理员密码（至少 6 位）' autocomplete=new-password autofocus></div>
<div class=f><input type=password name=confirm placeholder=再输一遍 autocomplete=new-password><button title=保存>→</button></div></div>{err}</form>""",
        cls="login",
    )


def show_day(text):
    d = parse_day(text)
    return d.strftime("%Y/%m/%d") if d else (text or "")


def parse_clock(text):
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})", (text or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return datetime.time(int(m.group(1)), int(m.group(2)))


def period_limits(d_from, d_to, t_from=None, t_to=None):  # noqa: PLR0913
    lo = (
        datetime.datetime.combine(d_from, t_from or datetime.time.min)
        if d_from
        else None
    )
    hi = (
        datetime.datetime.combine(
            d_to,
            t_to.replace(second=59, microsecond=999999)
            if t_to
            else datetime.time.max,
        )
        if d_to
        else None
    )
    return lo, hi


def in_period(readings, d_from, d_to, t_from=None, t_to=None):  # noqa: PLR0913
    lo, hi = period_limits(d_from, d_to, t_from, t_to)
    out = []
    for r in readings:
        if r.measured_at is None:
            out.append(r)
            continue
        at = r.measured_at.replace(tzinfo=None)
        if (lo and at < lo) or (hi and at > hi):
            out.append(
                dataclasses.replace(
                    r,
                    technique="",
                    value=None,
                    measured_at=None,
                    outside=r.technique,
                )
            )
            continue
        out.append(r)
    return out


BAD_NAME = "账号名不超过 30 个字符，且不能换行"


def _bad_name(name: str) -> bool:
    return len(name) > 30 or any(ord(c) < 32 for c in name)


def stored_readings(src, db, m, lo=None, hi=None):  # noqa: PLR0913
    get = getattr(src, "readings_in", None)
    return get(db, m, lo, hi) if get else src.readings(db, m)


def operator_db():
    """操作员用哪个库，只在这里定：管理员最后选定的那个（存在 report_db.json，重启后还在）。
    从没选过：库只有一个就用它，有几个就不替他挑（返回空库和原因）。选定的库已不存在：同样不换别的库。"""
    dbs = STATE["source"].list_databases()
    chosen = ui_settings.report_db()
    if not dbs:
        return "", ""  # 没连上数据库：页面已有提示，这里不再加一条
    if chosen in dbs:
        return chosen, ""
    if chosen:
        return "", f"数据库「{chosen}」不存在，请联系管理员重新选定"
    if len(dbs) == 1:
        return dbs[0], ""
    return "", "管理员还没有选定数据库，请联系管理员"


def choose_db(user, db):
    """管理员在哪个库里做事，就记下哪个库给操作员用。操作员和不存在的库不记。"""
    if user[1] == "admin" and db and db in STATE["source"].list_databases():
        ui_settings.set_report_db(db)


def selection(f):
    src = STATE["source"]
    db = f.get("db", [""])[0]
    dbs = src.list_databases()
    if db not in dbs:
        return None, f.get("db_problem", [""])[0] or (
            f"数据库「{db}」不存在，请重新选择数据库"
            if db
            else "请先选择数据库"
        )
    chosen = f.get("machine", [])
    items = f.get("item", [])
    if not chosen or not items:
        return None, "请至少选择一台设备和一个测量值"
    available = dict(measurement_items(src, db))
    unsupported = [label for label in items if label not in available]
    if unsupported:
        return None, "以下测量值无数据：" + "、".join(
            unsupported
        ) + "，请重新选择"
    d_from, d_to = (
        parse_day(f.get("date_from", [""])[0]),
        parse_day(f.get("date_to", [""])[0]),
    )
    for raw, day in (
        (f.get("date_from", [""])[0], d_from),
        (f.get("date_to", [""])[0], d_to),
    ):
        if raw.strip() and day is None:
            return None, f"日期 {raw} 格式无效，请按 yyyy/mm/dd 输入"
    if f.get("period", [""])[0] == "latest":
        d_from = d_to = None
    t_from = t_to = None
    if f.get("with_time", [""])[0] and (d_from or d_to):
        t_from, t_to = (
            parse_clock(f.get("time_from", [""])[0]),
            parse_clock(f.get("time_to", [""])[0]),
        )
        for raw, t in (
            (f.get("time_from", [""])[0], t_from),
            (f.get("time_to", [""])[0], t_to),
        ):
            if raw.strip() and t is None:
                return (
                    None,
                    f"时间 {raw.strip()} 格式无效，请按 24 小时制输入，如 15:30",
                )
    if d_from and d_to and d_from > d_to:
        return None, "开始日期不能晚于结束日期"
    if d_from and d_to and d_from == d_to and t_from and t_to and t_from > t_to:
        return None, "开始时间不能晚于结束时间"
    ms = [
        dataclasses.replace(m, db=db)
        for m in src.list_machines(db)
        if m.no in chosen
    ]
    missing = [no for no in chosen if no not in {m.no for m in ms}]
    if missing:
        return None, f"设备 {'、'.join(missing)} 不在「{db}」里，请刷新页面"
    limits = period_limits(d_from, d_to, t_from, t_to)
    devices = [
        (
            m,
            in_period(
                stored_readings(src, db, m, *limits), d_from, d_to, t_from, t_to
            ),
        )
        for m in ms
    ]
    decimals = 0 if f.get("decimals", ["2"])[0] == "0" else 2
    every = bool(d_from or d_to)
    return (devices, items, decimals, every, form_thresholds(f)), ""


class Thresholds:
    def __init__(self, glob, per):
        self.glob, self.per = glob, per

    def __call__(self, no):
        return self.per.get(no, self.glob)


def form_thresholds(f) -> Thresholds:
    ui = ui_settings.load()
    glob, per = (
        ui["thresholds"],
        dict(ui_settings.device_map(ui, f.get("db", [""])[0])),
    )
    if "th_all" in f:
        try:
            got = json.loads(f.get("th_all", ["{}"])[0] or "{}")
        except ValueError:
            got = None
        if isinstance(got, dict):
            glob = ui_settings.clean_thresholds(got.get("", glob))
            per = {
                str(no)[:128]: ui_settings.clean_thresholds(v)
                for no, v in got.items()
                if no and isinstance(v, dict)
            }
    elif "title" in f:
        glob = ui_settings.thresholds_from_form(f, [lb for lb, _ in ITEMS])
    return Thresholds(glob, per)


def estimate_text(f):
    sel, problem = selection(f)
    if sel is None:
        return {"text": "预计页数：" + problem, "warn": False, "total": 0}
    devices, items, decimals, every, thresholds = sel
    per = estimate_report_pages(
        devices, load_report(), items, decimals, thresholds, every
    )
    total = sum(n for _, n in per)
    detail = "，".join(f"{no} {n} 页" for no, n in per) if len(per) > 1 else ""
    text = f"预计 {total} 页" + (f"（{detail}）" if detail else "")
    warn = total > PAGE_WARN
    if warn:
        text += f"。超过 {PAGE_WARN} 页，打印前请确认"
    return {"text": text, "warn": warn, "total": total}


# Windows Chrome 只有 image/* 使用内置「图片文件」标签；列具体 MIME 仍叫「自定义文件」（11-07 真机）。
ACCEPT = "image/*"


def _has_machine(src, no: str, database: str = "") -> bool:
    if not no or any(ch in no for ch in '/\\:*?"<>|') or ".." in no:
        return False
    first = [database] if database else []
    for db in first + [d for d in src.list_databases() if d not in first]:
        try:
            if no in {m.no for m in src.list_machines(db)}:
                return True
        except DbError:
            continue
    return False


SHOWABLE = (".png", ".jpg", ".jpeg", ".bmp", ".gif")

FALLBACK_TECH = {1: "HDm/HDc", 2: "振动速度", 4: "高清包络值"}


def technique_names(src, db) -> dict:
    get = getattr(src, "techniques", None)
    try:
        names = get(db) if get and db else {}
    except Exception:  # noqa: BLE001
        names = {}
    return names


def _echoes_group(name: str, tech: str, labels) -> bool:
    n, t = (name or "").strip(), (tech or "").strip()
    if not n:
        return True
    if not t or n == t:
        return True
    if (n.replace(t, "").strip(" 　、,，/·-") or "") in (
        "",
        "值",
        "技术",
        "测量值",
    ):
        return True
    parts = [
        p.strip()
        for p in n.replace("/", "、")
        .replace(",", "、")
        .replace("，", "、")
        .split("、")
        if p.strip()
    ]
    return bool(parts) and all(p in labels for p in parts)


def measurement_catalog(src, db):
    get = getattr(src, "measurement_catalog", None)
    if get:
        return get(db)
    from spm_report.measurement_catalog import build_catalog

    return build_catalog(
        [
            {"assignment": a, "tech_name": name}
            for a, name in technique_names(src, db).items()
        ],
        [],
    )


def measurement_items(src, db):
    result = {}
    for group in measurement_catalog(src, db):
        for value in group["values"]:
            if value["supported"]:
                result.setdefault(value["label"], value["unit"])
    return list(result.items())


def has_data(src, db, m) -> bool:
    return any(r.value is not None for r in stored_readings(src, db, m)) or any(
        r.value is not None for r in src.readings(db, m)
    )


_COL_X = [1.8 + 0.19 + sum(WIDTHS[:i]) for i in range(len(WIDTHS))]
PREVIEW_MAX_PAGES = 30


def _at(top, left, text, cls="", size=None, extra=""):  # noqa: PLR0913
    style = (
        f"top:{top:.3f}cm;left:{left:.3f}cm;"
        + (f"font-size:{size}pt;" if size else "")
        + extra
    )
    return f"<div class='{cls}' style='{style}'>{html.escape(text)}</div>"


def _picture_box(m, cfg, n_limits, db=""):  # noqa: PLR0913
    pic = find_picture(cfg.picture_dir, m.no, m.db)
    if not pic:
        return "<div class=ph style='top:2.33cm'>［测点图位置］</div>"
    if pic.suffix.lower() in (".tif", ".tiff"):
        return "<div class=ph style='top:2.33cm'>［TIF 图片无法在此预览，不影响报告输出］</div>"
    try:
        from docx.image.image import Image as DocxImage

        upright = upright_picture(pic)
        img = (
            DocxImage.from_blob(upright)
            if upright
            else DocxImage.from_file(str(pic))
        )
        w, h = BOX_W, BOX_W * img.px_height / img.px_width
        if h > BOX_H:
            w, h = w * BOX_H / h, BOX_H
    except Exception:  # noqa: BLE001
        return "<div class=ph style='top:2.33cm'>［测点图无法读取，请重新上传］</div>"
    return (
        f"<img src='/picture?m={urllib.parse.quote(m.no)}&db={urllib.parse.quote(db or '')}' style='left:{(17.4 - w) / 2:.3f}cm;"
        f"top:{(BOX_H - h) / 2:.3f}cm;width:{w:.3f}cm;height:{h:.3f}cm'>"
    )


WARN_HTML = '<span style=\'color:#f5a600;font-family:"Segoe UI Symbol","Apple Symbols",sans-serif\'>\u26a0</span>'
END_TOP = 25.95


def _end_lines(y0):
    return "".join(
        _at(y0 + 0.76 * i, 1.8, line, "end") for i, line in enumerate(END_LINES)
    )


def preview_data(f, now=None, trial: bool = False):
    sel, problem = selection(f)
    if sel is None:
        return {
            "html": f"<div class=hint>{html.escape(problem)}</div>",
            "total": 0,
            "text": problem,
            "warn": False,
            "per": {},
        }
    devices, items, decimals, every, thresholds = sel
    cfg = load_report()
    title = (
        ui_settings.clean_title(f.get("title", [""])[0])
        if "title" in f
        else ui_settings.load()["title"]
    )
    stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")  # noqa: TID251
    sheets, per = [], {}
    for i, (m, readings) in enumerate(devices):  # noqa: PLR1702
        th = th_of(thresholds, m.no)
        limits = limit_lines(th, decimals)
        rows = table_rows(readings, items, decimals, every, th)
        hs = row_heights(rows)
        counts, alone = paginate_device(
            len(rows), len(limits), i == len(devices) - 1, box=True, heights=hs
        )
        per[m.no] = len(counts) + (1 if alone else 0)
        dense = len(rows) > 30
        pitch, y_first, y_next, _ = _GEOM[dense]
        size = 8.5 if dense else 9
        shown = rows or [["（这台设备没有测量结果）", "", "", "", "", ""]]
        k = 0
        for pi, c in enumerate(counts):
            parts = []
            if pi == 0:
                y = y_first + 0.504 * len(limits)
                tsize, tlines = title_lines(title)
                parts += [
                    f"<div class=ttl style='font-size:{tsize:g}pt{f';top:{2.5 + li * _line_tw(tsize) / 567:.3f}cm' if li else ''}'>{html.escape(line)}</div>"
                    for li, line in enumerate(tlines)
                ]
                isize, ilines = info_lines(info_text(m))
                parts += [
                    _at(
                        3.53 + li * _line_tw(isize) / 567,
                        1.8,
                        line,
                        size=f"{isize:g}",
                    )
                    for li, line in enumerate(ilines)
                ]
                box = _picture_box(
                    m, cfg, len(limits), f.get("db", [""])[0]
                ) + "".join(
                    f"<div class=lim style='top:{5.07 + 0.504 * j:.3f}cm'>{html.escape(line)}</div>"
                    for j, line in enumerate(limits)
                )
                parts.append(
                    f"<div class=box style='height:{5.5 + 0.504 * max(len(limits) - 1, 0) if limits else 5.02:.3f}cm'>{box}</div>"
                )
                parts += [
                    _at(y - 0.66, x, col, "th") for x, col in zip(_COL_X, COLS)
                ]
                parts.append(
                    f"<div class=rule style='top:{y - 0.27:.3f}cm'></div>"
                )
            else:
                y = y_next
            for ri, r in enumerate(shown[k : k + c]):
                h = hs[k + ri] if rows else pitch
                mid = y - pitch / 2 + h / 2
                for j, (x, v) in enumerate(zip(_COL_X, r)):
                    if not v:
                        continue
                    sz = size - (1 if j == 1 else 0)
                    lines = wrap_text(v, WIDTHS[j], sz) if rows else [v]
                    step = _line_tw(sz) / 567
                    for li, line in enumerate(lines):
                        parts.append(
                            _at(
                                mid - 0.16 + (li - (len(lines) - 1) / 2) * step,
                                x,
                                line,
                                size=sz,
                            ).replace(WARN, WARN_HTML)
                        )
                y += h
            k += c
            if i == len(devices) - 1 and pi == len(counts) - 1 and not alone:
                parts.append(_end_lines(END_TOP))
            sheets.append(parts)
        if alone:
            sheets.append([_end_lines(END_TOP)])
    total = len(sheets)
    out = []
    for n, parts in enumerate(sheets[:PREVIEW_MAX_PAGES], 1):
        head = (
            _at(0.93, 1.8, f"第 {n} 页", "hd")
            + _at(1.32, 1.8, "打印时间：" + stamp, "hd")
            + _at(
                1.69,
                1.8,
                "数据来源：SPM Condmaster Ruby" + (TRIAL_MARK if trial else ""),
                "hd",
            )
        )
        out.append(f"<div class=sheet data-n={n}>{head}{''.join(parts)}</div>")
    if total > PREVIEW_MAX_PAGES:
        out.append(
            f"<div class=hint style='margin:20px 0'>预览仅显示前 {PREVIEW_MAX_PAGES} 页，其余 {total - PREVIEW_MAX_PAGES} 页未显示</div>"
        )
    warn = total > PAGE_WARN
    text = f"超过 {PAGE_WARN} 页，打印前请确认" if warn else ""
    return {
        "html": "".join(out),
        "total": total,
        "text": text,
        "warn": warn,
        "per": per,
    }


def _db_section(src, db, form, role):  # noqa: PLR0913
    form = form or {}
    chosen_m = set(form.get("machine", [])) if form.get("machine") else None
    chosen_i = (
        set(form.get("item", [])) if form.get("item") else set(DEFAULT_ITEMS)
    )
    pic_dir = load_report().picture_dir
    machines = src.list_machines(db) if db else []

    def device_row(m):
        ok = has_data(src, db, m)
        tick = (m.no in chosen_m) if chosen_m is not None else ok
        no = html.escape(m.no)
        pic = find_picture(pic_dir, m.no, db)
        if role != "admin":
            thumb = ""
        elif pic and pic.suffix.lower() in SHOWABLE:
            thumb = (
                f"<em class='thumb has' data-no='{no}' title=换测点图 "
                f"style=\"background-image:url('/picture?m={urllib.parse.quote(m.no)}&db={urllib.parse.quote(db or '')}')\"></em>"
            )
        else:
            thumb = f"<em class='thumb{' has' if pic else ''}' data-no='{no}' title={'换测点图' if pic else '选测点图'}>{'图' if pic else '＋'}</em>"
        return (
            f"<label class='ck{'' if ok else ' off'}'><input type=checkbox name=machine value='{no}'"
            f"{' checked' if tick and ok else ''}{'' if ok else ' disabled'}>{no}　{html.escape(m.name)}"
            f"<span data-m='{no}'>{'' if ok else '无数据'}</span>{thumb}</label>"
        )

    groups = {}
    for m in machines:
        groups.setdefault(m.group or "", []).append(m)
    if any(groups):
        mrows = "".join(
            f"<div class=grp><em class=tw></em><input type=checkbox class=gck title=整组勾选>"
            f"<b>{html.escape(g or '未分组')}</b><span class=gn></span></div>"
            f"<div class=gbody>{''.join(device_row(m) for m in ms)}</div>"
            for g, ms in groups.items()
        )
    else:
        empty = (
            "未连接数据库"
            if getattr(src, "not_connected", False)
            else "当前数据库中没有设备"
        )
        mrows = (
            "".join(device_row(m) for m in machines)
            or f"<div class=cap>{empty}</div>"
        )
    irows = ""
    from spm_report.measurement_catalog import display_groups

    for group in display_groups(measurement_catalog(src, db)):
        tech, values = group["name"], group["values"]
        count = f"（{len(values)} 项）" if values else f"（{group['reason']}）"
        setups = "、".join(
            s
            for s in group["setups"]
            if not _echoes_group(s, tech, [v["label"] for v in values])
        )
        setups = (
            f" <small style='color:#86868b'>{html.escape(setups)}</small>"
            if setups
            else ""
        )
        irows += f"<div class=cap><b>{html.escape(tech)}</b> <span>{count}</span>{setups}</div>"
        if not values:
            continue
        boxes = []
        for value in values:
            lb, supported = value["label"], value["supported"]
            why = f"（{value['reason']}）" if not supported else ""
            boxes.append(
                f"<label class='ck{'' if supported else ' off'}'><input type=checkbox name=item value='{html.escape(lb)}'"
                f"{' checked' if supported and lb in chosen_i else ''}{'' if supported else ' disabled'}>"
                f"{html.escape(value.get('short') or lb)}{html.escape(why)}</label>"
            )
        irows += f"<div class=two>{''.join(boxes)}</div>"
        if group["reason"]:
            irows += f"<div class=cap>{html.escape(group['reason'])}</div>"
    if not irows:
        irows = (
            "<div class=cap>"
            + (
                "未连接数据库"
                if getattr(src, "not_connected", False)
                else "当前数据库未配置测量技术"
            )
            + "</div>"
        )
    return mrows, irows


def main_page(  # noqa: PLR0913
    user, msg: str = "", link: str = "", decimals: int = 2, form=None
) -> bytes:
    name, role = user
    src = STATE["source"]
    dbs = src.list_databases()
    if form is None:
        form = quick.last(name)
        if form.get("db", [""])[0] not in dbs:
            form = {}
    if role == "admin":
        db = form.get("db", [""])[0] or ui_settings.report_db()
        if db not in dbs:
            db = dbs[0] if dbs else ""
    else:
        db, why = operator_db()
        if form.get("db", [""])[0] != db:
            form = {}
        msg = msg or why
    opts = "".join(
        f"<option value='{html.escape(d)}'{' selected' if d == db else ''}>{html.escape(d)}</option>"
        for d in dbs
    )
    d_from, d_to = form.get("date_from", [""])[0], form.get("date_to", [""])[0]
    ranged = bool(d_from or d_to)
    with_time = bool(form.get("with_time", [""])[0])
    t_from, t_to = form.get("time_from", [""])[0], form.get("time_to", [""])[0]
    fmt_pdf = form.get("fmt", [""])[0] == "pdf"
    outdir = form.get("outdir", [""])[0] or str(STATE["settings"].output_dir)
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
    mrows, irows = _db_section(src, db, form, role)
    ui = ui_settings.load()
    th_rows = ""
    for label, unit in ITEMS:
        th = ui["thresholds"].get(label, {})
        cells = "".join(
            f"<td><input type=text name='th|{html.escape(label)}|{lv}' "
            f"value='{'' if th.get(lv) is None else f'{th[lv]:g}'}'></td>"
            for lv in ui_settings.LEVELS
        )
        th_rows += f"<tr><td>{html.escape(label)}</td>{cells}</tr>"
    cards_js = json.dumps(quick.load(), ensure_ascii=False).replace(
        "</", "<\\/"
    )
    th_all = dict(ui_settings.device_map(ui, db), **{"": ui["thresholds"]})
    sel0 = " selected" if decimals == 0 else ""
    admin = " · <a href=/admin>账号管理</a>" if role == "admin" else ""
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
    if role == "admin":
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
                if role == "admin"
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
                if role == "admin"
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
<label class=ck><input type=radio name=period value=latest{"" if ranged else " checked"}>只一条最新值</label>
<div class=ck><label><input type=radio name=period value=range{" checked" if ranged else ""}>时间段</label><label class=sw>带时间<input type=checkbox class=swi name=with_time value=1{" checked" if with_time else ""}></label></div>
<div class=dates id=dates><input type=text class=dt name=date_from placeholder=yyyy/mm/dd maxlength=10 autocomplete=off value='{html.escape(show_day(d_from))}'><input type=text class=tm name=time_from placeholder=00:00 autocomplete=off value='{html.escape(t_from)}'><span>–</span><input type=text class=dt name=date_to placeholder=yyyy/mm/dd maxlength=10 autocomplete=off value='{html.escape(show_day(d_to))}'><input type=text class=tm name=time_to placeholder=00:00 autocomplete=off value='{html.escape(t_to)}'></div>
</details>
<details open><summary><b>测量值（可勾选）</b><span id=s_i></span></summary><div id=itembox>{irows}</div></details>
{outsec}
{settings}
{done}</div>
<div id=warn></div>
<div class=foot><div id=pages>共 – 页</div><button type=button class=b id=prbtn>打印</button><button class=go id=gobtn autocomplete=off>生成报告</button></div></form>
<script>
(function () {{
  var form = document.querySelector('form.side'), pv = document.getElementById('preview'), pager = document.getElementById('pager'), timer, total = 0;
  function $(id) {{ return document.getElementById(id); }}
  function fit() {{
    var z = Math.min(1, (pv.clientWidth - 48) / 794);
    pv.querySelectorAll('.sheet').forEach(function (s) {{ s.style.zoom = z; }});
    pager.style.left = (pv.clientWidth / 2) + 'px';
  }}
  function where() {{
    var r = pv.getBoundingClientRect(), cur = 0, top = r.top + r.height / 2;  // 占住预览中间的那一页（11-24 19:46：页上「第 3 页」，底部却说第 2 页）
    pv.querySelectorAll('.sheet').forEach(function (s) {{ if (s.getBoundingClientRect().top <= top) cur = +s.dataset.n; }});
    pager.style.display = total ? '' : 'none';
    pager.textContent = '第 ' + Math.max(cur, 1) + ' 页，共 ' + total + ' 页';
  }}
  function period() {{
    var ranged = form.period.value === 'range';
    $('dates').className = 'dates' + (ranged ? '' : ' dim');
    var timed = form.with_time.checked;
    form.date_from.disabled = form.date_to.disabled = form.with_time.disabled = !ranged;
    form.querySelectorAll('.dates .tm').forEach(function (t) {{ t.style.display = timed ? '' : 'none'; t.disabled = !ranged || !timed; }});
    $('s_t').textContent = ranged && (form.date_from.value.trim() || form.date_to.value.trim()) ? '时间段内每一次' : '只一条最新值';
  }}
  function groups() {{
    form.querySelectorAll('.grp').forEach(function (g) {{
      var body = g.nextElementSibling, all = body.querySelectorAll('input[name=machine]').length,
          can = body.querySelectorAll('.ck:not(.off) input[name=machine]').length,
          on = body.querySelectorAll('input[name=machine]:checked').length, box = g.querySelector('.gck');
      box.checked = on > 0 && on >= can; box.indeterminate = on > 0 && on < can;
      g.querySelector('.gn').textContent = on && on < all ? '勾了 ' + on + ' / ' + all + ' 台' : all + ' 台';
    }});
  }}
  function tickAll(root, on) {{
    root.querySelectorAll((on ? '.ck:not(.off) ' : '') + 'input[name=machine]').forEach(function (b) {{ b.checked = on; }});
  }}
  var devFail = false, devReason = '', DEV_FAIL = '无法读取设备列表，请检查数据库连接', NO_DEV ='{"未连接数据库" if getattr(src, "not_connected", False) else "当前数据库中没有设备"}';
  var showNo = 0;
  function show() {{
    var no = ++showNo;   // 只认最后一次预览
    period(); groups();
    $('s_m').textContent = '已选 ' + form.querySelectorAll('input[name=machine]:checked').length + ' 台';
    $('s_i').textContent = '已选 ' + form.querySelectorAll('input[name=item]:checked').length + ' 个';
    fetch('/preview', {{method: 'POST', body: new URLSearchParams(new FormData(form))}})
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        if (no !== showNo) return;
        var none = !devFail && !form.querySelector('input[name=machine]');   // 这个库是空的：说清楚，不让点生成（用户 11-01）
        if (none) $('gobtn').disabled = true;
        total = d.total;
        pv.innerHTML = none ? '<div class=hint>' + NO_DEV + '</div>' : d.html;
        $('pages').textContent = devFail ? (devReason || DEV_FAIL) : none ? NO_DEV : d.total ? '共 ' + d.total + ' 页' : d.text;
        $('pages').className = d.warn || devFail ? 'err' : '';
        $('warn').textContent = d.warn ? d.text : '';
        form.querySelectorAll('span[data-m]').forEach(function (s) {{
          if (s.textContent !== '无数据') s.textContent = d.per[s.dataset.m] ? d.per[s.dataset.m] + ' 页' : '';
        }});
        fit(); where();
      }})
      .catch(function () {{ if (no === showNo) $('pages').textContent = '预览加载失败，请稍后重试'; }});
  }}
  function later() {{ clearTimeout(timer); timer = setTimeout(show, 250); }}
  var picker = $('picker'), picNo = '';
  form.querySelectorAll('.grp').forEach(function (g) {{   // 没勾设备的现场先折起来
    if (!g.nextElementSibling.querySelector('input[name=machine]:checked')) g.classList.add('c');
  }});
  form.addEventListener('click', function (e) {{
    var t = e.target;
    if (t.classList.contains('thumb')) {{                  // 点小方格：选这台设备的测点图，不离开这个窗口
      e.preventDefault(); picNo = t.dataset.no; picker.value = ''; picker.click(); return;
    }}
    if (t.id === 'all') {{
      e.preventDefault();
      tickAll(form, form.querySelectorAll('.ck:not(.off) input[name=machine]:not(:checked)').length > 0); later(); return;
    }}
    if (t.classList.contains('gck')) {{ tickAll(t.parentNode.nextElementSibling, t.checked); later(); return; }}
    var g = t.closest('.grp');
    if (g) g.classList.toggle('c');
    if (t.type === 'date' || t.type === 'time') {{ try {{ t.showPicker(); }} catch (err) {{}} }}
  }});
  picker.addEventListener('change', function () {{
    if (!picker.files.length) return;
    var fd = new FormData(), no = picNo;
    fd.append('machine', no); fd.append('db', $('dbsel').value); fd.append('picture', picker.files[0]);
    fetch('/pictures/upload', {{method: 'POST', body: fd, headers: {{'X-Inline': '1'}}}})
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        if (!d.ok) {{ $('warn').textContent = d.text; return; }}
        form.querySelectorAll('.thumb').forEach(function (t) {{
          if (t.dataset.no !== no) return;
          t.className = 'thumb has'; t.title = '换测点图';
          t.textContent = d.show ? '' : '图';
          t.style.backgroundImage = d.show ? "url('/picture?m=" + encodeURIComponent(no) + "&db=" + encodeURIComponent($('dbsel').value) + "&t=" + Date.now() + "')" : '';
        }});
        show();
      }})
      .catch(function () {{ $('warn').textContent = '图片上传失败，请重试'; }});
  }});
  var loadNo = 0;
  function loadDevices() {{   // 选定数据库：刷出这个库的设备和测量值（客户 10-31）
    var box = $('devbox'); if (!box) return;
    var no = ++loadNo;   // 连着切库时只认最后一次
    devFail = false; devReason = '';
    $('gobtn').disabled = true;   // 刷新完才能生成：否则勾的是旧库的设备（用户 11-01）
    $('pages').textContent = '正在刷新设备…';
    fetch('/devices', {{method: 'POST', body: new URLSearchParams(new FormData(form))}})
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        if (no !== loadNo) return;
        if (d.text) {{ devFail = true; devReason = d.text; tickAll(form, false); show(); return; }}
        $('gobtn').disabled = false;
        if ($('dbname')) $('dbname').textContent = $('dbsel').value;
        $('devbox').innerHTML = d.devices;
        if ($('itembox')) $('itembox').innerHTML = d.items;
        if (d.th_all && $('thall')) {{ $('thall').value = d.th_all; $('thall').dispatchEvent(new Event('reload')); }}
        $('selection_db').value = $('dbsel').value;
        form.querySelectorAll('.grp').forEach(function (g) {{
          if (!g.nextElementSibling.querySelector('input[name=machine]:checked')) g.classList.add('c');
        }});
        show();
      }})
      .catch(function () {{
        if (no !== loadNo) return;
        devFail = true; devReason = DEV_FAIL;
        tickAll(form, false);
        $('pages').textContent = DEV_FAIL;
        show();
      }});
  }}
  window.addEventListener('pageshow', function () {{ $('gobtn').disabled = !form.querySelector('input[name=machine]:not(:disabled)'); }});  // 浏览器恢复页面时不留着禁用，真生成时服务端还会把关
  var dbgo = $('dbgo'); if (dbgo) dbgo.addEventListener('click', loadDevices);
  var dbsel = $('dbsel'); if (dbsel) dbsel.addEventListener('change', loadDevices);
  form.querySelectorAll('.dates .dt').forEach(function (d) {{   // 离开日期框：整理成 yyyy/mm/dd（11-28）
    d.addEventListener('change', function () {{
      var v = d.value.trim(), m = /^(\d{{4}})(\d{{2}})(\d{{2}})$/.exec(v) || /^(\d{{4}})[\/.-](\d{{1,2}})[\/.-](\d{{1,2}})$/.exec(v);
      if (m) d.value = m[1] + '/' + ('0' + m[2]).slice(-2) + '/' + ('0' + m[3]).slice(-2);
    }});
  }});
  form.addEventListener('change', later);
  form.addEventListener('input', later);
  $('pickdir').addEventListener('click', function () {{   // 客户 11-09：保存位置可选
    fetch('/pickdir', {{method: 'POST', body: new URLSearchParams({{dir: $('outdir').value}})}}).then(function (r) {{ return r.json(); }})
      .then(function (d) {{ if (d.dir) $('outdir').value = d.dir; else if (d.text) window.spmToast(d.text); }});
  }});
  $('prbtn').addEventListener('click', function () {{   // 客户 11-09：一键打印到选的打印机
    var b = $('prbtn'), status = $('printstatus');
    function result(text, ok) {{ status.hidden = false; status.className = 'done ' + (ok ? 'ok' : 'err'); status.textContent = text; status.scrollIntoView({{block: 'nearest'}}); }}
    b.disabled = true; result('正在生成并打印…', true); window.spmToast('正在生成并打印…');
    fetch('/print', {{method: 'POST', body: new URLSearchParams(new FormData(form))}}).then(function (r) {{ return r.json(); }})
      .then(function (d) {{ b.disabled = false; result(d.text, d.ok); window.spmToast(d.text, d.file ? '打开' : '', d.file ? function () {{
        fetch('/open', {{method: 'POST', body: new URLSearchParams({{f: d.file}})}}); }} : null); }})
      .catch(function () {{ b.disabled = false; result('打印失败：程序无响应，请重试', false); window.spmToast('打印失败：程序无响应，请重试'); }});
  }});
  form.addEventListener('change', function (e) {{ if (e.target.name === 'fmt') $('s_o').textContent = e.target.value === 'pdf' ? 'PDF' : 'Word'; }});
  var tt = $('title');   // 客户 11-09：表头空白时红字提醒（空白也能生成）
  if (tt) tt.addEventListener('input', function () {{ $('titlewarn').hidden = !!tt.value.trim(); }});
  window.addEventListener('resize', fit);
  pv.addEventListener('scroll', where);
  show();
}})();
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
    src = STATE["source"]
    dbs = src.list_databases()
    db = dbs[0] if dbs else ""
    folder = load_report().picture_dir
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


def admin_page(  # noqa: PLR0913
    user,
    msg: str = "",
    error: str = "",
    edit: str = "",
    sudo: bool = False,
    ask: bool = False,
    pending=None,
    dialog_error: str = "",
    values=None,
) -> bytes:
    users = auth.load()["users"]
    esc = html.escape
    values = values or {}
    rows = ""
    for n, u in users.items():
        me = n == user[0]
        role = ("管理员" if u.get("role") == "admin" else "操作员") + (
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
                f"{drop}<a class=b href=/admin>取消</a><button class=go>保存</button></form></div>"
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
            f"<input type=password name=password placeholder='密码（至少 6 位）' autocomplete=new-password>"
            f"<select name=trial title=账号类型><option value=''>正式</option>"
            f"{''.join(f'<option value={d}>试用 {d} 天</option>' for d in TRIAL_CHOICES)}</select>"
            f"<a class=b href=/admin>取消</a><button class=go>添加</button></form></div>"
        )
    else:
        rows += "<div class='ar new'><span class=act><a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div>"
    dialog = ""
    if pending:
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
        dialog = (
            f"<div class=ovl><form class=dlg method=post action='{esc(path)}'><b>身份验证</b>"
            f"<p>{what}，请输入您的密码。</p>{derr}{hidden}"
            f"<input type=password name=confirm_pw placeholder=你的密码 autocomplete=current-password autofocus>"
            f"<div class=bt><a class=b href=/admin>取消</a><button class=go>确认</button></div></form></div>"
        )
    badge = (
        "<div class=badge>身份已验证 · 2 小时内无需重复验证</div>"
        if sudo
        else ""
    )
    return page(
        f"""{_topbar(user, "账号管理")}<div class='wrap acc'>{_notes(msg, error)}
<h2>账号</h2>{badge}<div class=card>{rows}</div>
<p class='note muted'>管理员：生成报告、修改设置、管理账号。操作员：仅可生成报告。</p></div>{dialog}""",
        "账号管理",
    )


DB_TESTED = {}


def _db_values(f, keep_password: str = "") -> dict:
    one = lambda k: f.get(k, [""])[0].strip()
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


def db_page(  # noqa: PLR0913
    user,
    values=None,
    msg: str = "",
    error: str = "",
    found=None,
    tested: bool = False,
) -> bytes:
    s = STATE["settings"]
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


def save_admin_settings(f) -> dict:
    ui = ui_settings.load()
    th = form_thresholds(f)
    ui["title"] = ui_settings.clean_title(f.get("title", [""])[0])
    ui["thresholds"] = th.glob
    shown = f.get("selection_db", f.get("db", [""]))[
        0
    ]  # 换库时表里还是上一个库的限值，存回那个库
    ui["db_device_thresholds"][shown] = (
        th.per
    )  # device_thresholds 不动：旧版还读它
    ui_settings.save(ui)
    return ui


def make_report(user, f):
    sel, problem = selection(f)
    if sel is None:
        return None, problem
    devices, items, decimals, every, thresholds = sel
    now = datetime.datetime.now()  # noqa: TID251
    pdf = f.get("fmt", [""])[0] == "pdf"
    folder, problem = output.out_folder(
        f.get("outdir", [""])[0], STATE["settings"].output_dir
    )
    if folder is None:
        return None, problem
    out = output.target_path(
        folder, f.get("fname", [""])[0], ".pdf" if pdf else ".docx", now
    )
    word = out
    ui = save_admin_settings(f) if "title" in f else ui_settings.load()
    try:
        from spm_report.render_pdf import build_pdf

        renderer = build_pdf if pdf else build_report
        renderer(
            devices,
            load_report(),
            word,
            items=items,
            now=now,
            decimals=decimals,
            title=(
                "【演示数据】"
                if getattr(STATE["source"], "is_mock", False)
                else ""
            )
            + ui["title"],
            thresholds=thresholds,
            every=every,
            trial=_is_trial(user),
        )
    except PermissionError:
        return (
            None,
            f"无法保存到「{folder}」：同名文件已打开，或文件夹无写入权限",
        )
    made, key, k = STATE.setdefault("made", {}), out.name, 2
    while made.get(key, out) != out:
        key = f"{out.stem}~{k}{out.suffix}"
        k += 1
    made[key] = out
    pages = sum(
        n
        for _, n in estimate_report_pages(
            devices, load_report(), items, decimals, thresholds, every
        )
    )
    return (out, len(devices), pages, decimals), ""


def made_key(path: Path) -> str:
    return next(
        (k for k, v in STATE.get("made", {}).items() if v == path), path.name
    )


def made_file(name: str):
    if not name or name != os.path.basename(name):
        return None
    path = (
        STATE.get("made", {}).get(name) or STATE["settings"].output_dir / name
    )
    return (
        path
        if path.suffix.lower() in (".docx", ".pdf") and path.is_file()
        else None
    )


def print_file(path: str, printer: str = ""):
    if Path(path).suffix.lower() == ".pdf":
        from spm_report.pdf_print import print_pdf

        return print_pdf(path, printer)
    if not sys.platform.startswith("win"):
        return False, "请在 Windows 上打印"
    if printer:
        return output.print_to(path, printer)
    err = []

    def run():
        try:
            os.startfile(path, "print")  # noqa: S606
        except Exception as e:  # noqa: BLE001
            err.append(e)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(10)
    if th.is_alive():
        return False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击"
    if err:
        return False, "无法打印：未安装 Word 或 WPS，或未设置默认打印机"
    return True, ""


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        # 后台打开：电脑上没有能开 .docx 的软件时，startfile 会一直等「选择应用」窗口关掉，页面就卡着不回（无影真机 11-02）
        threading.Thread(target=_startfile, args=(path,), daemon=True).start()
        return
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
    except Exception:  # noqa: BLE001, S110
        pass


def _startfile(path: str) -> None:
    try:
        os.startfile(path)  # noqa: S606
    except Exception:  # noqa: BLE001, S110
        pass


FAULT = "程序出错了，这次操作没有完成。请重试；仍然出错，请将本机 desktop.log 交给供应商检查。"
# Routes the page's own script calls and reads as JSON.
JSON_ROUTES = (
    "/devices",
    "/estimate",
    "/preview",
    "/quick/save",
    "/quick/print",
    "/print",
    "/pickdir",
    "/open",
)


class Handler(BaseHTTPRequestHandler):
    activity: Any = None
    open_after = True
    print_after = True
    log_folder = (
        None  # where desktop.log goes; None = the desktop window's folder
    )
    _started = False

    def log_message(self, *args):
        pass

    def _tok(self):
        tok = cookies.SimpleCookie(self.headers.get("Cookie", "")).get("s")
        return tok.value if tok else ""

    def _user(self):
        user = SESSIONS.get(self._tok())
        if user and auth.check_access(user[0]):
            SESSIONS.pop(self._tok(), None)
            return None
        return user

    def _sudo(self) -> bool:
        return (
            SUDO.get(self._tok(), datetime.datetime.min)
            > datetime.datetime.now()  # noqa: TID251
        )

    def _send(self, body: bytes, status=200, headers=None):
        if self.command == "POST" and body.rstrip().endswith(b"</html>"):
            body = _back_to_get(self.path, body)
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self._started = True
        super().end_headers()

    def _json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def _pic_reply(  # noqa: PLR0913
        self, user, msg: str = "", error: str = "", show: bool = False
    ):
        if self.headers.get("X-Inline"):
            return self._send(
                json.dumps(
                    {"ok": not error, "text": error or msg, "show": show}
                ).encode("utf-8")
            )
        return self._send(pictures_page(user, msg=msg, error=error))

    def _form(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        ctype = self.headers.get("Content-Type", "")
        if ctype.startswith("multipart/form-data"):
            msg = BytesParser(policy=email.policy.default).parsebytes(
                b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + raw
            )
            form, files = {}, {}
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if part.get_filename():
                    files[name] = (
                        part.get_filename(),
                        part.get_payload(decode=True) or b"",
                    )
                else:
                    form.setdefault(name, []).append(part.get_content().strip())
            self.files = files
            return form
        self.files = {}
        form = urllib.parse.parse_qs(raw.decode("utf-8"))
        if "title" not in form and "title" in urllib.parse.parse_qs(
            raw.decode("utf-8"), keep_blank_values=True
        ):
            form["title"] = [""]
        return form

    def do_GET(self):
        self._guard(self._do_GET)

    def _fault(self, error):
        route = f"{self.command} {urllib.parse.urlparse(self.path).path}"
        try:
            from spm_report import desktop

            desktop.log_fault(
                self.log_folder or desktop.profile_dir(), route, error
            )
        except Exception:  # noqa: BLE001, S110
            pass
        if self._started:
            return  # the reply has begun; a second one would only corrupt it
        self._headers_buffer = []
        try:
            if self.headers.get("X-Inline") or (
                self.command == "POST"
                and urllib.parse.urlparse(self.path).path in JSON_ROUTES
            ):
                return self._json(
                    {
                        "ok": False,
                        "text": FAULT,
                        "warn": True,
                        "total": 0,
                        "per": {},
                        "html": f"<div class=hint>{html.escape(FAULT)}</div>",
                    }
                )
            return self._send(
                page(
                    f"<div class='wrap acc'><h2>程序出错</h2><div class=err>{html.escape(FAULT)}</div>"
                    "<p><a href=/>返回</a></p></div>"
                ),
                500,
            )
        except OSError:
            pass

    def _guard(self, fn):
        activity = self.activity
        self._started = False
        if activity is not None and not activity.enter():
            if self.command == "POST":
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
            return self._send(page("程序正在关闭，请稍候再打开。"), 503)
        try:
            return fn()
        except DbError as e:
            if self.headers.get("X-Inline"):
                return self._json(
                    {"ok": False, "text": f"无法连接到数据库：{e}"}
                )
            return self._send(_db_down_page(self._user(), str(e)), 503)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # the browser closed the connection: nothing to answer, not a fault of the app
        except Exception as e:  # noqa: BLE001
            return self._fault(e)
        finally:
            try:
                close = getattr(STATE.get("source"), "close", None)
                if close:
                    close()
            finally:
                if activity is not None:
                    activity.leave()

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
            if not (db or user[1] == "admin") or not _has_machine(
                STATE["source"], no, db
            ):
                return self._send(page("没有这张图"), 404)
            pic = find_picture(load_report().picture_dir, no, db)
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
        self._guard(self._do_POST)

    def _do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            f = self._form()
        except UnicodeDecodeError:
            return self._send(
                page("提交的内容无法识别，请刷新页面后重试。"), 400
            )
        if u.path == "/setup":
            if not auth.needs_setup():
                return self._send(login_page(ok="管理员密码已设置，请直接登录"))
            new, confirm = f.get("new", [""])[0], f.get("confirm", [""])[0]
            if len(new) < 6:
                return self._send(setup_page("密码长度至少 6 位"), 400)
            if new != confirm:
                return self._send(
                    setup_page("两次输入的密码不一致，请重新输入"), 400
                )
            auth.setup_admin(new)
            return self._send(
                login_page(ok="设置完成，请使用 admin 和新密码登录")
            )
        if u.path == "/forgot":
            new, confirm = f.get("new", [""])[0], f.get("confirm", [""])[0]
            cert = self.files.get("cert", ("", b""))[1]
            if not cert:
                return self._send(
                    forgot_page("请先选择供应商提供的重设证书"), 400
                )
            if new != confirm:
                return self._send(
                    forgot_page("两次输入的密码不一致，请重新输入"), 400
                )
            try:
                name = auth.reset_with_certificate(cert, new)
            except ValueError as e:
                return self._send(forgot_page(str(e)), 403)
            return self._send(
                login_page(ok=f"已重设，请用 {name} 和新密码登录")
            )
        if u.path == "/login":
            name, pw = (
                f.get("user", [""])[0].strip(),
                f.get("password", [""])[0],
            )
            role = auth.verify(name, pw)
            if not role:
                return self._send(
                    login_page(
                        "账号或密码错误。如浏览器自动填入了旧密码，请清空后重新输入。"
                    ),
                    401,
                )  # 浏览器会自动填已存的旧密码，网页关不掉（MDN），只能提示（真机 11-02）
            why = auth.check_access(name, first=True)
            if why:
                return self._send(login_page(why), 403)
            tok = secrets.token_urlsafe(16)
            SESSIONS[tok] = (name, role)
            try:
                body = main_page((name, role))
            except DbError as e:
                body = _db_down_page((name, role), str(e))
            return self._send(
                body,
                headers={
                    "Set-Cookie": f"s={tok}; HttpOnly; Path=/; Max-Age={KEEP_LOGIN_SECONDS}; SameSite=Strict"
                },
            )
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
        if u.path == "/devices":
            if f.get("db_problem"):
                return self._json(
                    {"devices": "", "items": "", "text": f["db_problem"][0]}
                )
            db = f.get("db", [""])[0]
            selection_db = f.get("selection_db", [db])[0]
            choices = (
                f
                if selection_db == db
                else {
                    k: v for k, v in f.items() if k not in ("machine", "item")
                }
            )
            try:
                devices, items = _db_section(
                    STATE["source"], db, choices, user[1]
                )
            except DbError as e:
                return self._json(
                    {
                        "devices": "",
                        "items": "",
                        "text": f"无法读取设备列表：{e}",
                    }
                )
            choose_db(user, db)
            out = {"devices": devices, "items": items}
            if user[1] == "admin":
                ui = ui_settings.load()
                out["th_all"] = json.dumps(
                    dict(
                        ui_settings.device_map(ui, db), **{"": ui["thresholds"]}
                    ),
                    ensure_ascii=False,
                )
            body = json.dumps(out, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path in ("/estimate", "/preview"):
            data = (
                estimate_text(f)
                if u.path == "/estimate"
                else preview_data(f, trial=_is_trial(user))
            )
            if u.path == "/preview":
                choose_db(user, f.get("db", [""])[0])
                quick.remember(user[0], f)
                if user[1] == "admin" and "title" in f:
                    save_admin_settings(f)
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/generate":
            choose_db(user, f.get("db", [""])[0])
            got, problem = make_report(user, f)
            if got is None:
                return self._send(main_page(user, problem, form=f))
            out, n_dev, pages, decimals = got
            if self.open_after:
                open_file(str(out))
            return self._send(
                main_page(
                    user,
                    f"已生成 {n_dev} 台设备的报告：{out.name}（预计 {pages} 页）",
                    made_key(out),
                    decimals,
                    form=f,
                )
            )
        if u.path == "/quick/save":
            try:
                cards = json.loads(f.get("cards", ["[]"])[0] or "[]")
            except ValueError:
                cards = None
            if not isinstance(cards, list):
                return self._json({"ok": False, "text": "保存失败，请重试"})
            return self._json({"ok": True, "cards": quick.save(cards)})
        if u.path == "/quick/print":
            cards = quick.load()
            i = f.get("i", [""])[0]
            if not i.isdigit() or int(i) >= len(cards):
                return self._json(
                    {"ok": False, "text": "该常用报告已删除，请刷新页面"}
                )
            card = cards[int(i)]
            cf = quick.card_form(card)
            if user[1] != "admin":
                db, why = operator_db()
                if not db:
                    return self._json(
                        {
                            "ok": False,
                            "text": f"「{card['name']}」未打印：{why}",
                        }
                    )
                cf["db"] = [db]
            db = cf["db"][0] if cf["db"] else ""
            here = (
                {m.no for m in STATE["source"].list_machines(db)}
                if db in STATE["source"].list_databases()
                else set()
            )
            gone = [no for no in cf["machine"] if no not in here]
            cf["machine"] = (
                [no for no in cf["machine"] if no in here]
                if here
                else cf["machine"]
            )
            if not cf["machine"]:
                return self._json(
                    {
                        "ok": False,
                        "text": f"「{card['name']}」中的设备在数据库「{db}」中均不存在",
                    }
                )
            cf["fmt"] = ["pdf"]
            shown = {}
            if card["period"] == "range":
                shown["range"] = {
                    k: show_day(cf[k][0]) for k in ("date_from", "date_to")
                }
                shown["range"].update(
                    {
                        k: cf.get(k, [""])[0]
                        for k in ("with_time", "time_from", "time_to")
                    }
                )
            got, problem = make_report(user, cf)
            if got is None:
                return self._json(
                    {
                        "ok": False,
                        "text": f"「{card['name']}」未打印：{problem}",
                        **shown,
                    }
                )
            out, n_dev, pages, _ = got
            ok, why = (
                print_file(str(out), f.get("printer", [""])[0])
                if self.print_after
                else (True, "")
            )
            note = (
                f"（{'、'.join(gone)} 已从数据库中移除，未打印）"
                if gone
                else ""
            )
            text = (
                f"已打印 {pages} 页 · {card['name']}"
                if ok
                else f"已生成 {pages} 页，没打印：{why}"
            ) + note
            return self._json(
                {
                    "ok": ok,
                    "text": text,
                    "file": made_key(out),
                    "pages": pages,
                    **shown,
                }
            )
        if u.path == "/print":
            choose_db(user, f.get("db", [""])[0])
            pf = {
                k: v
                for k, v in f.items()
                if k not in ("fmt", "fname", "outdir")
            }
            pf["fmt"] = ["pdf"]
            got, problem = make_report(user, pf)
            if got is None:
                return self._json({"ok": False, "text": f"没打印：{problem}"})
            out, n_dev, pages, _ = got
            ok, why = (
                print_file(str(out), f.get("printer", [""])[0])
                if self.print_after
                else (True, "")
            )
            return self._json(
                {
                    "ok": ok,
                    "file": made_key(out),
                    "pages": pages,
                    "text": f"已打印 {pages} 页（{n_dev} 台设备）"
                    if ok
                    else f"已生成 {pages} 页，没打印：{why}",
                }
            )
        if u.path == "/pickdir":
            got, why = output.pick_folder(f.get("dir", [""])[0])
            return self._json({"ok": bool(got), "dir": got or "", "text": why})
        if u.path == "/open":
            name = os.path.basename(f.get("f", [""])[0])
            path = made_file(name)
            if not path or not name.lower().endswith((".docx", ".pdf")):
                return self._json({"ok": False, "text": "未找到该报告"})
            if self.open_after:
                open_file(str(path))
            return self._json({"ok": True})
        if u.path == "/pictures/upload":
            no = f.get("machine", [""])[0]
            fname, data = self.files.get("picture", ("", b""))
            ext = os.path.splitext(fname)[1].lower()
            if not _has_machine(STATE["source"], no, f.get("db", [""])[0]):
                return self._pic_reply(user, error="未找到该设备")
            if ext not in PICTURE_EXTS or not data:
                return self._pic_reply(
                    user, error="请选择图片文件（PNG、JPG、BMP、GIF、TIF）"
                )
            try:
                from docx.image.image import Image as DocxImage

                DocxImage.from_blob(data)
            except Exception:  # noqa: BLE001
                return self._pic_reply(user, error="该文件不是有效的图片")
            if len(data) > 15 * 1024 * 1024:
                return self._pic_reply(
                    user, error="图片超过 15 MB，请压缩后重试"
                )
            folder = load_report().picture_dir
            save_picture(folder, f.get("db", [""])[0], no, ext, data)
            return self._pic_reply(
                user, msg=f"{no} 的测点图已保存", show=ext in SHOWABLE
            )
        if u.path in ("/db/test", "/db/save"):
            if user[1] != "admin":
                return self._send(
                    page("仅管理员可修改数据库连接。<a href=/>返回</a>"), 403
                )
            from spm_report.sources import sql as sqlmod

            tested = DB_TESTED.get(self._tok())
            vals = _db_values(
                f,
                keep_password=(tested or {}).get("密码")  # pyright: ignore[reportArgumentType]
                if u.path == "/db/save" and tested
                else STATE["settings"].password,
            )
            if not vals["主机"]:
                return self._send(
                    db_page(user, vals, error="请输入服务器名称或 IP 地址")
                )
            if u.path == "/db/test":
                trial = dataclasses.replace(
                    STATE["settings"],
                    source="sql",
                    mode=vals["模式"],
                    host=vals["主机"],
                    port=vals["端口"],
                    auth=vals["登录方式"],
                    user=vals["账号"],
                    password=vals["密码"],
                    databases=[],
                    server=server_string(
                        vals["模式"], vals["主机"], vals["端口"]
                    ),
                )
                try:
                    found = sqlmod.test_connection(trial)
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
                        tested=True,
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
            save_db_settings(done_vals)
            DB_TESTED.pop(self._tok(), None)
            STATE["settings"] = load_settings()
            STATE["source"] = make_source(STATE["settings"])
            return self._send(
                db_page(user, msg="已保存。生成报告将使用此数据库连接。")
            )
        if u.path.startswith("/admin/"):  # noqa: PLR1702
            if user[1] != "admin":
                return self._send(
                    page("仅管理员可管理账号。<a href=/>返回</a>"), 403
                )
            one = lambda k: f.get(k, [""])[0]
            if u.path not in ("/admin/save", "/admin/delete", "/admin/adduser"):
                return self._send(page("没有这个页面"), 404)
            if not self._sudo():
                pw = one("confirm_pw")
                if pw and auth.verify(user[0], pw):
                    SUDO[self._tok()] = (
                        datetime.datetime.now()  # noqa: TID251
                        + datetime.timedelta(seconds=SUDO_SECONDS)
                    )
                else:
                    fields = {
                        k: one(k)
                        for k in ("name", "newname", "new", "password", "trial")
                        if k in f
                    }
                    return self._send(
                        admin_page(
                            user,
                            edit="+"
                            if u.path == "/admin/adduser"
                            else one("name"),
                            ask=u.path == "/admin/delete",
                            pending=(u.path, fields),
                            dialog_error="密码不对" if pw else "",
                            values=fields,
                        ),
                        403,
                    )
            done = lambda **kw: self._send(admin_page(user, sudo=True, **kw))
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
                if new and len(new) < 6:
                    return done(edit=name, error="密码长度至少 6 位")
                if newname and _bad_name(newname):
                    return done(edit=name, error=BAD_NAME)
                if newname and newname != name and newname in users:
                    return done(edit=name, error="该账号已存在")
                changed = []
                if new:
                    auth.set_password(name, new)
                    changed.append("密码")
                if newname and newname != name:
                    auth.rename(name, newname)
                    for t in [t for t, s in SESSIONS.items() if s[0] == name]:
                        del SESSIONS[t]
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
                for t in [t for t, s in SESSIONS.items() if s[0] == name]:
                    del SESSIONS[t]
                return done(msg=f"已删除 {name}")
            if u.path == "/admin/adduser":
                name, pw = one("name").strip(), one("password")
                if not name or len(pw) < 6:
                    return done(edit="+", error="请输入账号，密码长度至少 6 位")
                if _bad_name(name):
                    return done(edit="+", error=BAD_NAME)
                if name in users:
                    return done(edit="+", error="该账号已存在")
                days = one("trial")
                if days.isdigit() and int(days) in TRIAL_CHOICES:
                    auth.add_trial(name, pw, int(days))
                    return done(
                        msg=f"已添加试用账号 {name}（有效期 {days} 天，自首次登录起计算）"
                    )
                auth.set_password(name, pw, role="operator")
                return done(msg=f"已添加操作员 {name}")
        return self._send(page("没有这个页面"), 404)


def _back_to_get(path: str, body: bytes) -> bytes:
    p = urllib.parse.urlparse(path).path
    home = next(
        (
            h
            for h in ("/admin", "/db", "/pictures")
            if p == h or p.startswith(h + "/")
        ),
        "/",
    )
    js = f"<script>history.replaceState(null,'','{home}')</script>".encode()
    i = body.rfind(b"</body>")
    return (
        body[:i] + js + body[i:]
        if i >= 0
        else body.rstrip()[:-7] + js + b"</html>"
    )


def _db_down_page(user, why: str) -> bytes:
    fix = (
        " · <a href=/db>修改数据库连接</a>"
        if user and user[1] == "admin"
        else "（请联系管理员检查数据库连接）"
    )
    return page(
        f"<div class='wrap acc'><h2>无法连接到数据库</h2><div class=err>{html.escape(why)}</div><p><a href=/>重试</a>{fix}</p></div>"
    )


class NoLicense(SystemExit):
    def __init__(self, why: str):
        super().__init__(2)
        self.why = why


LAUNCHER_NAME = "打开报告.url"
PING = b"SPMReport-running"
PORT_FILE = "运行端口.txt"


def running_url(folder=None):
    f = Path(folder or ROOT) / PORT_FILE
    try:
        url = f"http://127.0.0.1:{int(f.read_text('utf-8').strip())}/"
        with urllib.request.urlopen(url + "ping", timeout=1.5) as r:
            return url if r.read() == PING else None
    except Exception:  # noqa: BLE001
        return None


def launcher_dirs():
    env = os.environ.get("SPM_LAUNCHER_DIR")
    if env:
        return [Path(env)]
    if os.name != "nt":
        return []
    up = os.environ.get("USERPROFILE")
    if up:
        return [Path(up) / "Desktop"]
    return [ROOT]


def write_launcher(url, dirs=None):
    written = []
    content = "[InternetShortcut]\nURL=%s\n" % url
    for d in dirs if dirs is not None else launcher_dirs():
        try:
            f = Path(d) / LAUNCHER_NAME
            # nosemgrep: state-file-written-in-place
            f.write_text(content, encoding="utf-8")
            written.append(f)
        except Exception:  # noqa: BLE001, S112
            continue
    return written


def serve(source_kind: str = "", port: int = 8765, open_browser: bool = True):
    from spm_report import license as lic

    ok, why = lic.check()
    print(why, flush=True)  # noqa: T201
    if not ok:
        raise NoLicense(why)
    STATE["settings"] = load_settings()
    STATE["source"] = make_source(STATE["settings"], source_kind)
    STATE["settings"].output_dir.mkdir(parents=True, exist_ok=True)
    if auth.needs_setup():
        print("第一次运行：请在浏览器里给管理员设一个密码", flush=True)  # noqa: T201
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print("打开浏览器：" + url, flush=True)  # noqa: T201
    try:
        from spm_report.atomic import write_atomic

        write_atomic(ROOT / PORT_FILE, str(port))
    except Exception:  # noqa: BLE001, S110
        pass
    for d in launcher_dirs():
        try:
            (Path(d) / LAUNCHER_NAME).unlink(missing_ok=True)
        except Exception:  # noqa: BLE001, S110
            pass
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    return httpd


def _safe_console():
    """Windows 控制台不是中文编码时（英文系统、输出重定向），打印中文会崩溃；改成 UTF-8。"""
    for st in (sys.stdout, sys.stderr):
        if st is None:  # 无窗口版（--windowed）没有控制台，print 自动不输出
            continue
        try:
            "测".encode(st.encoding or "ascii")
        except (UnicodeEncodeError, LookupError):
            try:
                st.reconfigure(  # pyright: ignore[reportAttributeAccessIssue]
                    encoding="utf-8", errors="replace", line_buffering=True
                )
            except Exception:  # noqa: BLE001, S110
                pass


def main(argv=None):
    _safe_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    url = running_url()
    if url:
        print("已经在运行，打开：" + url, flush=True)  # noqa: T201
        if not a.no_browser:
            webbrowser.open(url)
        return
    try:
        httpd = serve(a.source, a.port, not a.no_browser)
    except NoLicense as e:
        from spm_report import license as lic

        if not lic.notify(e.why):
            raise
        httpd = serve(a.source, a.port, not a.no_browser)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
