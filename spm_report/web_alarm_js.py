"""How the page says a wrong entry: when it happens, at the box, in one look.

The box turns red and one red line sits right under its group: the limit table, the
date boxes, a device's picture. Loaded before the page's other scripts."""

ALARM_JS = r"""
(function () {
  window.spmAlarm = function (boxes, bad, after, text) {   // 错的框标红，紧跟 after 下面一行红字；text 为空就清掉
    boxes.forEach(function (b) { var on = !!text && bad.indexOf(b) >= 0; b.classList.toggle('bad', on);
      if (on) b.setAttribute('aria-invalid', 'true'); else b.removeAttribute('aria-invalid'); });
    var el = after.nextElementSibling; if (el && !el.classList.contains('fieldmsg')) el = null;
    if (!text) { if (el) el.remove(); return; }
    if (!el) { el = document.createElement('div'); el.className = 'fieldmsg'; el.setAttribute('role', 'alert'); after.after(el); }
    el.textContent = text; return el; };
  var dateProblem = '';
  function dateAlarm() {   // 时间段填错：离开日期框就在框下说（服务器的读法和原话），还在填时不打断
    var dates = document.getElementById('dates'); if (!dates) return;
    var boxes = [].slice.call(dates.querySelectorAll('input')), text = boxes.indexOf(document.activeElement) >= 0 ? '' : dateProblem;
    var dts = boxes.filter(function (b) { return b.classList.contains('dt'); }), tms = boxes.filter(function (b) { return b.classList.contains('tm'); });
    var unread = dts.filter(function (b) { return b.value.trim() && !window.spmDay(b.value); });
    window.spmAlarm(boxes, unread.length ? unread : /^(开始)?时间/.test(text) ? tms : dts, dates, text); }
  window.spmDateAlarm = function (problem) { dateProblem = problem; dateAlarm(); };   // 每次预览回来，服务器说时间段有没有问题
  document.addEventListener('focusout', function (e) { if (e.target.closest && e.target.closest('#dates')) setTimeout(dateAlarm, 0); });
  window.spmPicAlarm = function (no, text) {   // 测点图传不上：这台设备的图框标红，设备列表下面说原因（不插在两行设备中间）
    var thumbs = [].slice.call(document.querySelectorAll('.thumb')), list = document.getElementById('devbox');
    window.spmAlarm(thumbs, thumbs.filter(function (t) { return t.dataset.no === no; }), list, text ? no + ' 的测点图未保存：' + text : ''); };
})();
"""
