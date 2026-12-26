"""The page server: the request handler and how it is started."""

from __future__ import annotations

import argparse
import contextlib
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

from spm_report import auth, clock, state_files, web_state
from spm_report.atomic import write_atomic
from spm_report.config import ROOT, load_settings
from spm_report.console import say
from spm_report.host import is_windows
from spm_report.sources import make_source
from spm_report.web_dispatch import RouteMixin
from spm_report.web_get import GetMixin
from spm_report.web_post_admin import PostAdminMixin
from spm_report.web_post_login import PostLoginMixin
from spm_report.web_post_report import PostReportMixin
from spm_report.web_server import (
    LAUNCHER_NAME,
    PORT_FILE,
    NoLicense,
    launcher_dirs,
    running_url,
    safe_console,
)


class Handler(
    RouteMixin, GetMixin, PostLoginMixin, PostReportMixin, PostAdminMixin
):
    activity: Any = None
    open_after = True
    print_after = True
    log_folder = (
        None  # where desktop.log goes; None = the desktop window's folder
    )
    clock = staticmethod(clock.now)

    def log_message(self, format, *args):  # quiet: no request log
        pass

    def do_GET(self):
        self.guard(self._do_GET)

    def do_POST(self):
        self.guard(self._do_POST)


def _page_server():
    """The page server class. A port that something else is already listening on must be refused, so the
    caller can take another one: Windows accepts a second listener on the same port when SO_REUSEADDR is
    set, which the standard server sets (it exists to skip the wait after a restart; Windows has no such wait)."""
    return type(
        "PageServer",
        (ThreadingHTTPServer,),
        {"allow_reuse_address": not is_windows()},
    )


def serve(source_kind: str = "", port: int = 8765, open_browser: bool = True):
    from spm_report import license as lic

    ok, why = lic.check()
    say(why)
    if not ok:
        raise NoLicense(why)
    state_files.forget()
    web_state.STATE["settings"] = load_settings()
    web_state.STATE["source"] = make_source(
        web_state.STATE["settings"], source_kind
    )
    web_state.STATE["settings"].output_dir.mkdir(parents=True, exist_ok=True)
    for note in state_files.notices():
        say(note)
    if auth.needs_setup():
        say("首次运行：请在浏览器中设置管理员密码。")
    try:
        httpd = _page_server()(("127.0.0.1", port), Handler)
    except OSError:
        httpd = _page_server()(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    say("打开浏览器：" + url)
    with contextlib.suppress(
        OSError
    ):  # a read-only folder: a second start opens a new port
        write_atomic(ROOT / PORT_FILE, str(port))
    for d in launcher_dirs():
        with contextlib.suppress(
            OSError
        ):  # an old shortcut that cannot be removed
            (Path(d) / LAUNCHER_NAME).unlink(missing_ok=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    return httpd


def main(argv=None):
    safe_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    url = running_url()
    if url:
        say("已经在运行，打开：" + url)
        if not a.no_browser:
            webbrowser.open(url)
        return
    try:
        httpd = serve(a.source, a.port, not a.no_browser)
    except NoLicense as e:
        from spm_report import license as lic

        if not lic.notify(e.why):
            raise
        httpd = serve(a.source, a.port, not a.no_browser)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
