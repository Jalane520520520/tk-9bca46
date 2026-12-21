"""The data of the page preview."""

from __future__ import annotations

import html
import urllib.parse

from spm_report import config, render_layout, ui_settings, web_state
from spm_report.faultlog import logger
from spm_report.render_layout import (
    BOX_H,
    BOX_W,
    GEOM,
    WIDTHS,
    info_lines,
    info_text,
    line_tw,
    paginate_device,
    row_heights,
    title_lines,
    wrap_text,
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
    picture_unreadable,
    upright_picture,
)
from spm_report.web_form import (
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


def _picture_box(m, cfg, n_limits, db=""):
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
    except Exception:  # a picture file can be broken any way
        logger.exception("picture_unreadable %s", pic.name)
        return f"<div class=ph style='top:2.33cm'>{html.escape(picture_unreadable(pic.name))}</div>"
    return (
        f"<img src='/picture?m={urllib.parse.quote(m.no)}&db={urllib.parse.quote(db or '')}' style='left:{(17.4 - w) / 2:.3f}cm;"
        f"top:{(BOX_H - h) / 2:.3f}cm;width:{w:.3f}cm;height:{h:.3f}cm'>"
    )


WARN_HTML = '<span style=\'color:#f5a600;font-family:"Segoe UI Symbol","Apple Symbols",sans-serif\'>\u26a0</span>'


END_TOP = 25.95


def _end_lines(y0):
    return "".join(
        _at((y0 + 0.76 * i, 1.8), line, "end")
        for i, line in enumerate(END_LINES)
    )


def _pager(sheets, per, notes):
    """The page frames around the sheets (at most PREVIEW_MAX_PAGES), and the page count text."""
    total = len(sheets)
    out = []
    for n, parts in enumerate(sheets[: web_state.PREVIEW_MAX_PAGES], 1):
        head = (
            _at((0.93, 1.8), f"第 {n} 页", "hd")
            + _at((1.32, 1.8), notes[0], "hd")
            + _at((1.69, 1.8), notes[1], "hd")
        )
        out.append(f"<div class=sheet data-n={n}>{head}{''.join(parts)}</div>")
    if total > web_state.PREVIEW_MAX_PAGES:
        out.append(
            f"<div class=hint style='margin:20px 0'>预览仅显示前 {web_state.PREVIEW_MAX_PAGES} 页，其余 {total - web_state.PREVIEW_MAX_PAGES} 页未显示</div>"
        )
    warn = total > render_layout.PAGE_WARN
    text = f"超过 {render_layout.PAGE_WARN} 页，打印前请确认" if warn else ""
    return {
        "html": "".join(out),
        "total": total,
        "text": text,
        "warn": warn,
        "per": per,
    }


def preview_data(f, now, trial: bool = False):
    request, problem = selection(f)
    if request is None:
        return {
            "html": f"<div class=hint>{html.escape(problem)}</div>",
            "total": 0,
            "text": problem,
            "warn": False,
            "per": {},
        }
    devices, items, decimals = request.devices, request.items, request.decimals
    every, thresholds = request.every, request.thresholds
    cfg = config.load_report()
    title = (
        ui_settings.clean_title(f.get("title", [""])[0])
        if "title" in f
        else ui_settings.load()["title"]
    )
    stamp = now.strftime("%Y-%m-%d %H:%M")
    sheets, per = [], {}
    for i, (m, readings) in enumerate(devices):
        th = th_of(thresholds, m.no)
        limits = cfg.limits if th is None else limit_lines(th, decimals)
        rows = table_rows(readings, items, decimals, every, th)
        hs = row_heights(rows)
        counts, alone = paginate_device(
            len(rows),
            len(limits),
            i == len(devices) - 1,
            box=True,
            heights=hs,
        )
        per[m.no] = len(counts) + (1 if alone else 0)
        dense = len(rows) > 30
        pitch, y_first, y_next, _ = GEOM[dense]
        size = 8.5 if dense else 9
        shown = rows or [["（这台设备没有测量结果）", "", "", "", "", ""]]
        k = 0
        for pi, c in enumerate(counts):
            parts = []
            if pi == 0:
                y = y_first + 0.504 * len(limits)
                tsize, tlines = title_lines(title)
                parts += [
                    f"<div class=ttl style='font-size:{tsize:g}pt{f';top:{2.5 + li * line_tw(tsize) / 567:.3f}cm' if li else ''}'>{html.escape(line)}</div>"
                    for li, line in enumerate(tlines)
                ]
                isize, ilines = info_lines(info_text(m))
                parts += [
                    _at(
                        (3.53 + li * line_tw(isize) / 567, 1.8),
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
                    _at((y - 0.66, x), col, "th")
                    for x, col in zip(_COL_X, COLS)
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
                    step = line_tw(sz) / 567
                    first = mid - 0.16 - (len(lines) - 1) / 2 * step
                    parts += [
                        _at((first + li * step, x), line, size=sz).replace(
                            WARN, WARN_HTML
                        )
                        for li, line in enumerate(lines)
                    ]
                y += h
            k += c
            if i == len(devices) - 1 and pi == len(counts) - 1 and not alone:
                parts.append(_end_lines(END_TOP))
            sheets.append(parts)
        if alone:
            sheets.append([_end_lines(END_TOP)])
    source = "数据来源：SPM Condmaster Ruby" + (TRIAL_MARK if trial else "")
    return _pager(sheets, per, ("打印时间：" + stamp, source))
