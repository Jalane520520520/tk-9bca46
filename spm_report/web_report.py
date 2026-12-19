"""Making, printing and opening a report from the form."""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import NamedTuple

from spm_report import output, ui_settings, web
from spm_report.web_form import (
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


def make_report(user, f):
    sel, problem = selection(f)
    if sel is None:
        return None, problem
    devices, items, decimals, every, thresholds = sel
    now = web.datetime.datetime.now()
    pdf = f.get("fmt", [""])[0] == "pdf"
    folder, problem = output.out_folder(
        f.get("outdir", [""])[0], web.STATE["settings"].output_dir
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

        renderer = build_pdf if pdf else web.build_report
        renderer(
            devices,
            web.load_report(),
            word,
            items=items,
            now=now,
            decimals=decimals,
            title=(
                "【演示数据】"
                if getattr(web.STATE["source"], "is_mock", False)
                else ""
            )
            + ui["title"],
            thresholds=thresholds,
            every=every,
            trial=web._is_trial(user),
        )
    except PermissionError:
        return (
            None,
            f"无法保存到「{folder}」：同名文件已打开，或文件夹无写入权限",
        )
    key = register_made(out, user[0])
    pages = sum(
        n
        for _, n in web.estimate_report_pages(
            devices, web.load_report(), items, decimals, thresholds, every
        )
    )
    return NewReport(out, len(devices), pages, decimals, key), ""


def register_made(path: Path, owner: str) -> str:
    """Remember a Report for its owner; returns the name its download link carries.

    Two Reports with one file name (two folders) must not share a link, so the second gets
    `name~2.docx`, the third `name~3.docx` and so on."""
    made = web.STATE.setdefault("made", {})
    key, k = path.name, 2
    entry = Made(path, owner)
    while made.get(key, entry) != entry:
        key = f"{path.stem}~{k}{path.suffix}"
        k += 1
    made[key] = entry
    while len(made) > MAX_LINKS:
        del made[next(iter(made))]
    return key


def make_demo(user) -> str:
    """Build the demo Report; returns its link name. Only the account that asked may fetch it."""
    from spm_report.demo import build_demo

    now = datetime.datetime.now()  # noqa: TID251
    out = web.STATE["settings"].output_dir / (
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
    entry = web.STATE.get("made", {}).get(name)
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
    if not sys.platform.startswith("win"):
        return False, "请在 Windows 上打印"
    if printer:
        return output.print_to(path, printer)
    err = []

    def run():
        try:
            os.startfile(path, "print")  # noqa: S606
        except Exception as e:  # noqa: BLE001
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
    if sys.platform.startswith("win"):
        # 后台打开：电脑上没有能开 .docx 的软件时，startfile 会一直等「选择应用」窗口关掉，页面就卡着不回（无影真机 11-02）
        threading.Thread(
            target=web._startfile, args=(path,), daemon=True
        ).start()
        return
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
    except Exception:  # noqa: BLE001, S110
        pass


def _startfile(path: str) -> None:
    try:
        os.startfile(path)  # noqa: S606
    except Exception:  # noqa: BLE001, S110
        pass
