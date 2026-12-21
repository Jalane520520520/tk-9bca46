"""Starting the server: launcher files, the license gate, the console."""

from __future__ import annotations

import contextlib
import os
import sys
import urllib.request
from pathlib import Path

from spm_report.atomic import write_atomic
from spm_report.config import ROOT
from spm_report.host import is_windows


class NoLicense(SystemExit):
    def __init__(self, why: str):
        super().__init__(2)
        self.why = why


LAUNCHER_NAME = "打开报告.url"


PING = b"SPMReport-running"


PORT_FILE = "运行端口.txt"


def running_url(folder=None):
    f = Path(folder or ROOT) / PORT_FILE
    try:
        url = f"http://127.0.0.1:{int(f.read_text('utf-8').strip())}/"
        with urllib.request.urlopen(url + "ping", timeout=1.5) as r:
            return url if r.read() == PING else None
    except (ValueError, OSError):  # no port file, a bad one, or nothing answers
        return None


def launcher_dirs():
    env = os.environ.get("SPM_LAUNCHER_DIR")
    if env:
        return [Path(env)]
    if not is_windows():
        return []
    up = os.environ.get("USERPROFILE")
    if up:
        return [Path(up) / "Desktop"]
    return [ROOT]


def write_launcher(url, dirs=None):
    written = []
    content = "[InternetShortcut]\nURL=%s\n" % url
    for d in dirs if dirs is not None else launcher_dirs():
        try:
            f = Path(d) / LAUNCHER_NAME
            write_atomic(f, content)
            written.append(f)
        except OSError:  # a folder that cannot be written: skip it
            continue
    return written


def safe_console():
    """Windows 控制台不是中文编码时（英文系统、输出重定向），打印中文会崩溃；改成 UTF-8。"""
    for st in (sys.stdout, sys.stderr):
        if st is None:  # 无窗口版（--windowed）没有控制台，print 自动不输出
            continue
        try:
            "测".encode(st.encoding or "ascii")
        except (UnicodeEncodeError, LookupError):
            reconfigure = getattr(st, "reconfigure", None)
            if reconfigure is None:
                continue  # only a real console stream can change its encoding
            with contextlib.suppress(
                ValueError, OSError
            ):  # keep the old encoding
                reconfigure(
                    encoding="utf-8", errors="replace", line_buffering=True
                )
