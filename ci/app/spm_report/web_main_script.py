"""The script of the main page."""

from __future__ import annotations

import json

from spm_report.report_request import PERIOD_RANGE


def main_script(src) -> str:
    return rf"""<script>
(function () {{
  var form = document.querySelector('form.side'), pv = document.getElementById('preview'), pager = document.getElementById('pager'), timer, total = 0;
  function $(id) {{ return document.getElementById(id); }}  var RANGE = {json.dumps(PERIOD_RANGE)};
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
    var ranged = form.period.value === RANGE;
    $('dates').className = 'dates' + (ranged ? '' : ' dim');
    var timed = form.with_time.checked;
    form.date_from.disabled = form.date_to.disabled = form.with_time.disabled = !ranged;
    form.querySelectorAll('.dates .tm').forEach(function (t) {{ t.style.display = timed ? '' : 'none'; t.disabled = !ranged || !timed; }});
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
  var showNo = Date.now();   // counts up from the clock, so a reloaded page is above the old one
  function show() {{
    var no = ++showNo; period(); groups();   // 只认最后一次预览
    $('s_m').textContent = '已选 ' + form.querySelectorAll('input[name=machine]:checked').length + ' 台';
    $('s_i').textContent = '已选 ' + form.querySelectorAll('input[name=item]:checked').length + ' 个';
    var body = new URLSearchParams(new FormData(form)); body.append('seq', no);   // 服务器只存最新号的那一份
    fetch('/preview', {{method: 'POST', body: body}})
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        if (no !== showNo) return;
        var none = !devFail && !form.querySelector('input[name=machine]');   // 这个库是空的：说清楚，不让点生成（用户 11-01）
        if (none) $('gobtn').disabled = true;
        total = d.total; $('s_t').textContent = d.label;   // the server says which rows it prints
        pv.innerHTML = none ? '<div class=hint>' + NO_DEV + '</div>' : d.html;
        $('pages').textContent = devFail ? (devReason || DEV_FAIL) : none ? NO_DEV : d.total ? '共 ' + d.total + ' 页' : d.text;
        $('pages').className = d.warn || devFail || !d.total ? 'err' : '';   // 页数以外的话都是出了问题：同样红字
        $('warn').textContent = d.warn ? d.text : '';
        window.spmDateAlarm(d.period_problem || '');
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
        window.spmPicAlarm(no, d.ok ? '' : d.text); if (!d.ok) return;
        form.querySelectorAll('.thumb').forEach(function (t) {{
          if (t.dataset.no !== no) return;
          t.className = 'thumb has'; t.title = '换测点图';
          t.textContent = d.show ? '' : '图';
          t.style.backgroundImage = d.show ? "url('/picture?m=" + encodeURIComponent(no) + "&db=" + encodeURIComponent($('dbsel').value) + "&t=" + Date.now() + "')" : '';
        }});
        show();
      }})
      .catch(function () {{ window.spmPicAlarm(no, '图片上传失败，请重试'); }});
  }});
  var loadNo = 0;
  function loadDevices(choose) {{   // 刷出这个库的设备和测量值（客户 10-31）；只有按「选定」才把它定为操作员用的库，下拉框只是看
    var box = $('devbox'); if (!box) return;
    var no = ++loadNo;   // 连着切库时只认最后一次
    devFail = false; devReason = ''; var body = new URLSearchParams(new FormData(form)); if (!choose) body.set('peek', '1');
    $('gobtn').disabled = true;   // 刷新完才能生成：否则勾的是旧库的设备（用户 11-01）
    $('pages').textContent = '正在刷新设备…';
    fetch('/devices', {{method: 'POST', body: body}})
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
  var dbgo = $('dbgo'); if (dbgo) dbgo.addEventListener('click', function () {{ loadDevices(true); }});
  var dbsel = $('dbsel'); if (dbsel) dbsel.addEventListener('change', function () {{ loadDevices(false); }});
  form.querySelectorAll('.dates .dt').forEach(function (d) {{   // 离开日期框：整理成 yyyy/mm/dd（11-28）；认日子的是 window.spmDay，和服务器同一个读法
    d.addEventListener('change', function () {{
      var day = window.spmDay(d.value);
      if (day) d.value = day.getUTCFullYear() + '/' + ('0' + (day.getUTCMonth() + 1)).slice(-2) + '/' + ('0' + day.getUTCDate()).slice(-2);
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
}})();"""
