"""The live checklist under a new-password box (issue #41): the 5 lines of the classic
rule, each green once the typed password meets it, and the form's button usable only
when all 5 are. Built from password_rule.RULES, the list the server refuses by."""

from __future__ import annotations

import html

from spm_report.password_rule import RULES


def checklist(box: str, can_be_empty: bool = False) -> str:
    """The list for the password box named `box`; `can_be_empty`: an empty box keeps
    the old password, so it does not lock the button."""
    lines = "".join(
        f"<li data-re='{html.escape(r.page_pattern)}'>{html.escape(r.label)}</li>"
        for r in RULES
    )
    empty_ok = " data-optional" if can_be_empty else ""
    return f"<ul class=pwr data-box='{html.escape(box)}'{empty_ok}>{lines}</ul>{SCRIPT}"


SCRIPT = """<script>
(function () {
  var list = document.currentScript.previousElementSibling;
  var scope = list.closest('.ar') || list.closest('form');
  var box = scope.querySelector('input[name=' + list.dataset.box + ']');
  var go = scope.querySelector('button.go') || scope.querySelector('button');
  var lines = list.querySelectorAll('li');
  function check() {
    var all = true;
    lines.forEach(function (li) {
      var ok = new RegExp(li.dataset.re, 'su').test(box.value);
      li.classList.toggle('ok', ok);
      all = all && ok;
    });
    go.disabled = !all && !(list.hasAttribute('data-optional') && box.value === '');
  }
  box.addEventListener('input', check);
  check();
})();
</script>"""
