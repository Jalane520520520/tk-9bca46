import datetime
import sys
from pathlib import Path

import calibrate_pages as cal
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from spm_report.render_report import DEFAULT_ITEMS, _picture_file, table_rows  # noqa: PLC2701
from spm_report.render_word import add_field, find_picture
from spm_report.sources.csvdump import CsvSource

NOW = datetime.datetime(2026, 10, 10, 10, 0)
LIMIT = "速度 RMS（mm/sec）：正常 2.8　预警 4.5　停机 7.2"
BLACK = RGBColor(0, 0, 0)
ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
}


def run(p, text, size=10.5, bold=False, font="宋体", color=BLACK):  # noqa: PLR0913
    r = p.add_run(text)
    r.font.size, r.bold, r.font.name = Pt(size), bold, font
    r.font.color.rgb = color
    r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
    return r


def put(cell, text, size=10, bold=False, align="left", font="宋体"):  # noqa: PLR0913
    p = cell.paragraphs[0]
    p.alignment = ALIGN[align]
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    run(p, text, size, bold, font)
    return p


def edges(cell, **kw):
    tcPr = cell._tc.get_or_add_tcPr()
    b = tcPr.find(qn("w:tcBorders"))
    if b is None:
        b = OxmlElement("w:tcBorders")
        tcPr.append(b)
    for side in ("top", "left", "bottom", "right"):
        if side in kw:
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:val"), "single" if kw[side] else "nil")
            e.set(qn("w:sz"), str(kw[side]))
            e.set(qn("w:color"), kw.get("color", "000000"))
            b.append(e)


def shade(cell, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def height(row, cm, exact=False):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:trHeight")
    h.set(qn("w:val"), str(int(cm * 567)))
    h.set(qn("w:hRule"), "exact" if exact else "atLeast")
    trPr.append(h)


def table(doc, rows, widths, grid=False):  # noqa: PLR0913
    t = doc.add_table(rows=rows, cols=len(widths))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    if grid:
        t.style = "Table Grid"
    lay = OxmlElement("w:tblLayout")  # 列宽固定，Word 不自己重排
    lay.set(qn("w:type"), "fixed")
    t._tbl.tblPr.append(lay)
    for g, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        g.set(qn("w:w"), str(int(w * 567)))
    for r in t.rows:
        for c, w in zip(r.cells, widths):
            c.width = Cm(w)
    return t


def base():
    doc = Document()
    n = doc.styles["Normal"]
    n.font.name, n.font.size = "宋体", Pt(10.5)
    n._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    n.paragraph_format.space_after = n.paragraph_format.space_before = Pt(0)
    s = doc.sections[0]
    s.page_height, s.page_width = Cm(29.7), Cm(21)
    s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = (
        Cm(2.4),
        Cm(1.8),
        Cm(1.8),
        Cm(1.8),
    )
    s.header_distance = Cm(0.8)
    p = s.header.paragraphs[0]
    run(p, "第 ", 9)
    add_field(p, "PAGE", size=9)
    run(p, " 页", 9)
    for line in (
        "打印时间：" + NOW.strftime("%Y-%m-%d %H:%M"),
        "数据来源：SPM Condmaster",
    ):
        run(s.header.add_paragraph(), line, 9)
    return doc


def finish(doc):
    """表格后面 Word 一定要有一个段落；压到 1 磅高，不占地方，也不会单独掉到下一页。"""
    tail = doc.add_paragraph()
    tail.add_run().font.size = Pt(1)
    tail.paragraph_format.line_spacing = Pt(1)
    return doc


def title(doc, size=18, after=8):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(after)
    run(p, "旋转机械振动测量报告", size, True, "黑体")
    return p


def picture(cell, pics, machine):
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pic = find_picture(Path(pics), machine.no)
    h = 0.46
    if pic:
        shp = p.add_run().add_picture(_picture_file(pic), width=Cm(8))
        if shp.height > Cm(5):
            shp.width, shp.height = int(shp.width * Cm(5) / shp.height), Cm(5)
        h = shp.height / Cm(1)
    else:
        run(p, "［测点图位置］", 10, color=RGBColor(0x80, 0x80, 0x80))
    p.paragraph_format.space_before = p.paragraph_format.space_after = Cm(
        (5 - h) / 2
    )


def groups(rows):
    out = []
    for r in rows:
        if r[0]:
            out.append([r[0], r[1], []])
        out[-1][2].append(tuple(r[2:]))
    return out


def design_a(m, rows, pics):
    doc = base()
    title(doc)
    info = table(doc, 1, [2.4, 4.6, 2.4, 8.0], grid=True)
    for c, (txt, bold) in zip(
        info.rows[0].cells,
        [
            ("设备编号", True),
            (m.no, False),
            ("设备名称", True),
            (m.name, False),
        ],
    ):
        put(c, txt, 10.5, bold, "center" if bold else "left")
        if bold:
            shade(c, "E7E7E7")
    height(info.rows[0], 0.75)
    box = table(doc, 2, [17.4], grid=True)
    edges(box.rows[0].cells[0], top=0)
    picture(box.rows[0].cells[0], pics, m)
    put(box.rows[1].cells[0], LIMIT, 10.5, align="center")
    height(box.rows[1], 0.7)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    W = [2.4, 6.8, 1.9, 1.5, 1.6, 3.2]
    gs = groups(rows)
    t = table(doc, 1 + len(rows), W, grid=True)
    for c, txt in zip(
        t.rows[0].cells,
        ["测点", "测点名称", "测量技术", "单位", "测量值", "测量时间"],
    ):
        put(c, txt, 10, True, "center")
        shade(c, "E7E7E7")
    height(t.rows[0], 0.7)
    i = 1
    for no, name, vals in gs:
        for k, (tech, unit, val, tm) in enumerate(vals):
            cells = t.rows[i + k].cells
            height(t.rows[i + k], 0.47)
            put(cells[2], tech, 9.5, align="center")
            put(cells[3], unit, 9.5, align="center")
            put(cells[4], val, 9.5, align="center")
            put(cells[5], tm, 9.5, align="center")
        a = t.cell(i, 0).merge(t.cell(i + len(vals) - 1, 0))
        b = t.cell(i, 1).merge(t.cell(i + len(vals) - 1, 1))
        put(a, no, 10, True, "center")
        put(b, name, 9)
        i += len(vals)
    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    end = table(doc, 3, [3.6, 5.1, 3.6, 5.1], grid=True)
    labels = [
        ("工况", "结论"),
        ("工作负责人\n（签字及日期）", "专业审核人\n（签字及日期）"),
        ("当班值长\n（签字及日期）", ""),
    ]
    for r, (l1, l2) in zip(end.rows, labels):
        height(r, 0.8)
        put(r.cells[0], l1, 10, True, "center")
        shade(r.cells[0], "E7E7E7")
        put(r.cells[2], l2, 10, True, "center")
        if l2:
            shade(r.cells[2], "E7E7E7")
    return finish(doc)


def design_b(m, rows, pics):
    doc = base()
    title(doc, 20, 4)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    run(p, f"设备编号：{m.no}　　　设备名称：{m.name}", 11)
    box = table(doc, 1, [17.4], grid=True)
    picture(box.rows[0].cells[0], pics, m)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before, p.paragraph_format.space_after = (
        Pt(4),
        Pt(5),
    )
    run(p, LIMIT, 10.5)
    W = [2.3, 6.8, 1.9, 1.5, 1.7, 3.2]
    t = table(doc, 1 + len(rows), W)
    for j, (c, txt) in enumerate(
        zip(
            t.rows[0].cells,
            ["测点", "测点名称", "测量技术", "单位", "测量值", "测量时间"],
        )
    ):
        put(c, txt, 10.5, True, "right" if j == 4 else "left", "黑体")
        edges(c, top=18, bottom=8)
    height(t.rows[0], 0.75)
    i = 1
    gs = groups(rows)
    for g, (no, name, vals) in enumerate(gs):  # noqa: PLR1702
        for k, (tech, unit, val, tm) in enumerate(vals):
            cells = t.rows[i].cells
            height(t.rows[i], 0.48, exact=True)
            put(cells[0], no if k == 0 else "", 10, True)
            put(cells[1], name if k == 0 else "", 9)
            put(cells[2], tech, 9.5)
            put(cells[3], unit, 9.5)
            put(cells[4], val, 10.5, align="right", font="Times New Roman")
            put(cells[5], "　" + tm, 10, font="Times New Roman")
            if k == len(vals) - 1:
                last = g == len(gs) - 1
                for c in cells:
                    edges(
                        c,
                        bottom=18 if last else 4,
                        color="000000" if last else "9A9A9A",
                    )
            i += 1
    for txt, before in [
        (
            "工　　况：______________________________　　结　　论：______________________________",
            14,
        ),
        (
            "工作负责人（签字及日期）：__________________　　专业审核人（签字及日期）：__________________",
            11,
        ),
        ("当班值长（签字及日期）：__________________", 11),
    ]:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(before)
        run(p, txt, 10.5)
    return finish(doc)


def design_c(m, rows, pics):
    doc = base()
    title(doc, 18, 4)
    band = table(doc, 1, [17.4])
    shade(band.rows[0].cells[0], "333333")
    p = put(band.rows[0].cells[0], "", 11)
    run(
        p,
        f"　设备编号：{m.no}　　　设备名称：{m.name}",
        11,
        True,
        "黑体",
        RGBColor(255, 255, 255),
    )
    height(band.rows[0], 0.7)
    finish(doc)
    box = table(doc, 2, [17.4], grid=True)
    picture(box.rows[0].cells[0], pics, m)
    edges(box.rows[0].cells[0], bottom=0)
    edges(box.rows[1].cells[0], top=0)
    put(box.rows[1].cells[0], LIMIT, 10.5, align="center")
    finish(doc)
    W = [5.4, 3.0, 4.0, 5.0]
    gs = groups(rows)
    t = table(doc, 1 + len(rows) + len(gs), W)
    for j, (c, txt) in enumerate(
        zip(t.rows[0].cells, ["测量技术", "单位", "测量值", "测量时间"])
    ):
        put(
            c,
            ("　" if j == 0 else "") + txt,
            10,
            True,
            "left" if j == 0 else "center",
        )
        edges(c, bottom=12)
    height(t.rows[0], 0.65)
    i = 1
    for no, name, vals in gs:  # noqa: PLR1702
        head = t.cell(i, 0).merge(t.cell(i, 3))
        shade(head, "E4E4E4")
        p = put(head, "", 10.5)
        run(p, f"　{no}", 10.5, True, "黑体")
        run(p, f"　　{name}", 10)
        height(t.rows[i], 0.46)
        i += 1
        for k, (tech, unit, val, tm) in enumerate(vals):
            cells = t.rows[i].cells
            height(t.rows[i], 0.45, exact=True)
            put(cells[0], "　" + tech, 9.5)
            put(cells[1], unit, 9.5, align="center")
            put(cells[2], val, 10, True, "center")
            put(cells[3], tm, 9.5, align="center")
            if k < len(vals) - 1:
                for c in cells:
                    edges(c, bottom=2, color="C8C8C8")
            i += 1
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    end = table(doc, 2, [5.8, 5.8, 5.8], grid=True)
    wk = end.cell(0, 0).merge(end.cell(0, 2))
    put(
        wk, "　工况：　　　　　　　　　　　　　　　　　　　　结论：", 10.5, True
    )
    height(end.rows[0], 0.7)
    for c, txt in zip(
        end.rows[1].cells, ["工作负责人", "专业审核人", "当班值长"]
    ):
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
        p = c.paragraphs[0]
        run(p, f" {txt}（签字及日期）", 9.5, True)
    height(end.rows[1], 1.15)
    return finish(doc)


def main(pics):
    src = CsvSource()
    m = [x for x in src.list_machines("BONM") if x.no == "YM-7001"][0]
    rows = table_rows(src.readings("BONM", m), DEFAULT_ITEMS)
    out = Path("out/design")
    out.mkdir(parents=True, exist_ok=True)
    cal.WORD_DIR.mkdir(parents=True, exist_ok=True)
    names = {
        "design_A": ("设计A_正式表格", design_a),
        "design_B": ("设计B_三线表", design_b),
        "design_C": ("设计C_按测点分块", design_c),
    }
    for key, (_, fn) in names.items():
        fn(m, rows, pics).save(str(cal.WORD_DIR / f"{key}.docx"))
    cal.to_pdf(list(names))
    import pymupdf

    for key, (label, _) in names.items():
        (out / f"{label}.pdf").write_bytes(
            (cal.WORD_DIR / f"{key}.pdf").read_bytes()
        )
        (out / f"{label}.docx").write_bytes(
            (cal.WORD_DIR / f"{key}.docx").read_bytes()
        )
        d = pymupdf.open(str(out / f"{label}.pdf"))
        d[0].get_pixmap(dpi=110).save(str(out / f"{label}.png"))
        d[0].get_pixmap(dpi=55).save(str(cal.WORD_DIR / f"{key}_small.png"))
        print(label, "页数", d.page_count)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "pictures")
