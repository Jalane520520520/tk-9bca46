"""The script of the quick-report cards."""

from __future__ import annotations

import json

from spm_report.dates import DAY_COMPACT, DAY_SPLIT
from spm_report.quick import MAX_CARDS
from spm_report.report_request import PERIOD_LATEST, PERIOD_RANGE
from spm_report.ui_settings import LIMIT_SHAPE, LIMIT_THOUSANDS

_SCRIPT = r"""
(function () {
  var form = document.querySelector('form.side'), Q = document.getElementById('qs');
  var RANGE = PERIOD_RANGE_JS, LATEST = PERIOD_LATEST_JS;   // the server's names of the two periods (report_request.py)
  var PR = '<svg viewBox="0 0 24 24" fill="#fff"><path d="M7 3h10v4H7zM5 8h14a2 2 0 0 1 2 2v6h-4v4H7v-4H3v-6a2 2 0 0 1 2-2zm4 7v3h6v-3z"/></svg>';
  function q(sel) { return [].slice.call(form.querySelectorAll(sel)); }
  function post(url, data) {
    return fetch(url, {method: 'POST', body: new URLSearchParams(data)}).then(function (r) { return r.json(); }); }
  // 提示条：一句话 + 一个动作（打开文件 / 撤销）
  var snack = document.createElement('div'); snack.className = 'snack'; snack.innerHTML = '<b></b><a></a>'; document.body.appendChild(snack);
  var st, act = null;
  snack.querySelector('a').onclick = function () { var f = act; snack.classList.remove('on'); if (f) f(); };
  window.spmToast = function (t, l, f) { toast(t, l, f); };
  var DAY_COMPACT = new RegExp('^' + DAY_COMPACT_PATTERN + '$'), DAY_SPLIT = new RegExp('^' + DAY_SPLIT_PATTERN + '$');   // the server's patterns (dates.py)
  window.spmDay = function (text) {   // a typed day as a Date (UTC midnight), or null: read the way the server reads it
    var t = String(text || '').trim(), m = DAY_COMPACT.exec(t) || DAY_SPLIT.exec(t);
    if (!m) return null;
    var y = +m[1], mo = +m[2], d = +m[3], dt = new Date(Date.UTC(y, mo - 1, d));
    return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d ? dt : null; };
  function toast(text, label, fn) {
    snack.querySelector('b').textContent = text; var a = snack.querySelector('a');
    a.textContent = label || ''; a.style.display = label ? '' : 'none'; act = fn || null;
    snack.classList.add('on'); clearTimeout(st); st = setTimeout(function () { snack.classList.remove('on'); }, 8000); }
  // 现在窗口里勾的
  function boxes() { return q('input[name=machine]'); }
  function ticked() { return boxes().filter(function (b) { return b.checked; }).map(function (b) { return b.value; }); }
  function snap() {
    var per = (q('input[name=period]:checked')[0] || {}).value || LATEST, s = {
      db: (form.querySelector('[name=db]') || {}).value || '', m: ticked(),
      items: q('input[name=item]:checked').map(function (b) { return b.value; }), period: per };
    if (form.decimals) s.decimals = form.decimals.value;
    if (per === RANGE) { s.from = form.date_from.value; s.to = form.date_to.value;
      if (form.with_time.checked) { s.with_time = true; s.time_from = form.time_from.value; s.time_to = form.time_to.value; } }
    return s; }
  function devName(no) {   // 设备行的字是「编号　名称」，默认名用名称（老员工认名字不认编号）
    var b = boxes().filter(function (x) { return x.value === no; })[0];
    var tn = b && b.nextSibling && b.nextSibling.nodeType === 3 ? b.nextSibling.textContent : no;
    return (tn.split('　')[1] || no).trim(); }
  function days(s) { var a = window.spmDay(s.from), b = window.spmDay(s.to); return !a || !b ? 1 : Math.max(Math.round((b - a) / 864e5), 0) + 1; }
  function defName(s) {   // 默认名 = 哪几台 + 和平时不一样的地方（测量值、时间段）
    var m = s.m, all = boxes().filter(function (b) { return !b.closest('.off'); }).map(function (b) { return b.value; });
    var dev = m.length === all.length && all.every(function (x) { return m.indexOf(x) >= 0; }) ? '全部设备'
      : m.length === 1 ? devName(m[0]) : m.length === 2 ? devName(m[0]) + '、' + devName(m[1]) : devName(m[0]) + '、' + devName(m[1]) + ' 等';
    var parts = [dev], it = s.items || DEF_ITEMS;
    if (it.slice().sort().join() !== DEF_ITEMS.slice().sort().join()) parts.push(it.length <= 2 ? it.join('、') : it.length + ' 个测量值');
    if (s.period === RANGE) parts.push('最近 ' + days(s) + ' 天');   // 点的时候按天数推到今天（定期出报告要最新的那一段）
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
  function cardProblem(c) {   // 以前存下的时间段打不出来：一打开页面就标红，不等点了才说
    if (c.period !== RANGE) return '';
    var a = window.spmDay(c.from), b = window.spmDay(c.to);
    if ((c.from && !a) || (c.to && !b)) return '日期格式无效，请删除后重新保存';
    return a && b && a > b ? '开始日期不能晚于结束日期，请删除后重新保存' : ''; }
  function draw(popIdx) {
    Q.innerHTML = ''; document.getElementById('qn').textContent = CARDS.length ? CARDS.length + ' 个' : '';
    if (!CARDS.length) Q.innerHTML = '<div class=empty>选择设备后点击「新建」保存为常用报告，之后可一键打印</div>';
    CARDS.forEach(function (c, i) {
      var d = row(c), clickT, why = cardProblem(c); d.dataset.i = i; if (i === popIdx) d.classList.add('pop'); Q.appendChild(d);
      if (why) { d.classList.add('bad'); d.title = why; d.querySelector('.n').textContent = '日期有误'; }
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
    q('input[name=period]').forEach(function (r) { r.checked = r.value === (c.period || LATEST); });
    if (form.decimals) form.decimals.value = c.decimals || '2';   // 以前存的没记位数，打出来是两位小数
    if (t) { form.with_time.checked = !!t.with_time;
      ['date_from', 'date_to', 'time_from', 'time_to'].forEach(function (k) { form[k].value = t[k]; }); }
    form.dispatchEvent(new Event('change')); }
  function printCard(c, i, d) {
    d.classList.add('busy'); if (c.period !== RANGE) applyCard(c);   // 时间段推到哪几天由服务器算，等它回话
    post('/quick/print', {i: i, printer: (form.querySelector('select[name=printer]') || {}).value || ''}).then(function (r) {
      d.classList.remove('busy'); if (r.range) applyCard(c, r.range);
      toast(r.text, r.file ? '打开 PDF' : '', r.file ? function () { post('/open', {f: r.file}); } : null); })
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
    var dm = document.querySelector('#dates + .fieldmsg'); if (s.period === RANGE && dm) return toast(dm.textContent);
    if (CARDS.length >= MAX_CARDS) return toast('常用报告最多 MAX_CARDS 个，请先删掉不用的再保存');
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
  var SHAPE = new RegExp('^' + LIMIT_SHAPE + '$'), THOUSANDS = new RegExp('^' + LIMIT_THOUSANDS + '$');   // the server's patterns (ui_settings.py)
  function num(text) {   // 空格子 null，认不出 undefined；1,000 分不清是一千还是一，不猜
    var v = text.normalize('NFKC').trim().replace(/−/g, '-').replace(/[。｡]/g, '.');
    if (v === '') return null;
    if (THOUSANDS.test(v)) return undefined;
    v = v.replace(/^([^,.]*),([^,.]*)$/, '$1.$2');
    return SHAPE.test(v) && isFinite(+v) ? +v : undefined; }
  var table = document.querySelector('table.th');
  function alarm(bad) {   // 第一个认不出的格子说一句；报告照旧用它上次的值
    var c = bad[0], p = c ? c.name.split('|') : [], text = c ? p[1] + ' ' + p[2] + '：请输入数字' + (c._last == null ? '' : '，报告仍使用上次的值 ' + c._last) : '';
    var el = window.spmAlarm(cells(), bad, table, text); if (el) el.scrollIntoView({block: 'nearest'}); }
  function readTable() { var o = {}, bad = []; cells().forEach(function (c) { var p = c.name.split('|'), v = num(c.value);
    if (v === undefined) { bad.push(c); v = c._last; }
    o[p[1]] = o[p[1]] || {}; if (v != null) o[p[1]][p[2]] = v; }); alarm(bad); return o; }
  function keep(c) { var v = num(c.value); if (v !== undefined) c._last = v; }
  function norm(o) { var out = {}; Object.keys(o || {}).sort().forEach(function (k) { var r = o[k] || {}, rr = {};
    LV.forEach(function (l) { if (r[l] != null) rr[l] = r[l]; }); if (Object.keys(rr).length) out[k] = rr; }); return JSON.stringify(out); }
  function fillTable(o) { cells().forEach(function (c) { var p = c.name.split('|'), v = ((o || {})[p[1]] || {})[p[2]]; c.value = v == null ? '' : v; keep(c); }); alarm([]); }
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
QUICK_JS = (
    _SCRIPT.replace(
        "MAX_CARDS", str(MAX_CARDS)
    )  # the server refuses at the same number
    .replace("PERIOD_RANGE_JS", json.dumps(PERIOD_RANGE))
    .replace("PERIOD_LATEST_JS", json.dumps(PERIOD_LATEST))
    .replace("DAY_COMPACT_PATTERN", json.dumps(DAY_COMPACT))
    .replace("DAY_SPLIT_PATTERN", json.dumps(DAY_SPLIT))
    .replace("LIMIT_SHAPE", json.dumps(LIMIT_SHAPE))
    .replace("LIMIT_THOUSANDS", json.dumps(LIMIT_THOUSANDS))
)
