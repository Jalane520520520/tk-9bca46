from __future__ import annotations

import base64
import datetime
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from spm_report.host import is_windows

BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_WIN = is_windows()
FOLDER_PICKER = None


def clean_name(text: str) -> str:
    text = BAD_CHARS.sub("", (text or "").strip())
    text = re.sub(r"\.(docx?|pdf)$", "", text, flags=re.IGNORECASE).strip(" .")
    return text[:80]


def out_folder(text: str, default: Path) -> tuple[Path | None, str]:
    text = (text or "").strip()
    if not text:
        return default, ""
    p = Path(text)
    if not p.is_absolute() or not p.is_dir():
        return None, f"保存位置「{text}」不存在，请重新选择文件夹"
    return p, ""


def target_path(
    folder: Path, name: str, ext: str, now: datetime.datetime
) -> Path:
    base = clean_name(name) or f"报告_{now.strftime('%Y%m%d-%H%M%S')}"
    out, k = folder / f"{base}{ext}", 2
    while out.exists():
        out = folder / f"{base}_{k}{ext}"
        k += 1
    return out


_PDF_PS = r"""
$ErrorActionPreference = 'Stop'
$src = $env:SPM_SRC; $dst = $env:SPM_DST
foreach ($id in 'Word.Application', 'KWps.Application', 'Kwps.Application') {
  try { $app = New-Object -ComObject $id } catch { continue }
  try { $app.Visible = $false } catch {}
  try { $app.DisplayAlerts = 0 } catch {}
  try {
    $doc = $app.Documents.Open($src, $false, $true)
    try { $doc.ExportAsFixedFormat($dst, 17) } catch { try { $doc.SaveAs2($dst, 17) } catch { $doc.SaveAs($dst, 17) } }
    $doc.Close(0)
  } catch {}
  try { $app.Quit() } catch {}
  if (Test-Path -LiteralPath $dst) { "OK $id"; exit 0 }
}
exit 1
"""


def to_pdf(docx: Path, pdf: Path, timeout: int = 180) -> tuple[bool, str]:
    if not IS_WIN:
        return False, "本机无法生成 PDF（需安装 Word 或 WPS）"
    enc = base64.b64encode(_PDF_PS.encode("utf-16-le")).decode()
    env = dict(os.environ, SPM_SRC=str(docx), SPM_DST=str(pdf))
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                enc,
            ],
            env=env,
            capture_output=True,
            timeout=timeout,
            creationflags=NO_WINDOW,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "PDF 转换超时：请关闭 Word / WPS 中的弹出窗口后重试"
    except OSError:
        return False, "PDF 转换失败：无法启动 PowerShell"
    if r.returncode == 0 and pdf.exists():
        return True, ""
    return False, "PDF 转换失败：本机未安装 Word 或 WPS，请改选 Word 格式"


_PRINTERS: dict = {
    "at": None,
    "list": [],
}  # None: never asked (0.0 looked fresh just after boot, S-52)


def printers(max_age: float = 60) -> list[str]:
    if not IS_WIN:
        return []
    at = _PRINTERS["at"]
    if at is not None and time.monotonic() - at < max_age:
        return list(_PRINTERS["list"])
    names: list[str] = []
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                (
                    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Printer | "
                    "Select-Object Name,Default | ConvertTo-Json -Compress"
                ),
            ],
            capture_output=True,
            timeout=20,
            creationflags=NO_WINDOW,
            check=False,
        )
        got = json.loads(r.stdout.decode("utf-8", "replace") or "[]")
        got = [got] if isinstance(got, dict) else got
        got.sort(key=lambda p: not p.get("Default"))
        names = [str(p["Name"]) for p in got if p.get("Name")]
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        AttributeError,
        TypeError,
    ):
        names = []  # no PowerShell, a timeout, or an answer that is not a printer list
    _PRINTERS.update(at=time.monotonic(), list=names)
    return names


_PRINT_PS = r"""
$ErrorActionPreference = 'Stop'
$src = $env:SPM_SRC; $prn = $env:SPM_PRN
foreach ($id in 'Word.Application', 'KWps.Application', 'Kwps.Application') {
  try { $app = New-Object -ComObject $id } catch { continue }
  try { $app.Visible = $false } catch {}
  try { $app.DisplayAlerts = 0 } catch {}
  $done = $false; $was = $null
  try { $was = $app.ActivePrinter } catch {}
  try {
    $app.ActivePrinter = $prn
    $doc = $app.Documents.Open($src, $false, $true)
    $doc.PrintOut($false)
    $doc.Close(0); $done = $true
  } catch {}
  if ($was) { try { $app.ActivePrinter = $was } catch {} }
  try { $app.Quit() } catch {}
  if ($done) { "OK $id"; exit 0 }
}
exit 1
"""


def _com_print(path: str, printer: str, timeout: int = 180) -> tuple[bool, str]:
    """WPS 只登记了「打印」（只能打到默认打印机），没有「打印到」：
    改让 Word / WPS 自己打印——先把它的当前打印机换成选的这台，打完换回原来的，不改 Windows 的默认打印机。"""
    enc = base64.b64encode(_PRINT_PS.encode("utf-16-le")).decode()
    env = dict(os.environ, SPM_SRC=str(path), SPM_PRN=printer)
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                enc,
            ],
            env=env,
            capture_output=True,
            timeout=timeout,
            creationflags=NO_WINDOW,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return (
            False,
            "打印状态未确认：请检查 Word / WPS 或打印机是否有弹出窗口，请勿重复点击",
        )
    except OSError:
        return False, "打印失败：无法启动 PowerShell"
    if r.returncode == 0:
        return True, ""
    return (
        False,
        f"无法发送到打印机「{printer}」：请将其设为系统默认打印机，并在打印机中选择「默认打印机」后重试",
    )


def print_to(path: str, printer: str) -> tuple[bool, str]:
    import ctypes

    if printer not in printers():
        return False, f"未找到打印机「{printer}」，请重新选择"
    got = []

    def run():
        got.append(
            ctypes.windll.shell32.ShellExecuteW(
                None, "printto", str(path), f'"{printer}"', None, 0
            )
        )

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(10)
    if th.is_alive():
        return False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击"
    if got and got[0] > 32:
        return True, ""
    return _com_print(str(path), printer)


def pick_folder(initial: str = "") -> tuple[str | None, str]:
    if FOLDER_PICKER is not None:
        return FOLDER_PICKER(initial)
    if not IS_WIN:
        return None, "无法打开文件夹选择窗口，请直接输入保存路径"
    got, err = [], []

    def run():
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError as e:
            err.append(e)
            return
        try:
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            got.append(
                filedialog.askdirectory(
                    parent=root,
                    title="选择报告保存的文件夹",
                    initialdir=initial
                    if initial and os.path.isdir(initial)
                    else None,
                )
            )
            root.destroy()
        except tk.TclError as e:  # Tk cannot start on this screen
            err.append(e)

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(600)
    if err or th.is_alive():
        return None, "无法打开文件夹选择窗口，请直接输入保存路径"
    return (str(Path(got[0])) if got and got[0] else None), ""
