"""The style sheets of the web pages."""

from __future__ import annotations

CSS = """
*{box-sizing:border-box}
body{margin:0;font:16px/1.45 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;color:#262626;background:#ececec}
a{color:#bb2227;text-decoration:none}
#damaged{position:fixed;left:0;bottom:0;z-index:9;padding:6px 14px;font-size:15px;background:inherit}
:root{--err:#d70015}
:focus-visible{outline:2px solid #bb2227;outline-offset:2px}
::selection{background:#f8dadd;color:#262626}
input[type=text],input[type=password],input[type=date],select{font:inherit;background:#fff;border:0;border-radius:6px;padding:4px 9px;
 box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 1px 1px rgba(0,0,0,.12);min-height:25px;width:100%}
input[type=checkbox],input[type=radio]{accent-color:#bb2227;margin:0 8px 0 0;width:16px;height:16px;flex:none}
button,.b{font:inherit;background:#fff;color:#262626;border:0;border-radius:6px;padding:4px 16px;cursor:pointer;
 box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 1px 1px rgba(0,0,0,.12)}
button.go{background:#bb2227;color:#fff}
.muted{color:#6e6e6e}.err{color:var(--err)}.ok{color:#1f8a5b}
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
.line{display:flex;align-items:center;margin:0 0 8px 18px}.tw{flex:1;min-width:0;position:relative;display:flex}.inwarn{position:absolute;left:10px;top:50%;transform:translateY(-50%);color:var(--err);pointer-events:none}.line>label{width:81px;color:#3c3c3c;flex:none}
table.th{border-collapse:separate;border-spacing:4px;margin-left:14px}table.th th{font-weight:400;color:#6e6e6e;font-size:15px}
table.th input{width:76px;min-height:21px;padding:1px 6px;text-align:center}table.th td{vertical-align:baseline}.bad{box-shadow:0 0 0 1.5px var(--err)!important;background-color:color-mix(in srgb,var(--err) 5%,white)!important}.fieldmsg{color:var(--err);font-size:14px;line-height:19px;margin:4px 0 2px 18px}.q.bad .n{color:var(--err)}
.done{margin:10px 0 0;padding:8px 10px;background:#fff;border-radius:6px}
.foot{padding:12px 20px;display:flex;align-items:center;gap:10px;border-top:1px solid #d0d0d0}
#pages{margin-right:auto;font-size:17px;font-weight:600}#warn{padding:0 20px 8px;color:var(--err);font-size:15px}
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
body.login .okmsg{margin-top:14px;font-size:16px;background:rgba(31,138,91,.85);border-radius:6px;padding:5px 12px;text-align:center}body.login .tip{font-size:15px;opacity:.85;margin:-10px 0 14px;text-align:center}body.login .err,body.login .okmsg{width:max-content;max-width:min(640px,92vw);box-sizing:border-box;align-self:center}
.login form{display:flex;flex-direction:column;align-items:center}.login form .pwr{align-self:stretch;margin-top:0}body.login .err{margin-top:14px;font-size:16px;color:#bb2227;background:#fff;border-radius:6px;padding:5px 12px;text-align:center}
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
.b{display:inline-block;white-space:nowrap}.del{color:var(--err)}
.ar.ed{background:#fdf3f3;box-shadow:inset 0 0 0 1.5px #bb2227;border-radius:8px;flex-wrap:wrap}
.ar form{display:flex;gap:8px;align-items:center;flex:1;min-width:0}.ar form input[type=text]{width:150px;flex:none}
.ar form input[type=password]{flex:1;min-width:110px}.ar form .q{flex:1}.ar button{white-space:nowrap;flex:none}
.pwr{list-style:none;margin:10px 0 0;padding:0;font-size:14px;text-align:left}
.pwr li{margin:4px 0;display:flex;align-items:center;gap:8px}
.pwr li::before{content:'';width:9px;height:9px;border-radius:50%;border:2px solid #e8b931;flex:none}
.pwr li.ok{color:inherit}.pwr li.ok::before{background:#34a853;border-color:#34a853}
.ar .pwr{flex-basis:100%;display:flex;flex-wrap:wrap;gap:2px 18px;margin:2px 0 4px;color:#555;font-size:13px}.ar .pwr li{margin:0}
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
