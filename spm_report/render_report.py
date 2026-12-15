from __future__ import annotations

import dataclasses
import datetime
import io
import re
import struct
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    Optional,
    Sequence,
    Tuple,
    Union,
)

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from spm_report.config import ReportConfig
from spm_report.model import Machine, Reading
from spm_report.render_word import (
    LIGHT,
    add_field,
    ea,
    find_picture,
    row_height,
    setcell,
    small,
    upright_picture,
)

ITEMS: List[Tuple[str, str]] = [
    ("HDm", "HDn"),
    ("HDc", "HDn"),
    ("位移 Rms", "µm"),
    ("速度 RMS", "mm/sec"),
    ("加速度 Rms", "m/s²"),
    ("速度峰值", "mm/sec"),
    ("速度峰峰值", "mm/sec"),
    ("HDrp", "dB"),
]
TECH_ITEMS: Dict[int, List[str]] = {
    1: ["HDm", "HDc"],
    2: ["位移 Rms", "速度 RMS", "加速度 Rms", "速度峰值", "速度峰峰值"],
    4: ["HDrp"],
}
DEFAULT_ITEMS = ["HDm", "HDc", "速度 RMS", "HDrp"]
NO_DATA = "..."
ABNORMAL = "..."
WHOLE_UNITS = ("HDn", "dB")
COLS = ["测点", "测点名称", "测量技术", "单位", "测量值", "测量时间"]
WARN = "\u26a0"
ALARM_TITLE, ALARM_WORD = "报警统计", "故障"
WARN_COLOR = RGBColor(0xF5, 0xA6, 0x00)


def over_limit(label: str, value: Optional[float], thresholds) -> bool:
    th = (thresholds or {}).get(label) or {}
    limits = [th[k] for k in ("预警", "停机") if th.get(k) is not None]
    return value is not None and bool(limits) and value >= min(limits)


BOX_W, BOX_H = 8.0, 5.0
_TEXT_LINE = 0.463
TOP_MARGIN, BOTTOM_MARGIN = 2.3, 1.8
WIDTHS = [2.3, 6.0, 2.3, 1.5, 2.0, 3.3]
CELL_PAD = 0.38  # 单元格左右边距合计，cm（Word 默认 0.19 × 2）
ROW_TW = {True: 225, False: 270}
ROW_SIZE = {True: 8.5, False: 9}


def _line_tw(size: float) -> int:
    return round(size * 20 * 1.3)


_OPEN = "（([【「《“‘"
_CLOSE = "）)]】」》”’，。、：；！？"
_TOKENS = re.compile(r"[!-,.-~]*-|[!-~]+|.", re.S)


def wrap_text(text: str, width_cm: float, size: float) -> List[str]:
    em = size * 2.54 / 72
    avail = width_cm - CELL_PAD

    def wid(s: str) -> float:
        return sum(
            em
            * (
                0.5
                if ord(c) < 0x2E80 and not (0xFF01 <= ord(c) <= 0xFF60)
                else 1.0
            )
            for c in s
        )

    lines, cur, w = [], "", 0.0
    for tok in _TOKENS.findall(text):  # noqa: PLR1702
        tw = wid(tok)
        if cur and w + tw > avail + 1e-9:
            if tok.isspace() or tok in _CLOSE:
                cur, w = cur + tok, w + tw
                continue
            carry = cur[-1] if len(cur) > 1 and cur[-1] in _OPEN else ""
            lines.append(cur[: len(cur) - len(carry)])
            cur, w = carry, wid(carry)
        if tw > avail + 1e-9:
            for ch in tok:
                cw = wid(ch)
                if cur and w + cw > avail + 1e-9:
                    lines.append(cur)
                    cur, w = "", 0.0
                cur, w = cur + ch, w + cw
        else:
            cur, w = cur + tok, w + tw
    return lines + [cur] if cur or not lines else lines


TITLE_PT, TITLE_MIN_PT = 18, 8
PAGE_TEXT_W = 17.4
TITLE_FIT_W = 16.2


def title_size(title: str) -> float:
    text = (title or "").strip()
    if not text:
        return float(TITLE_PT)
    for pt in range(TITLE_PT, TITLE_MIN_PT - 1, -1):
        if len(wrap_text(text, TITLE_FIT_W + CELL_PAD, pt)) <= 1:
            return float(pt)
    return float(TITLE_MIN_PT)


def title_lines(title: str) -> Tuple[float, List[str]]:
    size = title_size(title)
    return size, wrap_text((title or "").strip(), TITLE_FIT_W + CELL_PAD, size)


INFO_PT, INFO_MIN_PT = 10.5, 7.0


def info_text(machine: Machine) -> str:
    return f"设备编号：{machine.no}　　设备名称：{machine.name}"


def info_lines(text: str) -> Tuple[float, List[str]]:
    size = INFO_PT
    while (
        size > INFO_MIN_PT
        and len(wrap_text(text, PAGE_TEXT_W + CELL_PAD, size)) > 1
    ):
        size -= 0.5
    return size, wrap_text(text, PAGE_TEXT_W + CELL_PAD, size)


def row_lines(row: Sequence[str], dense: bool) -> int:
    size = ROW_SIZE[dense]
    return max(
        [1]
        + [
            len(wrap_text(v, WIDTHS[j], size - (1 if j == 1 else 0)))
            for j, v in enumerate(row)
            if v
        ]
    )


def row_twips(row: Sequence[str], dense: bool) -> int:
    size = ROW_SIZE[dense]
    # 测量技术列用正文字号，行距比名称列大；折到三行以上，只按名称列的行距算会让文字压到下一行（两行还放得下）
    n = max(
        [0]
        + [
            len(wrap_text(v, WIDTHS[j], size))
            for j, v in enumerate(row)
            if v and j != 1
        ]
    )
    return max(
        ROW_TW[dense] + (row_lines(row, dense) - 1) * _line_tw(size - 1),
        n * _line_tw(size) if n > 2 else 0,
    )


def fmt2(v: Optional[float], decimals: int = 2) -> str:
    if v is None:
        return "—"
    q = Decimal(1).scaleb(-decimals)
    got = Decimal(repr(v)).quantize(q, rounding=ROUND_HALF_UP)
    return str(abs(got) if got == 0 else got)


def fmt_time(t) -> str:
    return "—" if t is None else t.strftime("%Y-%m-%d %H:%M")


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


def table_rows(  # noqa: PLR0913
    readings: Iterable[Reading],
    items: Sequence[str],
    decimals: int = 2,
    every: bool = False,
    thresholds=None,
) -> List[List[str]]:
    names: Dict[str, str] = {}
    by_point: Dict[str, Dict[str, List[Reading]]] = {}
    units = dict(ITEMS)
    for r in readings:
        names.setdefault(r.point_no, r.point_name)
        slot = by_point.setdefault(r.point_no, {})
        label = r.technique or r.outside
        if label:
            units[label] = r.unit
            found = slot.setdefault(label, [])
            if r.technique:
                found.append(r)
    rows = []
    alarms: List[Tuple[str, str, str, str]] = []
    for point in sorted(by_point):  # noqa: PLR1702
        first = True
        for label in [
            i for i in dict.fromkeys(items) if i in by_point[point]
        ] or [""]:
            unit = units.get(label, "")
            found = sorted(
                by_point[point].get(label, []),
                key=lambda r: r.measured_at or datetime.datetime.min,
                reverse=True,
            )
            setups = list(dict.fromkeys(r.setup for r in found))
            groups = (
                [[r for r in found if r.setup == s] for s in setups]
                if len(setups) > 1
                else [found]
            )
            for r in [r for g in groups for r in (g if every else g[:1])] or [
                None
            ]:
                shown_label = (
                    f"{label}（{r.setup}）"
                    if r and r.setup and len(setups) > 1
                    else label
                )
                if r is None:
                    value = NO_DATA
                elif r.value is None:
                    value = ABNORMAL
                else:
                    value = fmt2(r.value, decimals)
                    try:
                        shown = float(value)
                    except ValueError:
                        shown = r.value
                    if over_limit(label, shown, thresholds):
                        value += " " + WARN
                rows.append(
                    [
                        point if first else "",
                        names[point] if first else "",
                        shown_label,
                        unit,
                        value,
                        fmt_time(r.measured_at if r else None),
                    ]
                )
                first = False
                if value.endswith(WARN) and (point, shown_label) not in [
                    a[:2] for a in alarms
                ]:
                    alarms.append((point, shown_label, unit, value))
    if alarms:
        rows.append([""] * len(COLS))
        rows.append([ALARM_TITLE, f"共 {len(alarms)} 项", "", "", "", ""])
        rows += [
            [point, names[point], label, unit, value, ALARM_WORD]
            for point, label, unit, value in alarms
        ]
    return rows


def _cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def _picture_file(path: Path):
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
    height = _TEXT_LINE
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if pic:
        try:
            shape = p.add_run().add_picture(_picture_file(pic), width=Cm(BOX_W))
            if shape.height > Cm(BOX_H):
                shape.width = int(shape.width * Cm(BOX_H) / shape.height)
                shape.height = Cm(BOX_H)
            height = shape.height / Cm(1)
        except Exception:  # noqa: BLE001
            small(
                p,
                f"［测点图 {pic.name} 无法读取，请重新上传］",
                size=10,
                color=LIGHT,
            )
    else:
        small(p, "［测点图位置］", size=10, color=LIGHT)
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
        dense = len(rows) > 30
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


UNITS = dict(ITEMS)


# One set of limits for every device, or a callable giving each device its own.
ThresholdsArg = Union[
    Dict[str, Dict[str, float]],
    Callable[[str], Dict[str, Dict[str, float]]],
    None,
]


def th_of(thresholds, no: str):
    return thresholds(no) if callable(thresholds) else thresholds


def limit_lines(
    thresholds: Dict[str, Dict[str, float]], decimals: Optional[int] = None
) -> List[str]:
    lines = []
    for label, _ in ITEMS:
        th = thresholds.get(label) or {}
        parts = [
            f"{lv} {th[lv]:g}"
            if decimals is None
            else f"{lv} {fmt2(th[lv], decimals)}"
            for lv in ("正常", "预警", "停机")
            if th.get(lv) is not None
        ]
        if parts:
            lines.append(f"{label}（{UNITS[label]}）：" + "　".join(parts))
    return lines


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


# 下面的数是 2026-10-10 晚用 Word 实际排出来量的（calibrate_pages.py，19 份校准文档，单位 cm，从纸的上边算起）：
#   行距：紧凑（一台设备超过 30 行）0.3962，普通 0.4756；一行的下边不能超过 27.9（= 29.7 − 下边距 1.8）
#   第一页第一行的中心 = 起点 + 0.504 × 限值文字行数。测点图框固定 8 × 5 cm，所以有图没图起点一样
#   续页第一行中心：紧凑 2.501（一页 64 行），普通 2.541
#   工况、结论、签字贴在最后一页的最底部（10/11 改，Word 实测三行在 25.95–27.84）；最后一行中心 + 2.979（紧凑）/ 3.021（普通）
#   超过下边界时算“放不下”，整块到下一页的底部（留出的空比文本框本身大，表格不会和它挤在一起）
# 标题、设备名这些段落的高度会随电脑上的字体差一两毫米，所以这是“预计”，贴着边界时多算不少算。
PAGE_WARN = 10
_PAGE_BOTTOM = 27.9
_SAFETY = 0.05
_LIMIT_LINE = 0.504
_GEOM = {
    True: (0.3962, 10.298, 2.501, 2.979),
    False: (0.4756, 10.315, 2.541, 3.021),
}


_NOBOX_FIRST = {True: 5.270, False: 5.286}


def paginate_device(  # noqa: PLR0913
    n_rows: int,
    n_limit_lines: int,
    last: bool = False,
    box: bool = True,
    heights: Optional[Sequence[float]] = None,
) -> Tuple[List[int], bool]:
    dense = n_rows > 30
    pitch, y_first, y_next, tail = _GEOM[dense]
    bottom = _PAGE_BOTTOM - _SAFETY
    y0 = y_first + _LIMIT_LINE * n_limit_lines if box else _NOBOX_FIRST[dense]
    n = max(n_rows, 1)
    hs = list(heights)[:n] if heights else []
    hs += [pitch] * (n - len(hs))

    counts, top, k = [], y0 - pitch / 2, 0
    while k < n:
        c = 0
        while k < n and top + hs[k] <= bottom + 1e-9:
            top += hs[k]
            c += 1
            k += 1
        if c == 0 and counts:
            top += hs[k]
            c, k = 1, k + 1
        counts.append(c)
        if k < n:
            top = y_next - pitch / 2
    last_bottom = top
    return counts, bool(last and last_bottom - pitch / 2 + tail > bottom)


def row_heights(rows: Sequence[Sequence[str]]) -> List[float]:
    dense = len(rows) > 30
    return [row_twips(r, dense) / 567 for r in rows]


def estimate_device_pages(  # noqa: PLR0913
    n_rows: int,
    n_limit_lines: int,
    last: bool = False,
    box: bool = True,
    heights: Optional[Sequence[float]] = None,
) -> int:
    counts, tail_alone = paginate_device(
        n_rows, n_limit_lines, last, box, heights
    )
    return len(counts) + (1 if tail_alone else 0)


def estimate_report_pages(  # noqa: PLR0913
    devices: List[Tuple[Machine, List[Reading]]],
    cfg: ReportConfig,
    items: Sequence[str] = tuple(DEFAULT_ITEMS),
    decimals: int = 2,
    thresholds: ThresholdsArg = None,
    every: bool = False,
) -> List[Tuple[str, int]]:
    out = []
    for i, (m, readings) in enumerate(devices):
        th = th_of(thresholds, m.no)
        n_limits = len(limit_lines(th)) if th is not None else len(cfg.limits)
        rows = table_rows(readings, items, decimals, every, th)
        out.append(
            (
                m.no,
                estimate_device_pages(
                    len(rows),
                    n_limits,
                    last=(i == len(devices) - 1),
                    box=True,
                    heights=row_heights(rows),
                ),
            )
        )
    return out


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
    every: bool = False,
    trial: bool = False,
) -> Path:
    now = now or datetime.datetime.now()  # noqa: TID251
    doc = new_document(now, trial)
    if title is not None:
        cfg = dataclasses.replace(cfg, title=title)
    base = cfg
    for i, (m, readings) in enumerate(devices):
        th = th_of(thresholds, m.no)
        cfg = (
            dataclasses.replace(base, limits=limit_lines(th, decimals))
            if th is not None
            else base
        )
        rows = table_rows(readings, items, decimals, every, th)
        _device_page(doc, m, rows, cfg, now, first=(i == 0))
    alone = (
        paginate_device(
            len(rows),
            len(cfg.limits),
            last=True,
            box=True,
            heights=row_heights(rows),
        )[1]
        if devices
        else False
    )
    _end_block(doc, alone)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path
