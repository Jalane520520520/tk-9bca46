r"""Build the app on this Mac, send what changed to the factory server, swap it in, time every step.

python3 tools/ship_to_server.py               rehearsal in D:\SPM测试\t_swap\rehearsal
python3 tools/ship_to_server.py --install     the installed app (closes it, backs up, swaps, reopens)
--source DIR   tree with spm_report/, queries.sql and ci/app (default: this deal folder)
--backup NAME  backup folder under D:\SPM测试 (default: 旧版备份_<month day_time>)
--full         analyse every import again
"""

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
import zipfile

NAME = "振动测量报告"
ROOT = "D:\\SPM测试\\"
SWAP = ROOT + "t_swap\\"
INSTALLED = ROOT + NAME
REHEARSAL = SWAP + "rehearsal"
TASK = "spm_ship_once"
KEEP = (
    "settings.ini",
    "users.json",
    "license.lic",
    "ui_settings.json",
    "report.ini",
    "report_db.json",
    "machine_id.json",
    "pc_hardware_uuid.json",
    "last_seen.json",
    "license_state.json",
)


class Stop(Exception):
    pass


def stamp(t):
    return datetime.datetime.fromtimestamp(
        t, datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%H:%M:%S")


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def content_hash(path):
    """PyInstaller packs base_library.zip in a different order each time, so a zip is hashed by its members."""
    if str(path).endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            return hashlib.sha256(
                repr(
                    sorted(
                        (i.filename, i.CRC, i.file_size) for i in z.infolist()
                    )
                ).encode()
            ).hexdigest()
    return sha(path)


# ---- factory server ----


def processes(exe):
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    ids, used = (wintypes.DWORD * 8192)(), wintypes.DWORD()
    k.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(used))
    found = []
    for pid in ids[: used.value // 4]:
        h = k.OpenProcess(0x1000, False, pid)
        if h:
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if (
                k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
                and buf.value.lower() == exe.lower()
            ):
                found.append(pid)
            k.CloseHandle(h)
    return found


def port_answers(folder, since):
    f = os.path.join(folder, "运行端口.txt")
    try:
        if os.path.getmtime(f) < since - 1:
            return None
        port = int(pathlib.Path(f).read_text(encoding="utf-8"))
        return urllib.request.urlopen(
            f"http://127.0.0.1:{port}/", timeout=3
        ).status
    except (OSError, ValueError):
        return None


def close_app(exe):
    end, ask_at = time.time() + 35, 0
    while (pids := processes(exe)) and time.time() < end:
        if time.time() >= ask_at:
            # An app that is still starting has no window yet and misses the request.
            for pid in pids:
                subprocess.run(
                    ["taskkill", "/PID", str(pid)],
                    capture_output=True,
                    creationflags=0x08000000,
                    check=False,
                )
            ask_at = time.time() + 2
        time.sleep(0.2)
    return not processes(exe)


def swap(say):
    z = zipfile.ZipFile(SWAP + "new.zip")
    job = json.loads(z.read("job.json"))
    target, backup, send = job["target"], job["backup"], job["send"]
    if target not in (INSTALLED, REHEARSAL):
        raise Stop("unexpected target " + target)
    exe = os.path.join(target, NAME + ".exe")
    if not os.path.exists(exe):
        raise Stop("no app in " + target)
    if os.path.exists(backup):
        raise Stop("backup folder already exists: " + backup)

    def path(base, k):
        return os.path.join(base, *k.split("/"))

    fresh = backup + ".new"
    shutil.rmtree(fresh, ignore_errors=True)
    for k in send:
        z.extract(k, fresh)
        if content_hash(path(fresh, k)) != job["manifest"][k]:
            raise Stop("damaged in transfer: " + k)
    other = [
        k
        for k, h in job["manifest"].items()
        if k not in send
        and (
            not os.path.exists(path(target, k))
            or content_hash(path(target, k)) != h
        )
    ]
    if other:
        raise Stop(
            f"{len(other)} more installed files differ from the build: {other[:5]}"
        )
    say("checked the files")
    kept = {
        f: sha(os.path.join(target, f))
        for f in KEEP
        if os.path.exists(os.path.join(target, f))
    }
    if not close_app(exe):
        raise Stop("the app did not close by itself, nothing changed")
    say("closed the app")
    done = []
    try:
        for k in send:
            old, bak = path(target, k), path(backup, k)
            os.makedirs(os.path.dirname(bak), exist_ok=True)
            if os.path.exists(old):
                shutil.copy2(old, bak)
                if sha(old) != sha(bak):
                    raise Stop("bad backup of " + k)
        for k in send:
            done.append(k)
            os.makedirs(os.path.dirname(path(target, k)), exist_ok=True)
            shutil.copyfile(path(fresh, k), path(target, k))
            if content_hash(path(target, k)) != job["manifest"][k]:
                raise Stop("bad copy of " + k)
        if any(sha(os.path.join(target, f)) != h for f, h in kept.items()):
            raise Stop("a settings file changed")
        ok = True
        say(
            f"backed up and replaced {len(send)} files, {len(kept)} settings files unchanged"
        )
    except Exception:  # noqa: BLE001
        ok = False
        say("FAILED " + traceback.format_exc())
        stuck = []
        for k in done:
            try:
                if os.path.exists(path(backup, k)):
                    shutil.copy2(path(backup, k), path(target, k))
                else:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(path(target, k))
            except OSError as e:
                stuck.append(f"{k} ({e.strerror})")
        say(f"old files put back: {len(done) - len(stuck)}")
        if stuck:
            say(f"NOT PUT BACK, compare with {backup}: " + ", ".join(stuck))
    shutil.rmtree(fresh, ignore_errors=True)
    started = time.time()
    subprocess.Popen([exe], cwd=target)
    status = None
    while status != 200 and time.time() < started + 30:
        time.sleep(0.2)
        status = port_answers(target, started)
    pids = processes(exe)
    say(f"started the app: process {pids}, port answers {status}")
    say("exe " + sha(exe))
    if target == REHEARSAL:
        say(f"closed the rehearsal copy: {close_app(exe)}")
    return ok and bool(pids) and status == 200


def swap_task():
    t = [time.time()]
    with open(SWAP + "ship.log", "w", encoding="utf-8") as log:

        def say(text):
            now = time.time()
            print(
                f"{stamp(t[0])} {now - t[0]:5.1f} s  {text}",
                file=log,
                flush=True,
            )
            t[0] = now

        try:
            result = "ok" if swap(say) else "failed"
        except BaseException as e:  # noqa: BLE001
            say(f"STOPPED {type(e).__name__}: {e}")
            result = "failed"
        print("RESULT " + result, file=log, flush=True)


def on_server():
    log = SWAP + "ship.log"
    if os.path.exists(log):
        os.remove(log)
    quiet = {"capture_output": True, "creationflags": 0x08000000}
    t = time.time()
    made = subprocess.run(
        [
            "schtasks",
            "/Create",
            "/F",
            "/TN",
            TASK,
            "/SC",
            "ONCE",
            "/ST",
            "23:59",
            "/IT",
            "/TR",
            f"{ROOT}python\\pythonw.exe {SWAP}ship.py --swap-task",
        ],
        **quiet,
        check=False,
    )
    try:
        if (
            made.returncode
            or subprocess.run(
                ["schtasks", "/Run", "/TN", TASK], **quiet, check=False
            ).returncode
        ):
            raise Stop("the one-time task did not start")
        text = ""
        while "RESULT " not in text and time.time() < t + 120:
            time.sleep(0.2)
            text = (
                pathlib.Path(log).read_text(encoding="utf-8")
                if os.path.exists(log)
                else ""
            )
    finally:
        gone = (
            subprocess.run(
                ["schtasks", "/Delete", "/F", "/TN", TASK], **quiet, check=False
            ).returncode
            == 0
        )
    print(text.strip())
    print(f"one-time task removed: {gone}")


def main():
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--install", action="store_true")
    p.add_argument(
        "--source",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parents[1],
    )
    p.add_argument("--backup")
    p.add_argument("--full", action="store_true")
    p.add_argument("--on-server", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--swap-task", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    try:
        if a.swap_task:
            swap_task()
        elif a.on_server:
            on_server()
        else:
            # The Mac half is a sibling file; the factory server gets this file alone and never gets here.
            from ship_mac import ship

            ship(a)
    except Stop as e:
        sys.exit(f"STOP: {e}")


if __name__ == "__main__":
    # ship_mac imports this file by its name, so it must be this very module and not a second copy
    sys.modules.setdefault("ship_to_server", sys.modules[__name__])
    main()
