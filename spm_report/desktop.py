from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from spm_report.atomic import write_atomic
from spm_report.config import ROOT

TITLE = "振动测量报告"
RUNTIME_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def profile_dir(root=ROOT, base=None):
    if base is None:
        base = Path(
            os.environ.get(
                "LOCALAPPDATA", str(Path.home() / "Library/Application Support")
            )
        )
    identity = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[
        :16
    ]
    return Path(base) / "SPMReport" / ("desktop-" + identity)


def _append_log(folder, message, *args):
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            folder / "desktop.log",
            maxBytes=256_000,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        handler.handle(
            logging.LogRecord(
                "spm.desktop", logging.INFO, "", 0, message, args, None
            )
        )
        handler.close()
    except OSError:
        pass


def log_event(folder, stage, error=None):
    _append_log(
        folder,
        "%s shell=1%s",
        stage,
        " error=" + type(error).__name__ if error else "",
    )


def fault_text(error):
    """Traceback lines and the error name. A message can hold what the user typed, so it is kept only for the
    kinds that cannot: disk and file errors (number and reason, not the name) and bad text or JSON (position only)."""
    parts, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError) and error.errno:
            message = "[Errno %s] %s" % (error.errno, error.strerror)
        elif isinstance(error, (json.JSONDecodeError, UnicodeError)):
            message = str(error)[:300]
        else:
            message = ""
        parts.append(
            "".join(traceback.format_tb(error.__traceback__))
            + type(error).__name__
            + (": " + message if message else "")
        )
        error = error.__cause__ or error.__context__
    return "Traceback (most recent call last):\n" + "\n-- caused by --\n".join(
        reversed(parts)
    )


def log_fault(folder, route, error):
    """An error nobody planned for; route is 'METHOD /path' without the query string."""
    _append_log(folder, "fault %s\n%s", route, fault_text(error))


def notify(message):
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
    else:
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(TITLE, message, parent=root)
            root.destroy()
        except Exception:  # noqa: BLE001
            print(message, file=sys.stderr)  # noqa: T201


ERROR_ALREADY_EXISTS = 183
DOTNET_MIN = 394802  # pywebview 6.2.1 WinForms / .NET 4.6.2


def runtime_version():
    import winreg

    key = "SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\" + RUNTIME_ID
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):  # noqa: PLR1702
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(
                    hive, key, 0, winreg.KEY_READ | view
                ) as handle:
                    version = winreg.QueryValueEx(handle, "pv")[0]
                if isinstance(version, str) and any(
                    int(x) for x in version.split(".")
                ):
                    return version
            except (OSError, ValueError):
                continue
    return ""


def windows_runtime():
    return bool(runtime_version())


def dotnet_release():
    import winreg

    key = r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full"
    best = 0
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view
            ) as handle:
                best = max(best, int(winreg.QueryValueEx(handle, "Release")[0]))
        except (OSError, ValueError, TypeError):
            continue
    return best


def windows_dotnet():
    return dotnet_release() >= DOTNET_MIN


class Instance:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.owner = False
        self.lock = self.sock = self.mutex = self.event = None
        self.record = self.folder / "activate.json"
        identity = hashlib.sha256(
            (str(self.folder.resolve()) + str(Path.home())).encode()
        ).hexdigest()
        self.name = "Local\\SPMReport-" + identity
        if sys.platform == "win32":
            from ctypes import wintypes

            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            for name, args, result in (
                (
                    "CreateMutexW",
                    [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR],
                    wintypes.HANDLE,
                ),
                (
                    "CreateEventW",
                    [
                        ctypes.c_void_p,
                        wintypes.BOOL,
                        wintypes.BOOL,
                        wintypes.LPCWSTR,
                    ],
                    wintypes.HANDLE,
                ),
                ("SetEvent", [wintypes.HANDLE], wintypes.BOOL),
                (
                    "WaitForSingleObject",
                    [wintypes.HANDLE, wintypes.DWORD],
                    wintypes.DWORD,
                ),
                ("ReleaseMutex", [wintypes.HANDLE], wintypes.BOOL),
                ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
            ):
                function = getattr(self.kernel, name)
                function.argtypes, function.restype = args, result

    def acquire(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            ctypes.set_last_error(0)
            self.mutex = self.kernel.CreateMutexW(None, True, self.name)
            existed = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
            if not self.mutex:
                raise OSError("mutex")
            self.owner = not existed
            self.event = self.kernel.CreateEventW(
                None, False, False, self.name + "-activate"
            )
            if not self.event:
                raise OSError("event")
            return self.owner
        import fcntl

        self.lock = (self.folder / "instance.lock").open("a+b")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        self.owner = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.token = secrets.token_hex(24)
        write_atomic(
            self.record,
            json.dumps(
                {"port": self.sock.getsockname()[1], "token": self.token}
            ),
        )
        self.record.chmod(0o600)
        return True

    def activate(self):
        if sys.platform == "win32":
            return bool(self.kernel.SetEvent(self.event))
        for _ in range(20):
            try:
                data = json.loads(self.record.read_text())
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.sendto(
                        data["token"].encode(), ("127.0.0.1", int(data["port"]))
                    )
                return True
            except (OSError, ValueError, KeyError):
                time.sleep(0.05)
        return False

    def wait_activation(self, timeout=0.25):
        if sys.platform == "win32":
            return (
                self.kernel.WaitForSingleObject(self.event, int(timeout * 1000))
                == 0
            )
        self.sock.settimeout(timeout)
        try:
            data, _ = self.sock.recvfrom(256)
            return secrets.compare_digest(data, self.token.encode())
        except (socket.timeout, OSError):
            return False

    def close(self):
        if sys.platform == "win32":
            if self.event:
                self.kernel.CloseHandle(self.event)
                self.event = None
            if self.mutex:
                if self.owner:
                    self.kernel.ReleaseMutex(self.mutex)
                self.kernel.CloseHandle(self.mutex)
                self.mutex = None
        else:
            if self.sock:
                self.sock.close()
                self.sock = None
            if self.owner:
                self.record.unlink(missing_ok=True)
            if self.lock:
                self.lock.close()
                self.lock = None
        self.owner = False


class Activity:
    def __init__(self):
        self.condition = threading.Condition()
        self.active = 0
        self.stopping = False

    def enter(self):
        with self.condition:
            if self.stopping:
                return False
            self.active += 1
            return True

    def leave(self):
        with self.condition:
            self.active -= 1
            self.condition.notify_all()

    def begin_close(self):
        with self.condition:
            self.stopping = True
            return self.active == 0

    def cancel_close(self):
        with self.condition:
            self.stopping = False

    def wait_idle(self, timeout):
        with self.condition:
            return self.condition.wait_for(lambda: self.active == 0, timeout)


class CloseController:
    def __init__(self, activity, window, timeout=30):
        self.activity, self.window, self.timeout = activity, window, timeout
        self.ready = False
        self.worker = None
        self.lock = threading.Lock()

    def status(self, text):
        self.window.evaluate_js(
            "(function(){var n=document.getElementById('desktop-close');"
            "if(!n){n=document.createElement('div');n.id='desktop-close';"
            "n.style.cssText='position:fixed;top:0;left:0;right:0;z-index:9999;"
            "background:#bb2227;color:white;padding:12px;font-size:16px';"
            "document.body.appendChild(n);}n.textContent="
            + json.dumps(text, ensure_ascii=False)
            + ";})()"
        )

    def closing(self):
        with self.lock:
            if self.ready:
                return True
            if self.activity.begin_close():
                self.ready = True
                return True
            if self.worker and self.worker.is_alive():
                return False
            self.worker = threading.Thread(target=self._drain, daemon=True)
            self.worker.start()
            return False

    def _drain(self):
        try:
            self.status("正在完成当前操作，完成后关闭，请勿重复打印。")
            if self.activity.wait_idle(self.timeout):
                self.ready = True
                self.window.destroy()
            else:
                self.activity.cancel_close()
                self.status(
                    "当前操作尚未结束，窗口未关闭。请检查打印或保存状态后重试。"
                )
        except Exception:  # noqa: BLE001
            self.activity.cancel_close()


def remove_port_record(path, port):
    try:
        if Path(path).read_text("utf-8").strip() == str(port):
            Path(path).unlink()
    except OSError:
        pass


def load_gui():
    import webview

    return webview


def run_window(gui, source="", debug=False, folder=None):  # noqa: PLR0913
    from spm_report import license as lic
    from spm_report import output, web

    folder = Path(folder or profile_dir())
    instance = Instance(folder)
    server = thread = None
    stopped = threading.Event()
    activity = Activity()
    old_activity = getattr(web.Handler, "activity", None)
    old_picker = output.FOLDER_PICKER
    try:  # noqa: PLR1702
        if not instance.acquire():
            log_event(folder, "existing_instance")
            if not instance.activate():
                log_event(folder, "activation_send_failed")
                notify("程序正在启动，请稍候。")
            else:
                log_event(folder, "activation_sent")
            return 0
        if web.running_url():
            notify("旧版程序仍在运行。请先关闭旧版程序，再打开独立窗口。")
            return 2
        try:
            server = web.serve(source, port=0, open_browser=False)
        except web.NoLicense as error:
            if not lic.notify(error.why):
                return 2
            server = web.serve(source, port=0, open_browser=False)
        web.Handler.activity = activity
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True,
        )
        thread.start()
        url = "http://127.0.0.1:%d/" % server.server_address[1]
        gui.settings["ALLOW_DOWNLOADS"] = True
        gui.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
        window = gui.create_window(
            TITLE,
            url,
            width=1180,
            height=740,
            min_size=(780, 580),
            background_color="#ececec",
        )
        closer = CloseController(activity, window)
        window.events.closing += closer.closing
        renderer_failed = threading.Event()
        page_loaded = threading.Event()
        startup_failed = threading.Event()
        window.events.loaded += page_loaded.set

        def check_renderer(renderer):
            if sys.platform == "win32" and renderer != "edgechromium":
                renderer_failed.set()
                return (
                    False  # Explicitly forbid pywebview's legacy IE fallback.
                )
            return True

        window.events.initialized += check_renderer

        def pick_folder(initial=""):
            try:
                chosen = window.create_file_dialog(
                    gui.FileDialog.FOLDER, directory=initial or ""
                )
                return (str(chosen[0]), "") if chosen else (None, "")
            except Exception as error:  # noqa: BLE001
                log_event(folder, "folder_dialog_failed", error)
                return None, "无法打开文件夹选择窗口，请直接输入保存路径"

        output.FOLDER_PICKER = pick_folder

        def watch_activation():
            deadline = time.monotonic() + 30
            while not stopped.is_set():
                if not page_loaded.is_set() and time.monotonic() > deadline:
                    startup_failed.set()
                    log_event(folder, "page_load_timeout")
                    try:
                        window.destroy()
                    except Exception as error:  # noqa: BLE001
                        log_event(folder, "failed_window_cleanup", error)
                    return
                if instance.wait_activation(0.25):
                    log_event(folder, "activation_received")
                    try:
                        window.restore()
                        window.show()
                        log_event(folder, "window_restored")
                    except Exception as error:  # noqa: BLE001
                        log_event(folder, "activate_failed", error)

        activation_thread = threading.Thread(
            target=watch_activation, daemon=True
        )
        activation_thread.start()
        log_event(folder, "window_start")
        gui.start(
            gui="edgechromium" if sys.platform == "win32" else None,
            debug=debug,
            private_mode=False,
            storage_path=str(folder / "webview"),
        )
        if renderer_failed.is_set():
            notify(
                "WebView2 窗口无法启动。请修复 Microsoft Edge WebView2 运行时后重试。"
            )
            return 2
        if startup_failed.is_set():
            notify(
                "软件页面未能加载，窗口已关闭。请重新打开；仍失败时请联系供应商。"
            )
            return 2
        log_event(folder, "window_closed")
        return 0
    finally:
        stopped.set()
        try:
            if server:
                activity.begin_close()
                try:
                    if thread and thread.is_alive():
                        server.shutdown()
                        thread.join(3)
                    if activity.wait_idle(30):
                        close = getattr(web.STATE.get("source"), "close", None)
                        if close:
                            close()
                    else:
                        log_event(folder, "shutdown_timeout")
                finally:
                    server.server_close()
                    remove_port_record(
                        web.ROOT / web.PORT_FILE, server.server_address[1]
                    )
        finally:
            web.Handler.activity = old_activity
            output.FOLDER_PICKER = old_picker
            if "activation_thread" in locals():
                activation_thread.join(1)
            instance.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--source", default="")
    parser.add_argument("--debug", action="store_true", help="仅源码开发调试")
    args = parser.parse_args(argv)
    folder = profile_dir()
    try:
        if sys.platform == "win32" and not windows_runtime():
            notify(
                "缺少 Microsoft Edge WebView2 运行时。请使用供应商提供的离线安装包安装后重试。"
            )
            return 2
        if sys.platform == "win32" and not windows_dotnet():
            notify(
                "缺少 .NET Framework 4.6.2 或更新版本。请联系供应商安装离线运行组件后重试。"
            )
            return 2
        gui = load_gui()
        return run_window(
            gui,
            source=args.source,
            debug=args.debug and not getattr(sys, "frozen", False),
            folder=folder,
        )
    except Exception as error:  # noqa: BLE001
        log_event(folder, "startup_failed", error)
        notify(
            "软件窗口未能打开。请重新打开程序；仍失败时请将本机 desktop.log 交给供应商检查。"
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
