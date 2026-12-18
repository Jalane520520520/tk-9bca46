import datetime
import os

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

doc = Document()
n = doc.styles["Normal"]
n.font.name = "宋体"
n.font.size = Pt(10.5)
n._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")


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


def setcell(  # noqa: PLR0913
    cell, text, bold=False, size=9, align="center", font="宋体", color=None
):
    cell.text = ""
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    p.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
    }[align]
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    ea(r, font)
    if color:
        r.font.color.rgb = color
    return p


sec = doc.sections[0]
sec.page_height = Cm(29.7)
sec.page_width = Cm(21)
sec.top_margin = Cm(1.4)
sec.bottom_margin = Cm(1.4)
sec.left_margin = Cm(1.8)
sec.right_margin = Cm(1.8)

h = sec.header.paragraphs[0]
h.alignment = WD_ALIGN_PARAGRAPH.RIGHT
rh = h.add_run("设备状态监测报告")
rh.font.size = Pt(8)
rh.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
ea(rh, "宋体")
f = sec.footer.paragraphs[0]
f.alignment = WD_ALIGN_PARAGRAPH.CENTER
rf = f.add_run("第 1 页")
rf.font.size = Pt(8)
rf.font.color.rgb = RGBColor(0x80, 0x80, 0x80)

info = doc.add_paragraph()
info.paragraph_format.space_after = Pt(2)
for t in [
    "设备编号：A-0002",
    "设备名称：2#回转齿轮箱",
    "打印时间：" + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
]:
    r = info.add_run(t + "\n")
    r.font.size = Pt(9)
    ea(r, "宋体")

t = doc.add_paragraph()
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
t.paragraph_format.space_after = Pt(6)
rt = t.add_run("旋转机械振动测试报告")
rt.bold = True
rt.font.size = Pt(18)
ea(rt, "黑体")

box = doc.add_table(rows=2, cols=1)
box.style = "Table Grid"
box.alignment = WD_TABLE_ALIGNMENT.CENTER
box.columns[0].width = Cm(17)
c0 = box.rows[0].cells[0]
p = setcell(c0, "", align="center")
r = p.add_run("［测点示意图：手动插入图片，可编辑］")
r.font.size = Pt(10)
r.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
ea(r, "宋体")
trPr = box.rows[0]._tr.get_or_add_trPr()
trh = OxmlElement("w:trHeight")
trh.set(qn("w:val"), "2600")
trh.set(qn("w:hRule"), "atLeast")
trPr.append(trh)
c1 = box.rows[1].cells[0]
shade(c1, "F2F2F2")
p = setcell(c1, "", align="left")
r = p.add_run(
    "振动限值（Vrms）：振动速度 RMS  正常 <4.5 mm/s；预警 4.5–7.1；停机 >7.1。　冲击脉冲 HDm  正常 <21 dB；预警 21–35；停机 >35。"
)
r.font.size = Pt(9)
ea(r, "宋体")

doc.add_paragraph().paragraph_format.space_after = Pt(2)

cols = ["测点编号", "测点名称", "测量技术", "数值", "单位", "测量时间"]
widths = [2.6, 3.2, 3.4, 2.0, 2.0, 3.8]
data = [
    [
        "A-0002-01",
        "电机非驱动端",
        "振动速度值",
        "3.38",
        "mm/s",
        "2026-09-22 08:42",
    ],
    [
        "A-0002-01",
        "电机非驱动端",
        "冲击脉冲 HDm",
        "37",
        "HDn",
        "2026-09-22 08:42",
    ],
    [
        "A-0002-02",
        "电机驱动端",
        "振动速度值",
        "2.10",
        "mm/s",
        "2026-09-22 08:42",
    ],
    [
        "A-0002-02",
        "电机驱动端",
        "冲击脉冲 HDm",
        "19",
        "HDn",
        "2026-09-22 08:42",
    ],
    ["A-0002-03", "泵驱动端", "振动速度值", "4.62", "mm/s", "2026-09-22 08:42"],
    ["A-0002-03", "泵驱动端", "冲击脉冲 HDm", "33", "HDn", "2026-09-22 08:42"],
]
tb = doc.add_table(rows=1, cols=len(cols))
tb.style = "Table Grid"
tb.alignment = WD_TABLE_ALIGNMENT.CENTER
for j, (c, w) in enumerate(zip(cols, widths)):
    setcell(tb.rows[0].cells[j], c, bold=True, size=9.5)
    shade(tb.rows[0].cells[j], "D9E1F2")
    tb.columns[j].width = Cm(w)
for row in data:
    cells = tb.add_row().cells
    for j, v in enumerate(row):
        setcell(cells[j], v, size=9)
        cells[j].width = Cm(widths[j])

note = doc.add_paragraph()
note.paragraph_format.space_before = Pt(3)
rn = note.add_run(
    "注：本表为演示样例，数值取自测试库最新一次测量结果；正式版由程序自动读取数据库，一键生成全部测点。"
)
rn.font.size = Pt(8)
rn.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
ea(rn, "宋体")

doc.add_paragraph().paragraph_format.space_after = Pt(2)
cb = doc.add_table(rows=3, cols=2)
cb.style = "Table Grid"
cb.alignment = WD_TABLE_ALIGNMENT.CENTER
pairs = [("目的：", "测量："), ("工况：", "校核："), ("评价：", "")]
for i, (a, b) in enumerate(pairs):
    setcell(cb.rows[i].cells[0], a, align="left", size=10)
    setcell(cb.rows[i].cells[1], b, align="left", size=10)
    for cc in cb.rows[i].cells:
        trPr = cb.rows[i]._tr.get_or_add_trPr()
        trh = OxmlElement("w:trHeight")
        trh.set(qn("w:val"), "600")
        trPr.append(trh)

sig = doc.add_paragraph()
sig.paragraph_format.space_before = Pt(8)
for line in [
    "工作负责人（签字及日期）：__________________　　专业审核人（签字及日期）：__________________",
    "当班值长（签字及日期）：__________________",
]:
    r = sig.add_run(line + "\n")
    r.font.size = Pt(9.5)
    ea(r, "宋体")

doc.add_page_break()
p2 = doc.add_paragraph()
r2 = p2.add_run("频谱与时域波形（最新一次）")
r2.bold = True
r2.font.size = Pt(12)
ea(r2, "黑体")
g = doc.add_table(rows=2, cols=2)
g.style = "Table Grid"
g.alignment = WD_TABLE_ALIGNMENT.CENTER
labels = [
    "振动　频谱",
    "振动　时域波形",
    "冲击脉冲　频谱",
    "冲击脉冲　时域波形",
]
k = 0
for i in range(2):
    for j in range(2):
        cell = g.rows[i].cells[j]
        p = setcell(cell, "", align="center")
        r = p.add_run("［" + labels[k] + "］\n由 SPM 软件生成插入")
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
        ea(r, "宋体")
        trPr = g.rows[i]._tr.get_or_add_trPr()
        trh = OxmlElement("w:trHeight")
        trh.set(qn("w:val"), "3200")
        trh.set(qn("w:hRule"), "atLeast")
        trPr.append(trh)
        k += 1
n2 = doc.add_paragraph()
rn2 = n2.add_run(
    "注：四张图由 SPM 的 GetSpectrumBitmap / GetTimeSignalBitmap 取最新一次结果生成，四图排在一页。"
)
rn2.font.size = Pt(8)
rn2.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
ea(rn2, "宋体")

os.makedirs("out", exist_ok=True)
doc.save("out/振动测试报告_样例_v2.docx")
print("saved")
