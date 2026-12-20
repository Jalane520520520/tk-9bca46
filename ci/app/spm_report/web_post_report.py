"""POST routes: devices, preview, generate, quick reports, print, open."""

from __future__ import annotations

import json
import os

from spm_report import output, quick, ui_settings, web_dbchoice, web_state
from spm_report.roles import is_admin
from spm_report.sources import DbError
from spm_report.web_dbchoice import (
    choose_operators_db,
    operator_db,
)
from spm_report.web_form import (
    estimate_text,
    save_admin_settings,
    show_day,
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
            choose_operators_db(user, f.get("db", [""])[0])
            quick.remember(user[0], f)
            if is_admin(user) and "title" in f:
                save_admin_settings(f)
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
        cf = quick.card_form(card)
        if not is_admin(user):
            chosen = operator_db()
            if not chosen.name:
                return self._json(
                    {
                        "ok": False,
                        "text": f"「{card['name']}」未打印：{chosen.problem}",
                    }
                )
            cf["db"] = [chosen.name]
        db = cf["db"][0] if cf["db"] else ""
        here = (
            {m.no for m in web_state.STATE["source"].list_machines(db)}
            if db in web_state.STATE["source"].list_databases()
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
        got, problem = make_report(user, cf, self.clock())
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
