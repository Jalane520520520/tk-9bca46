"""A form that sends once (issue #98): a second press of → or Enter while the reply is
on its way is dropped. The server refuses the second use of a reset certificate, and the
browser showed that refusal in place of the first reply, which had reset the password."""

from __future__ import annotations

SUBMIT_ONCE = """<script>
(function () {
  var form = document.currentScript.closest('form');
  var go = form.querySelector('button');
  var sent = false;
  form.addEventListener('submit', function (e) {
    // the flag as well as disabled: typing while the reply is on its way makes the
    // password checklist enable the button again
    if (sent) { e.preventDefault(); return; }
    sent = true;
    go.disabled = true;
  });
  window.addEventListener('pageshow', function (e) {
    if (!e.persisted) return;
    // back from the reply: the page is usable again, and the checklist decides the button
    sent = false;
    go.disabled = false;
    form.querySelectorAll('input').forEach(function (box) {
      box.dispatchEvent(new Event('input'));
    });
  });
})();
</script>"""
