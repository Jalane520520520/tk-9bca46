from __future__ import annotations

import contextlib
import faulthandler
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class _App:
    def __init__(self, browser, port, t0):
        self.browser, self.port, self.t0, self.errors = browser, port, t0, []

    def step(self, name):
        print(f"{time.time() - self.t0:5.1f}s  {name}", flush=True)

    def page(self, path="/", width=1366, height=768):
        pg = self.browser.new_page(viewport={"width": width, "height": height})
        pg.set_default_timeout(15000)
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.goto(f"http://127.0.0.1:{self.port}{path}")
        self.step(f"打开 {path}")
        return pg

    def login(self, pg, user="admin", pw="pw-123456"):
        pg.fill("input[name=user]", user)
        pg.fill("input[name=password]", pw)
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#gobtn")
        pg.wait_for_function(
            "!/–|准备中/.test(document.getElementById('pages').textContent)"
        )
        self.step("登录进主窗口")

    def shot(self, pg, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(path))
        self.step(f"截图 {Path(path).name}")


@contextlib.contextmanager
def app(source="csv", limit=60):
    t0 = time.time()
    faulthandler.dump_traceback_later(limit, exit=True)
    from spm_report import auth, quick, ui_settings, web, web_state

    d = Path(tempfile.mkdtemp())
    auth.USERS_PATH = d / "users.json"
    ui_settings.PATH, quick.PATH, quick.LAST_PATH = (
        d / "ui.json",
        d / "q.json",
        d / "last.json",
    )
    auth.set_password("admin", "pw-123456", role="admin")
    web.Handler.open_after = web.Handler.print_after = False
    httpd = web.serve(source, port=0, open_browser=False)
    web_state.STATE["settings"].output_dir = d
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    from playwright.sync_api import sync_playwright

    try:  # noqa: PLR1702
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            a = _App(browser, httpd.server_address[1], t0)
            a.step("程序 + Chrome 起好")
            try:
                yield a
            finally:
                browser.close()
                if a.errors:
                    print("页面报错：", a.errors, flush=True)
                a.step("完")
    finally:
        httpd.shutdown()
        faulthandler.cancel_dump_traceback_later()
