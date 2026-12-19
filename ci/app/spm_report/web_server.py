"""Starting the server: launcher files, the license gate, main."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

from spm_report import auth, state_files, web
from spm_report.atomic import write_atomic


class NoLicense(SystemExit):
    def __init__(self, why: str):
        super().__init__(2)
        self.why = why


LAUNCHER_NAME = "打开报告.url"


PING = b"SPMReport-running"


PORT_FILE = "运行端口.txt"


def running_url(folder=None):
    f = Path(folder or web.ROOT) / PORT_FILE
    try:
        url = f"http://127.0.0.1:{int(f.read_text('utf-8').strip())}/"
        with urllib.request.urlopen(url + "ping", timeout=1.5) as r:
            return url if r.read() == PING else None
    except Exception:  # noqa: BLE001
        return None


def launcher_dirs():
    env = os.environ.get("SPM_LAUNCHER_DIR")
    if env:
        return [Path(env)]
    if os.name != "nt":
        return []
    up = os.environ.get("USERPROFILE")
    if up:
        return [Path(up) / "Desktop"]
    return [web.ROOT]


def write_launcher(url, dirs=None):
    written = []
    content = "[InternetShortcut]\nURL=%s\n" % url
    for d in dirs if dirs is not None else web.launcher_dirs():
        try:
            f = Path(d) / LAUNCHER_NAME
            write_atomic(f, content)
            written.append(f)
        except Exception:  # noqa: BLE001, S112
            continue
    return written


def _print(*args, **kwargs):
    """print, looked up on spm_report.web first so a test can replace it there."""
    getattr(web, "print", print)(*args, **kwargs)


def _page_server():
    """The page server class. A port that something else is already listening on must be refused, so the
    caller can take another one: Windows accepts a second listener on the same port when SO_REUSEADDR is
    set, which the standard server sets (it exists to skip the wait after a restart; Windows has no such wait)."""
    return type(
        "PageServer",
        (web.ThreadingHTTPServer,),
        {"allow_reuse_address": sys.platform != "win32"},
    )


def serve(source_kind: str = "", port: int = 8765, open_browser: bool = True):
    from spm_report import license as lic

    ok, why = lic.check()
    _print(why, flush=True)
    if not ok:
        raise NoLicense(why)
    state_files.forget()
    web.STATE["settings"] = web.load_settings()
    web.STATE["source"] = web.make_source(web.STATE["settings"], source_kind)
    web.STATE["settings"].output_dir.mkdir(parents=True, exist_ok=True)
    for note in state_files.notices():
        _print(note, flush=True)
    if auth.needs_setup():
        _print("第一次运行：请在浏览器里给管理员设一个密码", flush=True)
    try:
        httpd = _page_server()(("127.0.0.1", port), web.Handler)
    except OSError:
        httpd = _page_server()(("127.0.0.1", 0), web.Handler)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    _print("打开浏览器：" + url, flush=True)
    try:
        from spm_report.atomic import write_atomic

        write_atomic(web.ROOT / PORT_FILE, str(port))
    except Exception:  # noqa: BLE001, S110
        pass
    for d in web.launcher_dirs():
        try:
            (Path(d) / LAUNCHER_NAME).unlink(missing_ok=True)
        except Exception:  # noqa: BLE001, S110
            pass
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    return httpd


def _safe_console():
    """Windows 控制台不是中文编码时（英文系统、输出重定向），打印中文会崩溃；改成 UTF-8。"""
    for st in (sys.stdout, sys.stderr):
        if st is None:  # 无窗口版（--windowed）没有控制台，print 自动不输出
            continue
        try:
            "测".encode(st.encoding or "ascii")
        except (UnicodeEncodeError, LookupError):
            try:
                st.reconfigure(  # pyright: ignore[reportAttributeAccessIssue]
                    encoding="utf-8", errors="replace", line_buffering=True
                )
            except Exception:  # noqa: BLE001, S110
                pass


def main(argv=None):
    web._safe_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    url = web.running_url()
    if url:
        _print("已经在运行，打开：" + url, flush=True)
        if not a.no_browser:
            webbrowser.open(url)
        return
    try:
        httpd = web.serve(a.source, a.port, not a.no_browser)
    except NoLicense as e:
        from spm_report import license as lic

        if not lic.notify(e.why):
            raise
        httpd = web.serve(a.source, a.port, not a.no_browser)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
