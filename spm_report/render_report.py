from __future__ import annotations

import dataclasses
import datetime
from pathlib import Path
from typing import (
    List,
    Optional,
    Sequence,
    Tuple,
)

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from spm_report.config import ReportConfig
from spm_report.measurement_catalog import DEFAULT_ITEMS
from spm_report.model import Machine, Reading
from spm_report.page_plan import (
    COLS,
    WARN,
    Selection,
    ThresholdsArg,
    plan_report,
)
from spm_report.render_layout import (
    BOTTOM_MARGIN,
    BOX_H,
    BOX_W,
    PICTURE_MISSING,
    ROW_SIZE,
    TEXT_LINE,
    TOP_MARGIN,
    WIDTHS,
    info_lines,
    info_text,
    is_dense,
    picture_unreadable,
    row_twips,
    title_size,
)
from spm_report.render_word import (
    LIGHT,
    add_field,
    ea,
    find_picture,
    row_height,
    setcell,
    small,
    word_picture,
)

WARN_COLOR = RGBColor(0xF5, 0xA6, 0x00)


def _no_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "nil")
        borders.append(b)
    tblPr.append(borders)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)


def _cell_border(cell, side, sz="8"):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    b = OxmlElement(f"w:{side}")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), sz)
    b.set(qn("w:color"), "000000")
    borders.append(b)


def _cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def _device_page(  # noqa: PLR0913
    doc,
    machine: Machine,
    rows: List[List[str]],
    cfg: ReportConfig,
    now,
    first: bool,
):
    t = doc.add_paragraph()
    # 另起一页用“段前分页”，不用单独的分页符：上一台刚好排满一页时，分页符会掉到下一页，多出一张白页
    t.paragraph_format.page_break_before = not first
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.paragraph_format.space_before = Pt(4)
    t.paragraph_format.space_after = Pt(6)
    rt = t.add_run(cfg.title or " ")
    rt.bold = True
    rt.font.size = Pt(title_size(cfg.title or ""))
    ea(rt, "黑体")

    info = doc.add_paragraph()
    info.paragraph_format.space_after = Pt(4)
    text = info_text(machine)
    r = info.add_run(text)
    r.font.size = Pt(info_lines(text)[0])
    ea(r, "宋体")

    box = doc.add_table(rows=1, cols=1)
    box.style = "Table Grid"
    box.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = box.rows[0].cells[0]
    cell.width = Cm(17.4)
    p = setcell(cell, "")
    pic = find_picture(cfg.picture_dir, machine.no, machine.db)
    height = TEXT_LINE
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if pic:
        try:
            shape = p.add_run().add_picture(word_picture(pic), width=Cm(BOX_W))
            if shape.height > Cm(BOX_H):
                shape.width = int(shape.width * Cm(BOX_H) / shape.height)
                shape.height = Cm(BOX_H)
            height = shape.height / Cm(1)
        except Exception:  # noqa: BLE001
            small(
                p,
                picture_unreadable(pic.name),
                size=10,
                color=LIGHT,
            )
    else:
        small(p, PICTURE_MISSING, size=10, color=LIGHT)
    pad = Cm(max(0.0, (BOX_H - height) / 2))
    p.paragraph_format.space_before = pad
    p.paragraph_format.space_after = pad
    for line in cfg.limits:
        lp = cell.add_paragraph()
        lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        lr = lp.add_run(line)
        lr.font.size = Pt(11)
        ea(lr, "宋体")

    doc.add_paragraph().paragraph_format.space_after = Pt(0)

    tb = doc.add_table(rows=1, cols=len(COLS))
    _no_borders(tb)
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for column, width in zip(tb.columns, WIDTHS):
        column.width = Cm(
            width
        )  # WPS reads tblGrid too; match cell widths and preview wrapping.
    for j, (c, w) in enumerate(zip(COLS, WIDTHS)):
        hc = tb.rows[0].cells[j]
        hc.width = Cm(w)
        setcell(hc, c, bold=True, size=10, align="left")
        _cell_border(hc, "bottom")
    for row in rows:
        new = tb.add_row()
        dense = is_dense(len(rows))
        row_height(new, row_twips(row, dense), exact=True)
        _cant_split(new)
        for j, v in enumerate(row):
            new.cells[j].width = Cm(WIDTHS[j])
            size = ROW_SIZE[dense] - (1 if j == 1 else 0)
            warn = j == 4 and v.endswith(WARN)
            cp = setcell(
                new.cells[j],
                v[:-1].rstrip() if warn else v,
                size=size,
                align="left",
            )
            if warn:
                wr = cp.add_run(" " + WARN)
                wr.font.size = Pt(size)
                wr.font.color.rgb = WARN_COLOR
                wr.font.name = "Segoe UI Symbol"
                ea(wr, "Segoe UI Symbol")
    if not rows:
        cells = tb.add_row().cells
        merged = cells[0].merge(cells[-1])
        setcell(merged, "（这台设备没有测量结果）", size=9.5, color=LIGHT)


END_LINES = [
    "工　　况：____________________________　　结　　论：____________________________",
    "工作负责人（签字及日期）：________________　　专业审核人（签字及日期）：________________",
    "当班值长（签字及日期）：________________",
]


def _end_block(doc, alone: bool = False):
    for i, line in enumerate(END_LINES):
        lp = doc.add_paragraph()
        if alone and i == 0:
            lp.paragraph_format.page_break_before = True
        lp.paragraph_format.space_after = Pt(8 if i < len(END_LINES) - 1 else 0)
        frame = OxmlElement("w:framePr")
        for k, v in (
            ("w:w", str(round(17.4 / 2.54 * 1440))),
            ("w:hSpace", "0"),
            ("w:wrap", "notBeside"),
            ("w:hAnchor", "margin"),
            ("w:vAnchor", "margin"),
            ("w:xAlign", "left"),
            ("w:yAlign", "bottom"),
        ):
            frame.set(qn(k), v)
        ppr = lp._p.get_or_add_pPr()
        brk = ppr.find(
            qn("w:pageBreakBefore")
        )  # 顺序：pageBreakBefore 在前，framePr 在后
        (brk.addnext(frame) if brk is not None else ppr.insert(0, frame))
        lr = lp.add_run(line)
        lr.font.size = Pt(10.5)
        ea(lr, "宋体")


TRIAL_MARK = "\u3000（试用版）"


def _page_header(sec, now, trial: bool = False):
    hd = sec.header
    hd.is_linked_to_previous = False
    p = hd.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    small(p, "第 ")
    add_field(p, "PAGE")
    small(p, " 页")
    for line in (
        "打印时间：" + now.strftime("%Y-%m-%d %H:%M"),
        "数据来源：SPM Condmaster Ruby" + (TRIAL_MARK if trial else ""),
    ):
        p = hd.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        small(p, line)


def new_document(now: Optional[datetime.datetime] = None, trial: bool = False):
    doc = Document()
    n = doc.styles["Normal"]
    n.font.name = "宋体"  # pyright: ignore[reportAttributeAccessIssue]
    n.font.size = Pt(10.5)  # pyright: ignore[reportAttributeAccessIssue]
    n._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")  # pyright: ignore[reportAttributeAccessIssue]
    n.paragraph_format.space_after = Pt(0)  # pyright: ignore[reportAttributeAccessIssue]
    n.paragraph_format.space_before = Pt(0)  # pyright: ignore[reportAttributeAccessIssue]
    n.paragraph_format.line_spacing = 1.0  # pyright: ignore[reportAttributeAccessIssue]
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.top_margin = Cm(TOP_MARGIN)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.bottom_margin = Cm(BOTTOM_MARGIN)
    sec.header_distance = Cm(0.8)
    sec.footer_distance = Cm(0.9)
    _page_header(sec, now or datetime.datetime.now(), trial)  # noqa: TID251
    return doc


def build_report(  # noqa: PLR0913
    devices: List[Tuple[Machine, List[Reading]]],
    cfg: ReportConfig,
    out_path: Path,
    items: Sequence[str] = tuple(DEFAULT_ITEMS),
    now: Optional[datetime.datetime] = None,
    decimals: int = 2,
    title: Optional[str] = None,
    thresholds: ThresholdsArg = None,
    shows_every_reading: bool = False,
    trial: bool = False,
) -> Path:
    now = now or datetime.datetime.now()  # noqa: TID251
    doc = new_document(now, trial)
    if title is not None:
        cfg = dataclasses.replace(cfg, title=title)
    plans = plan_report(
        Selection(devices, items, decimals, shows_every_reading, thresholds),
        cfg,
    )
    for i, plan in enumerate(plans):
        _device_page(
            doc,
            plan.machine,
            plan.rows,
            dataclasses.replace(cfg, limits=plan.limits),
            now,
            first=(i == 0),
        )
    _end_block(doc, plans[-1].end_alone if plans else False)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path
