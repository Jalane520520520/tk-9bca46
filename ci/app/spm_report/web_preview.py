"""The data of the page preview."""

from __future__ import annotations

import html
import urllib.parse

from docx.image.exceptions import UnrecognizedImageError

from spm_report import clock, config, ui_settings, web_state
from spm_report import render_layout as rl
from spm_report.picture_read import (
    PictureUnreadable,
    picture_for_report,
)
from spm_report.render_layout import (
    BOX_H,
    BOX_W,
    GEOM,
    WIDTHS,
    paginate_device,
    row_heights,
)
from spm_report.render_report import (
    COLS,
    END_LINES,
    TRIAL_MARK,
    WARN,
    limit_lines,
    table_rows,
    th_of,
)
from spm_report.render_word import (
    find_picture,
)
from spm_report.web_form import (
    period_label,
    read_request,
    selection,
)

_COL_X = [1.8 + 0.19 + sum(WIDTHS[:i]) for i in range(len(WIDTHS))]


def _at(at, text, cls="", size=None, extra=""):
    top, left = at  # cm from the page's top-left corner
    style = (
        f"top:{top:.3f}cm;left:{left:.3f}cm;"
        + (f"font-size:{size}pt;" if size else "")
        + extra
    )
    return f"<div class='{cls}' style='{style}'>{html.escape(text)}</div>"


def _picture_box(m, cfg):
    pic = find_picture(cfg.picture_dir, m.no, m.db)
    note = "<div class=ph style='top:%scm'>%s</div>"
    if not pic:
        return note % (rl.BOX_PICTURE_NOTE, rl.PICTURE_MISSING)
    if pic.suffix.lower() in (".tif", ".tiff"):
        return note % (
            rl.BOX_PICTURE_NOTE,
            "［TIF 图片无法在此预览，不影响报告输出］",
        )
    try:
        from docx.image.image import Image as DocxImage

        img = DocxImage.from_blob(picture_for_report(pic).data)
        w, h = BOX_W, BOX_W * img.px_height / img.px_width
        if h > BOX_H:
            w, h = w * BOX_H / h, BOX_H
    except (PictureUnreadable, UnrecognizedImageError):
        return note % (
            rl.BOX_PICTURE_NOTE,
            html.escape(rl.picture_unreadable(pic.name)),
        )
    return (
        f"<img src='/picture?m={urllib.parse.quote(m.no)}&db={urllib.parse.quote(m.db)}' style='left:{(17.4 - w) / 2:.3f}cm;"
        f"top:{(BOX_H - h) / 2:.3f}cm;width:{w:.3f}cm;height:{h:.3f}cm'>"
    )


WARN_HTML = '<span style=\'color:#f5a600;font-family:"Segoe UI Symbol","Apple Symbols",sans-serif\'>\u26a0</span>'


END_TOP = 25.95


def _end_lines(y0):
    return "".join(
        _at((y0 + 0.76 * i, 1.8), line, "end")
        for i, line in enumerate(END_LINES)
    )


def _page_head(n, stamp, trial):
    return (
        _at((0.93, 1.8), f"第 {n} 页", "hd")
        + _at((1.32, 1.8), "打印时间：" + stamp, "hd")
        + _at(
            (1.69, 1.8),
            "数据来源：SPM Condmaster Ruby" + (TRIAL_MARK if trial else ""),
            "hd",
        )
    )


def preview_data(f, now=None, trial: bool = False):
    request = read_request(f)
    label = period_label(request)
    sel, problem = selection(f, request)
    if sel is None:
        return {
            "html": f"<div class=hint>{html.escape(problem)}</div>",
            "total": 0,
            "text": problem,
            "warn": False,
            "per": {},
            "label": label,
            "period_problem": request.period_problem,
        }
    cfg = config.load_report()
    title = (
        ui_settings.clean_title(f.get("title", [""])[0])
        if "title" in f
        else ui_settings.load()["title"]
    )
    stamp = (now or clock.now()).strftime("%Y-%m-%d %H:%M")
    sheets, per = [], {}
    for i, (m, readings) in enumerate(sel.devices):
        th = th_of(sel.thresholds, m.no)
        limits = cfg.limits if th is None else limit_lines(th, sel.decimals)
        rows = table_rows(
            readings, sel.items, sel.decimals, sel.shows_every_reading, th
        )
        hs = row_heights(rows)
        counts, alone = paginate_device(
            len(rows),
            len(limits),
            i == len(sel.devices) - 1,
            box=True,
            heights=hs,
        )
        per[m.no] = len(counts) + (1 if alone else 0)
        dense = rl.is_dense(len(rows))
        pitch, y_next = GEOM[dense].pitch, GEOM[dense].next_page_start
        shown = rows or [["（这台设备没有测量结果）", "", "", "", "", ""]]
        k = 0
        for pi, c in enumerate(counts):
            parts = []
            if pi == 0:
                one = rl.page_one(title, m, rl.PageShape(len(limits), dense))
                y = one.first_row
                parts += [
                    f"<div class=ttl style='font-size:{one.title_size:g}pt{f';top:{top:.3f}cm' if li else ''}'>{html.escape(line)}</div>"
                    for li, (top, line) in enumerate(
                        zip(one.title_tops, one.title_lines)
                    )
                ]
                parts += [
                    _at((top, 1.8), line, size=f"{one.info_size:g}")
                    for top, line in zip(one.info_tops, one.info_lines)
                ]
                box = _picture_box(m, cfg) + "".join(
                    f"<div class=lim style='top:{off:.3f}cm'>{html.escape(line)}</div>"
                    for off, line in zip(one.limit_offsets, limits)
                )
                parts.append(
                    f"<div class=box style='height:{one.box_h:.3f}cm'>{box}</div>"
                )
                parts += [
                    _at((one.head_top, x), col, "th")
                    for x, col in zip(_COL_X, COLS)
                ]
                parts.append(
                    f"<div class=rule style='top:{one.rule_top:.3f}cm'></div>"
                )
            else:
                y = y_next
            for ri, r in enumerate(shown[k : k + c]):
                h = hs[k + ri] if rows else pitch
                mid = y - pitch / 2 + h / 2
                for j, (x, v) in enumerate(zip(_COL_X, r)):
                    if not v:
                        continue
                    sz, placed = rl.cell_text(
                        v, j, rl.RowSlot(mid, dense, wrap=bool(rows))
                    )
                    for top, line in placed:
                        parts.append(
                            _at((top, x), line, size=sz).replace(
                                WARN, WARN_HTML
                            )
                        )
                y += h
            k += c
            if (
                i == len(sel.devices) - 1
                and pi == len(counts) - 1
                and not alone
            ):
                parts.append(_end_lines(END_TOP))
            sheets.append(parts)
        if alone:
            sheets.append([_end_lines(END_TOP)])
    total = len(sheets)
    out = []
    for n, parts in enumerate(sheets[: web_state.PREVIEW_MAX_PAGES], 1):
        head = _page_head(n, stamp, trial)
        out.append(f"<div class=sheet data-n={n}>{head}{''.join(parts)}</div>")
    if total > web_state.PREVIEW_MAX_PAGES:
        out.append(
            f"<div class=hint style='margin:20px 0'>预览仅显示前 {web_state.PREVIEW_MAX_PAGES} 页，其余 {total - web_state.PREVIEW_MAX_PAGES} 页未显示</div>"
        )
    warn = total > rl.PAGE_WARN
    text = f"超过 {rl.PAGE_WARN} 页，打印前请确认" if warn else ""
    return {
        "html": "".join(out),
        "total": total,
        "text": text,
        "warn": warn,
        "per": per,
        "label": label,
        "period_problem": request.period_problem,
    }
