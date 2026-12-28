from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Optional

from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.pdfgen import canvas

from spm_report import clock
from spm_report import render_layout as rl
from spm_report import render_report as rr
from spm_report.faultlog import logger
from spm_report.picture_read import picture_for_report
from spm_report.render_word import find_picture

GREY = (0.65, 0.65, 0.65)  # the words in an empty picture box
CM = 72 / 2.54
FONT = "SPM-CJK"


def register_font():
    if FONT in pdfmetrics.getRegisteredFontNames():
        return FONT
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = [
        win / "simsun.ttc",
        win / "msyh.ttc",
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/Library/Fonts/Arial Unicode.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            try:
                pdfmetrics.registerFont(TTFont(FONT, str(path), subfontIndex=0))
                return FONT
            except (TTFError, OSError):  # a damaged font file: try the next
                continue
    raise RuntimeError("找不到可用的中文字体")


def title_fitted(line, font, size):
    """The layout counts a Latin letter as half a Chinese one, which is true of
    宋体 only; with another font a title line can be wider, so shrink it."""
    wide = pdfmetrics.stringWidth(line, font, size)
    room = rl.TITLE_FIT_W * CM
    return size if wide <= room else size * room / wide


def build_pdf(
    devices, cfg, out_path, options: Optional[rr.ReportOptions] = None, now=None
):
    o = options or rr.ReportOptions()
    items, decimals, thresholds, every = (
        o.items,
        o.decimals,
        o.thresholds,
        o.shows_every_reading,
    )
    title, trial = o.title, o.trial
    font = register_font()
    now = now or clock.now()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".partial")
    c = canvas.Canvas(str(tmp), pagesize=(21 * CM, 29.7 * CM))
    c.setTitle(cfg.title if title is None else title)
    page_no = 0

    def text(at, value, size: float = 9, center=False, color=None):
        top, left = at  # cm from the page's top-left corner
        c.setFont(font, size)
        c.setFillColorRGB(*(color or (0, 0, 0)))
        draw = c.drawCentredString if center else c.drawString
        draw(left * CM, (29.7 - top) * CM - size * 0.82, value)

    def draw_picture(machine):
        """The measuring-point picture in its box, or the words that stand in for it."""
        note = (rl.BOX_TOP + rl.BOX_PICTURE_NOTE, 10.5)
        picture = find_picture(cfg.picture_dir, machine.no, machine.db)
        if not picture:
            text(note, rl.PICTURE_MISSING, 10, True, GREY)
            return
        try:
            image = ImageReader(io.BytesIO(picture_for_report(picture).data))
            iw, ih = image.getSize()
            w = min(rl.BOX_W, rl.BOX_H * iw / ih)
            h = w * ih / iw
            c.drawImage(
                image,
                (1.8 + (17.4 - w) / 2) * CM,
                (29.7 - rl.BOX_TOP - (rl.BOX_H + h) / 2) * CM,
                width=w * CM,
                height=h * CM,
                mask="auto",
            )
        except Exception:  # a picture file can be broken any way
            logger.exception("picture_unreadable %s", picture.name)
            text(note, rl.picture_unreadable(picture.name), 10, True, GREY)

    def draw_cell(value, j, mid, dense, wrap):
        """One table cell's text; a warning sign drawn as an orange triangle."""
        size, placed = rl.cell_text(value, j, rl.RowSlot(mid, dense, wrap=wrap))
        left = 1.8 + 0.19 + sum(rl.WIDTHS[:j])
        for top, line in placed:
            if rr.WARN not in line:
                text((top, left), line, size)
                continue
            normal = line.replace(rr.WARN, "").rstrip()
            text((top, left), normal, size)
            x = left * CM + pdfmetrics.stringWidth(normal, font, size) + 3
            ypt = (29.7 - top) * CM
            p = c.beginPath()
            p.moveTo(x, ypt - 6)
            p.lineTo(x + 7, ypt - 6)
            p.lineTo(x + 3.5, ypt + 1)
            p.close()
            c.setFillColorRGB(0.96, 0.65, 0)
            c.drawPath(p, fill=1, stroke=0)

    def page_one(machine, limits, dense):
        one = rl.page_one(
            cfg.title if title is None else title,
            machine,
            rl.PageShape(len(limits), dense),
        )
        for top, line in zip(one.title_tops, one.title_lines):
            size = title_fitted(line, font, one.title_size)
            text((top, 10.5), line, size, center=True)
        for top, line in zip(one.info_tops, one.info_lines):
            text((top, 1.8), line, one.info_size)
        c.setStrokeColorRGB(0, 0, 0)
        c.setLineWidth(0.5)
        c.rect(
            1.8 * CM,
            (29.7 - rl.BOX_TOP - one.box_h) * CM,
            17.4 * CM,
            one.box_h * CM,
        )
        draw_picture(machine)
        for off, line in zip(one.limit_offsets, limits):
            text((rl.BOX_TOP + off, 10.5), line, 11, True)
        for j, col in enumerate(rr.COLS):
            text((one.head_top, 1.8 + 0.19 + sum(rl.WIDTHS[:j])), col, 10)
        rule = (29.7 - one.rule_top) * CM
        c.line(1.8 * CM, rule, 19.2 * CM, rule)
        return one.first_row

    def header():
        nonlocal page_no
        page_no += 1
        for y, value in [
            (0.93, f"第 {page_no} 页"),
            (1.32, "打印时间：" + now.strftime("%Y-%m-%d %H:%M")),
            (
                1.69,
                "数据来源：SPM Condmaster Ruby"
                + (rr.TRIAL_MARK if trial else ""),
            ),
        ]:
            text((y, 1.8), value, 8, color=(0.5, 0.5, 0.5))

    def ending():
        for i, line in enumerate(rr.END_LINES):
            text((25.95 + 0.76 * i, 1.8), line, 10.5)

    try:
        for di, (machine, readings) in enumerate(devices):
            th = rr.th_of(thresholds, machine.no)
            limits = cfg.limits if th is None else rr.limit_lines(th, decimals)
            rows = rr.table_rows(readings, items, decimals, every, th)
            hs = rl.row_heights(rows)
            counts, alone = rl.paginate_device(
                len(rows), len(limits), di == len(devices) - 1, heights=hs
            )
            dense = rl.is_dense(len(rows))
            pitch, y_next = rl.GEOM[dense].pitch, rl.GEOM[dense].next_page_start
            shown = rows or [["（这台设备没有测量结果）", "", "", "", "", ""]]
            k = 0
            for pi, count in enumerate(counts):
                header()
                y = page_one(machine, limits, dense) if pi == 0 else y_next
                for ri, row in enumerate(shown[k : k + count]):
                    h = hs[k + ri] if rows else pitch
                    mid = y - pitch / 2 + h / 2
                    for j, value in enumerate(row):
                        draw_cell(value, j, mid, dense, bool(rows))
                    y += h
                k += count
                if (
                    di == len(devices) - 1
                    and pi == len(counts) - 1
                    and not alone
                ):
                    ending()
                c.showPage()
            if alone:
                header()
                ending()
                c.showPage()
        if not devices:
            header()
            ending()
            c.showPage()
        c.save()
        tmp.replace(out_path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return out_path
