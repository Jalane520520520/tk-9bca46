"""POST routes: devices, preview, generate, quick reports, print, open."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import threading
from collections.abc import Iterator

from spm_report import output, quick, ui_settings, web_dbchoice, web_state
from spm_report.report_request import PERIOD_RANGE
from spm_report.roles import is_admin
from spm_report.sources import DbError
from spm_report.web_dbchoice import (
    choose_operators_db,
    operator_db,
)
from spm_report.web_form import (
    estimate_text,
    save_admin_settings,
)
from spm_report.web_handler import HandlerBase
from spm_report.web_main_page import main_page
from spm_report.web_preview import preview_data
from spm_report.web_report import (
    made_file,
    make_report,
    open_file,
    print_file,
)

_SAVE_ORDER = threading.Lock()


@contextlib.contextmanager
def _newest_preview(user: str, seq: str) -> Iterator[bool]:
    """The page numbers its previews, counting up; the server is threaded, so a slow
    older one can finish after a newer one. Yields whether this preview is the newest
    so far, holding _SAVE_ORDER until the with-block ends, so its writes cannot
    interleave with another preview's. A request without a number (no script) always
    saves."""
    with _SAVE_ORDER:
        if not seq.isdigit():
            yield True
            return
        newest = web_state.STATE.setdefault(
            "newest_preview", {}
        )  # user name -> number
        if int(seq) <= newest.get(user, -1):
            yield False
            return
        newest[user] = int(seq)
        yield True


def _save_choices(user, f) -> None:
    """What a preview remembers: the chosen database, the last selection and, for
    the admin, the title and limits. Only the newest preview saves."""
    with _newest_preview(user[0], f.get("seq", [""])[0]) as is_newest:
        if not is_newest:
            return
        choose_operators_db(user, f.get("db", [""])[0])
        quick.remember(user[0], f)
        if is_admin(user) and "title" in f:
            save_admin_settings(f)


def _shown_range(period) -> dict:
    """The days and times the page shows for a printed period (the screen is set to
    the same boxes after the click)."""

    def day(d):
        return d.strftime("%Y/%m/%d") if d else ""

    def clock(t):
        return t.strftime("%H:%M") if t else ""

    return {
        "date_from": day(period.d_from),
        "date_to": day(period.d_to),
        "with_time": "1" if period.t_from or period.t_to else "",
        "time_from": clock(period.t_from),
        "time_to": clock(period.t_to),
    }


class PostReportMixin(HandlerBase):
    def _post_devices(self, u, f, user):
        if f.get("db_problem"):
            return self._json(
                {"devices": "", "items": "", "text": f["db_problem"][0]}
            )
        db = f.get("db", [""])[0]
        selection_db = f.get("selection_db", [db])[0]
        choices = (
            f
            if selection_db == db
            else {k: v for k, v in f.items() if k not in ("machine", "item")}
        )
        try:
            devices, items = web_dbchoice.db_section(
                web_state.STATE["source"], db, choices, user[1]
            )
        except DbError as e:
            return self._json(
                {
                    "devices": "",
                    "items": "",
                    "text": f"无法读取设备列表：{e}",
                }
            )
        if (
            "peek" not in f
        ):  # the page only looked at this Database; 选定 chooses it
            choose_operators_db(user, db)
        out = {"devices": devices, "items": items}
        if is_admin(user):
            ui = ui_settings.load()
            out["th_all"] = json.dumps(
                dict(ui_settings.device_map(ui, db), **{"": ui["thresholds"]}),
                ensure_ascii=False,
            )
        return self._json(out)

    def _post_preview(self, u, f, user):
        data = (
            estimate_text(f)
            if u.path == "/estimate"
            else preview_data(f, self.clock(), trial=web_state.is_trial(user))
        )
        if u.path == "/preview":
            _save_choices(user, f)
        return self._json(data)

    def _post_generate(self, u, f, user):
        choose_operators_db(user, f.get("db", [""])[0])
        got, problem = make_report(user, f, self.clock())
        if got is None:
            return self._send(main_page(user, problem, form=f))
        out = got.path
        if self.open_after:
            open_file(str(out))
        return self._send(
            main_page(
                user,
                f"已生成 {got.devices} 台设备的报告：{out.name}（预计 {got.pages} 页）",
                got.key,
                got.decimals,
                form=f,
            )
        )

    def _post_quick_save(self, u, f, user):
        try:
            cards = json.loads(f.get("cards", ["[]"])[0] or "[]")
        except ValueError:
            cards = None
        if not isinstance(cards, list):
            return self._json({"ok": False, "text": "保存失败，请重试"})
        if len([c for c in cards if quick.clean_card(c)]) > quick.MAX_CARDS:
            return self._json(  # cutting the list would drop a report and still say ok (S-48)
                {
                    "ok": False,
                    "text": f"常用报告最多保存 {quick.MAX_CARDS} 个，请先删除不再使用的常用报告，然后重新保存。",
                }
            )
        return self._json({"ok": True, "cards": quick.save(cards)})

    def _post_quick_print(self, u, f, user):
        cards = quick.load()
        i = f.get("i", [""])[0]
        if not i.isdigit() or int(i) >= len(cards):
            return self._json(
                {"ok": False, "text": "该常用报告已删除，请刷新页面"}
            )
        card = cards[int(i)]
        request = quick.card_request(card)
        if not is_admin(user):
            chosen = operator_db()
            if not chosen.name:
                return self._json(
                    {
                        "ok": False,
                        "text": f"「{card['name']}」未打印：{chosen.problem}",
                    }
                )
            request = dataclasses.replace(request, db=chosen.name)
        db = request.db
        here = (
            {m.no for m in web_state.STATE["source"].list_machines(db)}
            if db in web_state.STATE["source"].list_databases()
            else set()
        )
        gone = [no for no in request.machines if no not in here]
        if here:
            request = dataclasses.replace(
                request,
                machines=tuple(no for no in request.machines if no in here),
            )
        if not request.machines:
            return self._json(
                {
                    "ok": False,
                    "text": f"「{card['name']}」中的设备在数据库「{db}」中均不存在",
                }
            )
        shown = (
            {"range": _shown_range(request.period)}
            if card["period"] == PERIOD_RANGE
            else {}
        )
        got, problem = make_report(
            user, {"fmt": ["pdf"]}, self.clock(), request
        )
        if got is None:
            return self._json(
                {
                    "ok": False,
                    "text": f"「{card['name']}」未打印：{problem}",
                    **shown,
                }
            )
        pages = got.pages
        ok, why = (
            print_file(str(got.path), f.get("printer", [""])[0])
            if self.print_after
            else (True, "")
        )
        note = f"（{'、'.join(gone)} 已从数据库中移除，未打印）" if gone else ""
        text = (
            f"已打印 {pages} 页 · {card['name']}"
            if ok
            else f"已生成 {pages} 页，没打印：{why}"
        ) + note
        return self._json(
            {
                "ok": ok,
                "text": text,
                "file": got.key,
                "pages": pages,
                **shown,
            }
        )

    def _post_print(self, u, f, user):
        choose_operators_db(user, f.get("db", [""])[0])
        pf = {k: v for k, v in f.items() if k not in ("fmt", "fname", "outdir")}
        pf["fmt"] = ["pdf"]
        got, problem = make_report(user, pf, self.clock())
        if got is None:
            return self._json({"ok": False, "text": f"没打印：{problem}"})
        pages = got.pages
        ok, why = (
            print_file(str(got.path), f.get("printer", [""])[0])
            if self.print_after
            else (True, "")
        )
        return self._json(
            {
                "ok": ok,
                "file": got.key,
                "pages": pages,
                "text": f"已打印 {pages} 页（{got.devices} 台设备）"
                if ok
                else f"已生成 {pages} 页，没打印：{why}",
            }
        )

    def _post_pickdir(self, u, f, user):
        got, why = output.pick_folder(f.get("dir", [""])[0])
        return self._json({"ok": bool(got), "dir": got or "", "text": why})

    def _post_open(self, u, f, user):
        name = os.path.basename(f.get("f", [""])[0])
        path = made_file(name, user)
        if not path or not name.lower().endswith((".docx", ".pdf")):
            return self._json({"ok": False, "text": "未找到该报告"})
        if self.open_after:
            open_file(str(path))
        return self._json({"ok": True})
