"""Making, printing and opening a report from the form."""

from __future__ import annotations

import contextlib
import datetime
import os
import subprocess
import threading
from pathlib import Path
from typing import NamedTuple

from spm_report import (
    config,
    output,
    render_report,
    ui_settings,
    web_state,
)
from spm_report.host import is_mac, is_windows, start_in_windows
from spm_report.render_report import ReportOptions
from spm_report.web_form import (
    page_counts,
    save_admin_settings,
    selection,
)

MAX_LINKS = 500  # the newest download links kept; an older link stops working


class Made(NamedTuple):
    """One Report the app made: where it is and which account made it. Only that account may fetch it."""

    path: Path
    owner: str


class NewReport(NamedTuple):
    path: Path
    devices: int
    pages: int
    decimals: int
    key: str  # the name its download link carries


def make_report(user, f, now, request=None):
    sel, problem = selection(f, request)
    if sel is None:
        return None, problem
    devices, items, decimals = sel.devices, sel.items, sel.decimals
    pdf = f.get("fmt", [""])[0] == "pdf"
    folder, problem = output.out_folder(
        f.get("outdir", [""])[0], web_state.STATE["settings"].output_dir
    )
    if folder is None:
        return None, problem
    out = output.target_path(
        folder, f.get("fname", [""])[0], ".pdf" if pdf else ".docx", now
    )
    word = out
    ui = save_admin_settings(f) if "title" in f else ui_settings.load()
    try:
        from spm_report.render_pdf import build_pdf

        renderer = build_pdf if pdf else render_report.build_report
        renderer(
            devices,
            config.load_report(),
            word,
            now=now,
            options=ReportOptions(
                items=items,
                decimals=decimals,
                title=(
                    "【演示数据】"
                    if getattr(web_state.STATE["source"], "is_mock", False)
                    else ""
                )
                + ui["title"],
                thresholds=sel.thresholds,
                shows_every_reading=sel.shows_every_reading,
                trial=web_state.is_trial(user),
            ),
        )
    except PermissionError:
        return (
            None,
            f"无法保存到「{folder}」：同名文件已打开，或文件夹无写入权限",
        )
    key = register_made(out, user[0])
    pages = sum(n for _, n in page_counts(sel))
    return NewReport(out, len(devices), pages, decimals, key), ""


def register_made(path: Path, owner: str) -> str:
    """Remember a Report for its owner; returns the name its download link carries.

    Two Reports with one file name (two folders) must not share a link, so the second gets
    `name~2.docx`, the third `name~3.docx` and so on."""
    made = web_state.STATE.setdefault("made", {})
    key, k = path.name, 2
    entry = Made(path, owner)
    while made.get(key, entry) != entry:
        key = f"{path.stem}~{k}{path.suffix}"
        k += 1
    made[key] = entry
    while len(made) > MAX_LINKS:
        del made[next(iter(made))]
    return key


def make_demo(user, now: datetime.datetime) -> str:
    """Build the demo Report; returns its link name. Only the account that asked may fetch it."""
    from spm_report.demo import build_demo

    out = web_state.STATE["settings"].output_dir / (
        f"演示报告_测试文字行_{now.strftime('%Y%m%d-%H%M%S')}.docx"
    )
    build_demo(out, now)
    return register_made(out, user[0])


def made_file(name: str, user):
    """The Report that link `name` stands for, if `user` made it in this run; else None.

    There is no look in the report folder: a file nobody registered (an old Report from before a
    restart, another account's file, any other file in the folder) is not a link (spec story 49)."""
    if not name or name != os.path.basename(name):
        return None
    entry = web_state.STATE.get("made", {}).get(name)
    if not entry or entry.owner != user[0]:
        return None
    path = entry.path
    return (
        path
        if path.suffix.lower() in (".docx", ".pdf") and path.is_file()
        else None
    )


def print_file(path: str, printer: str = ""):
    if Path(path).suffix.lower() == ".pdf":
        from spm_report.pdf_print import print_pdf

        return print_pdf(path, printer)
    if not is_windows():
        return False, "请在 Windows 上打印"
    if printer:
        return output.print_to(path, printer)
    err = []

    def run():
        try:
            start_in_windows(path, "print")
        except OSError as e:  # no program for the file, or no default printer
            err.append(e)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(10)
    if th.is_alive():
        return False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击"
    if err:
        return False, "无法打印：未安装 Word 或 WPS，或未设置默认打印机"
    return True, ""


def open_file(path: str) -> None:
    if is_windows():
        # 后台打开：电脑上没有能开 .docx 的软件时，startfile 会一直等「选择应用」窗口关掉，页面就卡着不回（无影真机 11-02）
        threading.Thread(target=_startfile, args=(path,), daemon=True).start()
        return
    if is_mac():
        with contextlib.suppress(
            OSError
        ):  # opening is a convenience; the page has the link
            subprocess.Popen(["open", path])


def _startfile(path: str) -> None:
    with contextlib.suppress(
        OSError
    ):  # no program for the file: the page has the link
        start_in_windows(path)
