"""Making, printing and opening a report from the form."""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import NamedTuple, Optional, Tuple

from spm_report import (
    config,
    output,
    render_report,
    web_state,
)
from spm_report.host import is_mac, is_windows
from spm_report.page_plan import Selection
from spm_report.report_request import ReportRequest
from spm_report.web_form import page_counts, report_title, select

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


class ReadyReport(NamedTuple):
    """A Report that can be drawn: what it shows and the file it goes to."""

    request: ReportRequest
    sel: Selection
    path: Path
    folder: Path


def ready_report(
    request: ReportRequest, now
) -> Tuple[Optional[ReadyReport], str]:
    """Check a request and pick its file; None and why when it cannot be made."""
    sel, problem = select(request)
    if sel is None:
        return None, problem
    folder, problem = output.out_folder(
        request.file.folder, web_state.STATE["settings"].output_dir
    )
    if folder is None:
        return None, problem
    suffix = ".pdf" if request.file.is_pdf else ".docx"
    path = output.target_path(folder, request.file.name, suffix, now)
    return ReadyReport(request, sel, path, folder), ""


def draw_report(user, ready: ReadyReport, now):
    """Draw a ready Report for this account; returns the new Report, or None and why."""
    try:
        from spm_report.render_pdf import build_pdf

        renderer = (
            build_pdf
            if ready.request.file.is_pdf
            else render_report.build_report
        )
        is_demo = getattr(web_state.STATE["source"], "is_mock", False)
        renderer(
            ready.sel,
            config.load_report(),
            ready.path,
            now=now,
            title=("【演示数据】" if is_demo else "")
            + report_title(ready.request),
            trial=web_state.is_trial(user),
        )
    except PermissionError:
        return (
            None,
            f"无法保存到「{ready.folder}」：同名文件已打开，或文件夹无写入权限",
        )
    key = register_made(ready.path, user[0])
    pages = sum(n for _, n in page_counts(ready.sel))
    machines = len(ready.sel.machines)
    return NewReport(ready.path, machines, pages, ready.sel.decimals, key), ""


def make_report(user, request: ReportRequest, now):
    """Make the Report a request asks for: ready it, then draw it. A route that also
    saves the Admin's settings does the two steps itself, saving in between."""
    ready, problem = ready_report(request, now)
    return draw_report(user, ready, now) if ready else (None, problem)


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


def make_demo(user, now) -> str:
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
    if is_windows():
        # 后台打开：电脑上没有能开 .docx 的软件时，startfile 会一直等「选择应用」窗口关掉，页面就卡着不回（无影真机 11-02）
        threading.Thread(target=_startfile, args=(path,), daemon=True).start()
        return
    try:
        if is_mac():
            subprocess.Popen(["open", path])
    except Exception:  # noqa: BLE001, S110
        pass


def _startfile(path: str) -> None:
    try:
        os.startfile(path)  # noqa: S606
    except Exception:  # noqa: BLE001, S110
        pass
