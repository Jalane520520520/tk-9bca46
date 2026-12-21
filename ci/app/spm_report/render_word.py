from __future__ import annotations

import dataclasses
import datetime
import hashlib
import io
import struct
import urllib.parse
from pathlib import Path
from typing import List, Optional, cast

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips
from docx.styles.style import ParagraphStyle

from spm_report import clock
from spm_report.atomic import write_atomic
from spm_report.collect import fmt_time, fmt_value
from spm_report.config import ReportConfig
from spm_report.faultlog import logger
from spm_report.model import Machine, Reading

GREY = RGBColor(0x80, 0x80, 0x80)
LIGHT = RGBColor(0x99, 0x99, 0x99)


def ea(run, font):
    run.font.name = font
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    rf.set(qn("w:eastAsia"), font)


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:fill"), color)
    tcPr.append(sh)


@dataclasses.dataclass(frozen=True)
class CellStyle:
    """How a table cell's text is set."""

    bold: bool = False
    size: float = 9
    align: str = "center"  # "left" or "center"
    font: str = "宋体"
    color: Optional[RGBColor] = None


def setcell(cell, text, style: Optional[CellStyle] = None):
    style = style or CellStyle()
    cell.text = ""
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    p.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
    }[style.align]
    if text:
        r = p.add_run(text)
        r.bold = style.bold
        r.font.size = Pt(style.size)
        ea(r, style.font)
        if style.color:
            r.font.color.rgb = style.color
    return p


def row_height(row, twips, exact=False):
    trPr = row._tr.get_or_add_trPr()
    trh = OxmlElement("w:trHeight")
    trh.set(qn("w:val"), str(twips))
    trh.set(qn("w:hRule"), "exact" if exact else "atLeast")
    trPr.append(trh)


def para_border(p, side):
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement(f"w:{side}")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), "6")
    b.set(qn("w:space"), "1")
    b.set(qn("w:color"), "808080")
    bdr.append(b)
    pPr.append(bdr)


def add_field(p, instr, size=8):
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size * 2))
    rPr.append(sz)
    r.append(rPr)
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    p._p.append(fld)


def grid(table, widths_cm):
    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "000000")
        borders.append(b)
    tblPr.append(borders)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:type"), "dxa")
    tblW.set(qn("w:w"), str(int(sum(widths_cm) * 567)))
    grid_el = tbl.tblGrid
    for col, w in zip(grid_el.findall(qn("w:gridCol")), widths_cm):
        col.set(qn("w:w"), str(int(w * 567)))
    for row in table.rows:
        for cell, w in zip(row.cells, widths_cm):
            cell.width = Cm(w)


def small(
    p, text, size: float = 8, color: Optional[RGBColor] = GREY, font="宋体"
):
    r = p.add_run(text)
    r.font.size = Pt(size)
    r.font.color.rgb = color
    ea(r, font)
    return r


PICTURE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff")


def _safe(name: str, keep: int = 80) -> str:
    """库名、设备号当文件名用：把 / : .. 之类都转成 %xx，过长的用摘要。"""
    q = urllib.parse.quote(name, safe="")
    if len(q) > keep:
        q = hashlib.sha1(name.encode("utf-8")).hexdigest()[:20]
    return q.replace(".", "%2E") if q.strip(".") == "" or q.endswith(".") else q


def picture_folder(folder: Path, db: str) -> Path:
    return folder / f"db-{_safe(db)}"


def find_picture(folder: Path, machine_no: str, db: str = "") -> Optional[Path]:
    # 先找本库自己的图；没有就用原来放在图片文件夹里的那张（旧版也读它），所以各库一开始都有今天的图
    plain = (
        not any(ch in machine_no for ch in '/\\:*?"<>|')
        and ".." not in machine_no
    )
    for where, name in [
        (picture_folder(folder, db), _safe(machine_no)),
        *(
            [(folder, machine_no)] if plain else []
        ),  # the old unencoded name: only a plain file name
    ]:
        for ext in PICTURE_EXTS:
            f = where / f"{name}{ext}"
            if f.exists():
                return f
    return None


def upright_picture(path: Path) -> Optional[bytes]:
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as im:
            if im.getexif().get(0x0112, 1) in (0, 1):
                return None
            kind = im.format if im.format in ("JPEG", "PNG") else "PNG"
            out = io.BytesIO()
            ImageOps.exif_transpose(im).save(
                out, kind, **({"quality": 95} if kind == "JPEG" else {})
            )
            return out.getvalue()
    except Exception:  # a picture file can be broken any way
        logger.exception("picture_unreadable %s", path.name)
        return None


def song_normal(doc) -> ParagraphStyle:
    """The document's Normal style in 宋体 10.5 pt, Chinese text included."""
    n = cast(ParagraphStyle, doc.styles["Normal"])
    n.font.name = "宋体"
    n.font.size = Pt(10.5)
    n.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
    return n


def picture_unreadable(name: str) -> str:
    """What every output shows in place of a picture that cannot be read."""
    return f"［测点图 {name} 无法读取，请重新上传］"


def word_picture(path: Path):
    """给 add_picture 用的图片。bmp 有一种“从上往下存”的写法（高度是负数，Windows 截图常见），
    Word 库读不了，这里在内存里翻成普通写法；原文件不动。其他图片原样返回。"""
    upright = upright_picture(path)
    if upright:
        return io.BytesIO(upright)
    if path.suffix.lower() != ".bmp":
        return str(path)
    data = path.read_bytes()
    if len(data) < 54 or data[:2] != b"BM":
        return str(path)
    offset = struct.unpack_from("<I", data, 10)[0]
    width, height = struct.unpack_from("<ii", data, 18)
    bpp, compression = struct.unpack_from("<HI", data, 28)
    if height >= 0 or compression not in (0, 3):
        return str(path)
    row = ((bpp * width + 31) // 32) * 4
    rows = [
        data[offset + i * row : offset + (i + 1) * row] for i in range(-height)
    ]
    fixed = bytearray(data[:offset]) + b"".join(reversed(rows))
    struct.pack_into("<i", fixed, 22, -height)
    return io.BytesIO(bytes(fixed))


def save_picture(
    folder: Path, db: str, machine_no: str, ext: str, data: bytes
) -> Path:
    where = picture_folder(folder, db)
    where.mkdir(parents=True, exist_ok=True)
    for old_ext in PICTURE_EXTS:
        (where / f"{_safe(machine_no)}{old_ext}").unlink(missing_ok=True)
    out = where / f"{_safe(machine_no)}{ext}"
    write_atomic(out, data)
    return out


def _limits_row(box, cfg: ReportConfig) -> None:
    """限值那一行（表格第二行）；没有限值时表格只有一行。"""
    if not cfg.limits:
        return
    p = setcell(box.rows[1].cells[0], "", CellStyle(align="left"))
    shade(box.rows[1].cells[0], "F2F2F2")
    small(p, "振动限值（Vrms）：" + "　".join(cfg.limits), size=9, color=None)


DEFAULT_NOTE = "注：表中为每个测点每种测量技术的最新一次测量结果，由程序自动读取数据库生成。"


def build(
    machine: Machine,
    rows: List[Reading],
    cfg: ReportConfig,
    out_path: Path,
    now: Optional[datetime.datetime] = None,
) -> Path:
    now = now or clock.now()
    doc = Document()
    song_normal(doc)

    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.top_margin = sec.bottom_margin = Cm(1.4)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.header_distance = sec.footer_distance = Cm(0.8)

    h = sec.header.paragraphs[0]
    h.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if cfg.header_logo and cfg.header_logo.exists():
        h.add_run().add_picture(str(cfg.header_logo), height=Cm(0.9))
    else:
        small(h, cfg.title, size=8)
    para_border(h, "bottom")

    f = sec.footer.paragraphs[0]
    para_border(f, "top")
    tabs = f.paragraph_format.tab_stops
    for pos in (4680, 9360):  # 去掉 Word 页脚样式自带的居中、右对齐制表位
        tabs.add_tab_stop(Twips(pos), WD_TAB_ALIGNMENT.CLEAR)
    tabs.add_tab_stop(Cm(17.4), WD_TAB_ALIGNMENT.RIGHT)
    lines = cfg.footer_lines or [""]
    small(f, lines[0])
    f.add_run("\t")
    small(f, "第 ")
    add_field(f, "PAGE")
    small(f, " 页  共 ")
    add_field(f, "NUMPAGES")
    small(f, " 页")
    for extra in lines[1:]:
        small(sec.footer.add_paragraph(), extra)

    info = doc.add_paragraph()
    info.paragraph_format.space_after = Pt(2)
    for i, t in enumerate(
        [
            f"设备编号：{machine.no}",
            f"设备名称：{machine.name}",
            "打印时间：" + now.strftime("%Y-%m-%d %H:%M"),
        ]
    ):
        r = info.add_run(t + ("\n" if i < 2 else ""))
        r.font.size = Pt(9)
        ea(r, "宋体")

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.paragraph_format.space_after = Pt(6)
    rt = t.add_run(cfg.title)
    rt.bold = True
    rt.font.size = Pt(18)
    ea(rt, "黑体")

    box = doc.add_table(
        rows=2 if cfg.limits else 1, cols=1
    )  # 新装没有限值：不印空的一行
    box.style = "Table Grid"
    box.alignment = WD_TABLE_ALIGNMENT.CENTER
    c0 = box.rows[0].cells[0]
    p = setcell(c0, "")
    pic = find_picture(cfg.picture_dir, machine.no, machine.db)
    if pic:
        p.add_run().add_picture(str(pic), width=Cm(16))
    else:
        small(
            p,
            f"［测点示意图：把 {machine.no}.png 放进 pictures 文件夹，或在 Word 里直接插入］",
            size=10,
            color=LIGHT,
        )
        row_height(box.rows[0], 2600)
    grid(box, [17.4])
    _limits_row(box, cfg)

    doc.add_paragraph().paragraph_format.space_after = Pt(2)

    cols = ["测点编号", "测点名称", "测量技术", "数值", "单位", "测量时间"]
    widths = [2.6, 3.8, 3.2, 1.8, 1.6, 4.4]
    tb = doc.add_table(rows=1, cols=len(cols))
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for j, (c, w) in enumerate(zip(cols, widths)):
        setcell(tb.rows[0].cells[j], c, CellStyle(bold=True, size=9.5))
        shade(tb.rows[0].cells[j], "D9E1F2")
        tb.columns[j].width = Cm(w)
    start = None
    for i, r in enumerate(rows):
        cells = tb.add_row().cells
        vals = [
            r.point_no,
            r.point_name,
            r.technique,
            fmt_value(r.value),
            r.unit,
            fmt_time(r.measured_at),
        ]
        for j, v in enumerate(vals):
            setcell(cells[j], v, CellStyle(size=9))
            cells[j].width = Cm(widths[j])
        if i == 0 or rows[i - 1].point_no != r.point_no:
            start = len(tb.rows) - 1
        elif start is not None:
            for j in (0, 1):
                top = tb.cell(start, j)
                merged = top.merge(tb.cell(len(tb.rows) - 1, j))
                setcell(merged, vals[j], CellStyle(size=9))
    if not rows:
        cells = tb.add_row().cells
        merged = cells[0].merge(cells[-1])
        setcell(
            merged,
            "（数据库里没有这台设备的测量结果）",
            CellStyle(size=9, color=LIGHT),
        )

    grid(tb, widths)

    note = doc.add_paragraph()
    note.paragraph_format.space_before = Pt(3)
    small(note, cfg.note or DEFAULT_NOTE, color=LIGHT)

    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    labels = [x + "：" for x in cfg.ending]
    pairs = [
        (labels[i], labels[i + 1] if i + 1 < len(labels) else "")
        for i in range(0, len(labels), 2)
    ]
    cb = doc.add_table(rows=len(pairs), cols=2)
    cb.style = "Table Grid"
    cb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (a, b) in enumerate(pairs):
        setcell(cb.rows[i].cells[0], a, CellStyle(size=10, align="left"))
        setcell(cb.rows[i].cells[1], b, CellStyle(size=10, align="left"))
        row_height(cb.rows[i], 600)
    grid(cb, [8.7, 8.7])

    if cfg.signatures:
        sig = doc.add_paragraph()
        sig.paragraph_format.space_before = Pt(8)
        for i, line in enumerate(cfg.signatures):
            r = sig.add_run(
                line + "：__________________" + ("\n" if i % 2 else "　　")
            )
            r.font.size = Pt(9.5)
            ea(r, "宋体")

    if cfg.page2:
        doc.add_page_break()
        p2 = doc.add_paragraph()
        r2 = p2.add_run("频谱与时域波形（最新一次）")
        r2.bold = True
        r2.font.size = Pt(12)
        ea(r2, "黑体")
        g = doc.add_table(rows=2, cols=2)
        g.style = "Table Grid"
        g.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i in range(2):
            for j in range(2):
                label = cfg.page2_labels[(2 * i + j) % len(cfg.page2_labels)]
                small(
                    setcell(g.rows[i].cells[j], ""),
                    f"［{label}］",
                    size=9,
                    color=LIGHT,
                )
            row_height(g.rows[i], 3600)
        grid(g, [8.7, 8.7])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def default_name(
    machine: Machine, now: Optional[datetime.datetime] = None
) -> str:
    now = now or clock.now()
    safe = "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in machine.no)
    return f"报告_{safe}_{now.strftime('%Y%m%d-%H%M')}.docx"
