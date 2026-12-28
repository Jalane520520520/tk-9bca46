"""Page layout numbers and the text-fitting and page-count arithmetic of the Word
report (moved out of render_report.py unchanged; render_report.py imports and
re-exports every name)."""

from __future__ import annotations

import dataclasses
import re
from typing import List, NamedTuple, Optional, Sequence, Tuple

from spm_report.model import Machine

BOX_W, BOX_H = 8.0, 5.0
TEXT_LINE = 0.463
TOP_MARGIN, BOTTOM_MARGIN = 2.3, 1.8
WIDTHS = [2.3, 6.0, 2.3, 1.5, 2.0, 3.3]
CELL_PAD = 0.38  # 单元格左右边距合计，cm（Word 默认 0.19 × 2）
ROW_TW = {True: 225, False: 270}
ROW_SIZE = {True: 8.5, False: 9}


def line_tw(size: float) -> int:
    return round(size * 20 * 1.3)


OPEN = "（([【「《“‘"
CLOSE = "）)]】」》”’，。、：；！？"
TOKENS = re.compile(r"[!-,.-~]*-|[!-~]+|.", re.S)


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
    for tok in TOKENS.findall(text):
        tw = wid(tok)
        if cur and w + tw > avail + 1e-9:
            if tok.isspace() or tok in CLOSE:
                cur, w = cur + tok, w + tw
                continue
            carry = cur[-1] if len(cur) > 1 and cur[-1] in OPEN else ""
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
        ROW_TW[dense] + (row_lines(row, dense) - 1) * line_tw(size - 1),
        n * line_tw(size) if n > 2 else 0,
    )


# 下面的数是 2026-10-10 晚用 Word 实际排出来量的（calibrate_pages.py，19 份校准文档，单位 cm，从纸的上边算起）：
#   行距：紧凑（一台设备超过 30 行）0.3962，普通 0.4756；一行的下边不能超过 27.9（= 29.7 − 下边距 1.8）
#   第一页第一行的中心 = 起点 + 0.504 × 限值文字行数。测点图框固定 8 × 5 cm，所以有图没图起点一样
#   续页第一行中心：紧凑 2.501（一页 64 行），普通 2.541
#   工况、结论、签字贴在最后一页的最底部（10/11 改，Word 实测三行在 25.95–27.84）；最后一行中心 + 2.979（紧凑）/ 3.021（普通）
#   超过下边界时算“放不下”，整块到下一页的底部（留出的空比文本框本身大，表格不会和它挤在一起）
# 标题、设备名这些段落的高度会随电脑上的字体差一两毫米，所以这是“预计”，贴着边界时多算不少算。
PAGE_WARN = 10
PAGE_BOTTOM = 27.9
SAFETY = 0.05
LIMIT_LINE = 0.504


class RowSizeLayout(NamedTuple):
    pitch: float
    first_page_start: float
    next_page_start: float
    footer_below_last_row: float


GEOM = {
    True: RowSizeLayout(
        pitch=0.3962,
        first_page_start=10.298,
        next_page_start=2.501,
        footer_below_last_row=2.979,
    ),
    False: RowSizeLayout(
        pitch=0.4756,
        first_page_start=10.315,
        next_page_start=2.541,
        footer_below_last_row=3.021,
    ),
}


NOBOX_FIRST = {True: 5.270, False: 5.286}


def paginate_device(
    n_rows: int,
    n_limit_lines: int,
    last: bool = False,
    box: bool = True,
    heights: Optional[Sequence[float]] = None,
) -> Tuple[List[int], bool]:
    dense = is_dense(n_rows)
    layout = GEOM[dense]
    pitch, y_next = layout.pitch, layout.next_page_start
    bottom = PAGE_BOTTOM - SAFETY
    y0 = (
        layout.first_page_start + LIMIT_LINE * n_limit_lines
        if box
        else NOBOX_FIRST[dense]
    )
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
    return counts, bool(
        last and last_bottom - pitch / 2 + layout.footer_below_last_row > bottom
    )


TWIPS_PER_CM = 567
DENSE_AFTER = 30  # more rows than this on one machine: the smaller row size


def is_dense(n_rows: int) -> bool:
    return n_rows > DENSE_AFTER


def line_step_cm(size: float) -> float:
    """Distance between two wrapped lines of this font size."""
    return line_tw(size) / TWIPS_PER_CM


def row_heights(rows: Sequence[Sequence[str]]) -> List[float]:
    dense = is_dense(len(rows))
    return [row_twips(r, dense) / TWIPS_PER_CM for r in rows]


@dataclasses.dataclass(frozen=True)
class RowSlot:
    """One table row as drawn: its middle (cm from the paper's top), the dense
    flag of its machine, and whether its text wraps (the "no results" line
    does not)."""

    mid: float
    dense: bool
    wrap: bool = True


def cell_text(
    value: str, col: int, slot: RowSlot
) -> Tuple[float, List[Tuple[float, str]]]:
    """Font size and (top, line) pairs of one table cell: the one place the PDF
    and the preview get the rows' text from."""
    size = ROW_SIZE[slot.dense] - (1 if col == 1 else 0)
    lines = wrap_text(value, WIDTHS[col], size) if slot.wrap else [value]
    step = line_step_cm(size)
    return size, [
        (slot.mid - 0.16 + (i - (len(lines) - 1) / 2) * step, line)
        for i, line in enumerate(lines)
    ]


PICTURE_MISSING = "［测点图位置］"


def picture_unreadable(file_name: str) -> str:
    return f"［测点图 {file_name} 无法读取，请重新上传］"


BOX_TOP = 4.1  # the frame of the measuring-point picture, from the paper's top
BOX_PICTURE_NOTE = 2.33  # the "no picture" text, from the frame's top
_BOX_LIMITS_AT = 5.07  # the first limit line, from the frame's top
_BOX_PLAIN_H, _BOX_EMPTY_H = 5.5, 5.02
TITLE_TOP, INFO_TOP = 2.5, 3.53


@dataclasses.dataclass(frozen=True)
class PageShape:
    """What decides page one's numbers besides the texts."""

    n_limits: int
    dense: bool


@dataclasses.dataclass(frozen=True)
class PageOne:
    """Where everything on the first page of a machine goes (cm from the paper's
    top): the PDF and the preview both draw from this."""

    title_size: float
    title_lines: List[str]
    title_tops: List[float]
    info_size: float
    info_lines: List[str]
    info_tops: List[float]
    box_h: float
    limit_offsets: List[float]  # from the frame's top
    first_row: (
        float  # the middle line of the first row's slot is first_row - pitch/2
    )
    head_top: float
    rule_top: float


def page_one(title: str, machine: Machine, shape: PageShape) -> PageOne:
    n_limits, dense = shape.n_limits, shape.dense
    tsize, tlines = title_lines(title)
    isize, ilines = info_lines(info_text(machine))
    first = GEOM[dense].first_page_start + LIMIT_LINE * n_limits
    return PageOne(
        title_size=tsize,
        title_lines=tlines,
        title_tops=[
            TITLE_TOP + i * line_step_cm(tsize) for i in range(len(tlines))
        ],
        info_size=isize,
        info_lines=ilines,
        info_tops=[
            INFO_TOP + i * line_step_cm(isize) for i in range(len(ilines))
        ],
        box_h=_BOX_PLAIN_H + LIMIT_LINE * max(n_limits - 1, 0)
        if n_limits
        else _BOX_EMPTY_H,
        limit_offsets=[
            _BOX_LIMITS_AT + LIMIT_LINE * i for i in range(n_limits)
        ],
        first_row=first,
        head_top=first - 0.66,
        rule_top=first - 0.27,
    )
