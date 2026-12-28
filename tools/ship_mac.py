"""Build the app on this Mac, send what changed to the factory server, swap it in, time every step.

python3 tools/ship_mac.py               rehearsal in D:\\SPM测试\\t_swap\\rehearsal
python3 tools/ship_mac.py --install     the installed app (closes it, backs up, swaps, reopens)
--source DIR   tree with spm_report/, queries.sql and ci/app (default: this deal folder)
--backup NAME  backup folder under D:\\SPM测试 (default: 旧版备份_<month day_time>)
--full         analyse every import again
"""

import argparse
import ast
import base64
import contextlib
import hashlib
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import time
import zipfile

import ship_to_server as core
from ship_to_server import (
    INSTALLED,
    NAME,
    REHEARSAL,
    ROOT,
    SWAP,
    Stop,
    content_hash,
    sha,
    stamp,
)

HOME = pathlib.Path.home()
WARM = HOME / ".local/spm-build/fast"
APP = WARM / "app"
DIST = APP / "dist" / NAME
OUT = WARM / "out"
WINE = HOME / ".local/Wine Devel.app/Contents/Resources/wine/bin/wine"
RELEASE_PUB = "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw="
RELAY = "203.0.113.10"
RELAY_KEY = "REPLACE_WITH_RELAY_HOST_KEY"
HTTP_PORT = 18765
SERVER_SSH = "-i /root/.ssh/spm_server_1215 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"

FAST_SPEC = """
from PyInstaller.config import CONF
from PyInstaller.loader.pyimod01_archive import ZlibArchiveReader
from PyInstaller.utils.misc import load_py_data_struct
full = 'build/%(name)s/'
modules = load_py_data_struct(full + 'PYZ-00.toc')[1]
scripts = [e for e in load_py_data_struct(full + 'PKG-00.toc')[2] if e[2] == 'PYSOURCE']
compiled = ZlibArchiveReader(full + 'PYZ-00.pyz')
CONF['code_cache'][id(modules)] = {
    n: compiled.extract(n) for n, src, _ in modules
    if src != '-' and n in compiled.toc and n.split('.')[0] != 'spm_report'}
pyz = PYZ(modules)
exe = EXE(pyz, scripts, [], exclude_binaries=True, name='%(name)s', console=False, icon=['spm.ico'])
""" % {"name": NAME}


class Clock:
    def __init__(self):
        self.t0 = self.last = time.time()
        self.rows = []

    def add(self, step, start, secs):
        self.rows.append((step, start, secs))
        print(f"{stamp(start)}  {secs:6.1f} s  {step}", flush=True)

    def mark(self, step):
        now = time.time()
        self.add(step, self.last, now - self.last)
        self.last = now


def sync(source):
    def run(*a):
        return subprocess.run(
            ["rsync", "-rc", "--exclude", "__pycache__", *map(str, a)],
            check=True,
        )

    run(
        "--exclude",
        "spm_report",
        "--exclude",
        "queries.sql",
        "--exclude",
        "dist",
        "--exclude",
        "build",
        f"{source}/ci/app/",
        f"{APP}/",
    )
    run("--delete", f"{source}/spm_report/", f"{APP}/spm_report/")
    run(f"{source}/queries.sql", APP)
    if RELEASE_PUB not in (APP / "spm_report/license.py").read_text("utf-8"):
        raise Stop("the release public key is not in license.py")


def import_signature():
    files = sorted([*(APP / "spm_report").rglob("*.py"), APP / "run_web.py"])
    found = set()
    for f in files:
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Import):
                found |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                found |= {
                    "." * n.level + f"{n.module or ''}:{a.name}"
                    for a in n.names
                }
    text = repr(
        [
            [str(f.relative_to(APP)) for f in files],
            sorted(found),
            sha(APP / "run_web.py"),
            sha(APP / "spm.ico"),
        ]
    )
    return hashlib.sha256(text.encode()).hexdigest()


def source_hash():
    files = sorted(
        p
        for p in APP.rglob("*")
        if p.is_file()
        and not {"build", "dist", "__pycache__"} & set(p.relative_to(APP).parts)
        and p.suffix != ".spec"
    )
    return hashlib.sha256(
        repr([(str(p.relative_to(APP)), sha(p)) for p in files]).encode()
    ).hexdigest()


def pyinstaller(*args):
    env = dict(
        os.environ,
        WINEPREFIX=str(HOME / ".wine-spm"),
        WINEDEBUG="-all",
        WINEDLLOVERRIDES="mscoree,mshtml=",
    )
    with open(OUT / "ship_build.log", "wb") as log:
        rc = subprocess.run(
            [
                str(WINE),
                r"..\.build-venv\Scripts\python.exe",
                "-m",
                "PyInstaller",
                "--noconfirm",
                *args,
            ],
            cwd=APP,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=600,
        ).returncode
    if rc:
        raise Stop(f"PyInstaller failed, see {OUT / 'ship_build.log'}")


def build(full):
    signature, record = import_signature(), OUT / "full_build.sig"
    source, built_from = source_hash(), OUT / "built_from.sig"
    if not full and built_from.exists() and built_from.read_text() == source:
        return "source unchanged, nothing to build"
    built_from.unlink(missing_ok=True)
    if full or not record.exists() or record.read_text() != signature:
        record.unlink(missing_ok=True)
        pyinstaller(
            "--onedir",
            "--windowed",
            "--icon",
            "spm.ico",
            "--name",
            NAME,
            "--collect-submodules",
            "spm_report",
            "run_web.py",
        )
        record.write_text(signature)
        kind = "full"
    else:
        (APP / "fast.spec").write_text(FAST_SPEC, "utf-8")
        built = APP / "build/fast" / f"{NAME}.exe"
        built.unlink(missing_ok=True)
        pyinstaller("fast.spec")
        shutil.copy2(built, DIST)
        kind = "fast"
    shutil.copy2(APP / "queries.sql", DIST)
    built_from.write_text(source)
    return kind


def pack(shipped_file, target, backup):
    files = [
        DIST / f"{NAME}.exe",
        DIST / "queries.sql",
        *(p for p in (DIST / "_internal").rglob("*") if p.is_file()),
    ]
    manifest = {p.relative_to(DIST).as_posix(): content_hash(p) for p in files}
    shipped = (
        json.loads(shipped_file.read_text("utf-8"))
        if shipped_file.exists()
        else {}
    )
    send = [k for k in manifest if shipped.get(k) != manifest[k]]
    serve = OUT / "serve"
    shutil.rmtree(serve, ignore_errors=True)
    serve.mkdir()
    job = {
        "target": target,
        "backup": backup,
        "manifest": manifest,
        "send": send,
    }
    with zipfile.ZipFile(serve / "new.zip", "w") as z:
        z.writestr("job.json", json.dumps(job, ensure_ascii=False))
        for k in send:
            z.write(DIST / k, k, zipfile.ZIP_DEFLATED)
    shutil.copy2(core.__file__, serve / "ship.py")
    return serve, manifest, send


@contextlib.contextmanager
def open_tunnel(serve):
    hosts = OUT / "relay_hosts"
    if not hosts.exists():
        hosts.write_text(
            subprocess.run(
                ["ssh-keyscan", "-p", "8443", "-t", "ed25519", RELAY],
                capture_output=True,
                text=True,
            ).stdout
        )
    if (
        RELAY_KEY
        not in subprocess.run(
            ["ssh-keygen", "-lf", hosts], capture_output=True, text=True
        ).stdout
    ):
        hosts.unlink()
        raise Stop("the relay host key does not match")
    ip = subprocess.run(
        ["ipconfig", "getifaddr", "en0"], capture_output=True, text=True
    ).stdout.strip()
    if not ip:
        raise Stop(
            "en0 has no address: connect this Mac to the network on en0, then run again"
        )
    children = []
    try:
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "http.server",
                    str(HTTP_PORT),
                    "--bind",
                    "127.0.0.1",
                    "--directory",
                    str(serve),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        )
        children.append(
            subprocess.Popen(
                [
                    "sh",
                    "-c",
                    'while :; do "$@"; sleep 1; done',
                    "sh",
                    "ssh",
                    "-F",
                    "/dev/null",
                    "-b",
                    ip,
                    "-p",
                    "8443",
                    "-N",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "IdentitiesOnly=yes",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    f"UserKnownHostsFile={hosts}",
                    "-o",
                    "ExitOnForwardFailure=yes",
                    "-o",
                    "ServerAliveInterval=15",
                    "-i",
                    str(HOME / ".ssh/phone_mac_tunnel_ed25519"),
                    "-R",
                    f"127.0.0.1:2223:127.0.0.1:{HTTP_PORT}",
                    f"mac-tunnel@{RELAY}",
                ],
                start_new_session=True,
            )
        )
        yield
    finally:
        for c in children:
            # macOS answers "not permitted" for a child that already ended; the next one must still be stopped
            with contextlib.suppress(PermissionError, ProcessLookupError):
                os.killpg(c.pid, signal.SIGTERM)


def aliyun(action, *args):
    out = subprocess.run(
        [
            "aliyun",
            "ecs",
            action,
            "--profile",
            "claude",
            "--RegionId",
            "cn-guangzhou",
            *args,
        ],
        capture_output=True,
        text=True,
    )
    if out.returncode:
        raise Stop(f"aliyun {action}: {out.stderr[-300:]}")
    return json.loads(out.stdout)


def on_relay(script, timeout):
    job = aliyun(
        "RunCommand",
        "--Type",
        "RunShellScript",
        "--InstanceId.1",
        "i-7xv7se8pshuc1izau8qe",
        "--ContentEncoding",
        "Base64",
        "--CommandContent",
        base64.b64encode(script.encode()).decode(),
        "--Timeout",
        str(timeout),
    )["InvokeId"]
    end = time.time() + timeout + 20
    while time.time() < end:
        time.sleep(0.5)
        try:
            r = aliyun(
                "DescribeInvocationResults",
                "--InvokeId",
                job,
                "--ContentEncoding",
                "PlainText",
            )
        except Stop as e:
            print(f"    status query failed, asking again: {str(e)[:60]}")
            continue
        r = r["Invocation"]["InvocationResults"]["InvocationResult"][0]
        if r["InvocationStatus"] in ("Success", "Failed", "Error", "Timeout"):
            return r["InvocationStatus"], r["Output"]
    raise Stop(f"no answer from the relay for {job}")


def deliver(serve):
    sums = "\n".join(f"{sha(serve / f)}  {f}" for f in ("new.zip", "ship.py"))
    ps = (
        '$ProgressPreference="SilentlyContinue";$env:PYTHONIOENCODING="utf-8";[Console]::OutputEncoding=[Text.Encoding]::UTF8;'
        f'& "{ROOT}python\\python.exe" "{SWAP}ship.py" --on-server 2>&1|%{{"$_"}}'
    )
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    return on_relay(
        f"""set -e
now() {{ date +%s.%N; }}
mkdir -p /root/spm_out/sw && cd /root/spm_out/sw && rm -f new.zip ship.py
echo "MARK start $(now)"
for i in $(seq 200); do curl -s -o /dev/null -m 3 http://127.0.0.1:2223/ship.py && break; sleep 0.3; done
curl -sS -m 120 --retry 20 --retry-delay 1 --retry-all-errors -O http://127.0.0.1:2223/new.zip -O http://127.0.0.1:2223/ship.py
echo '{sums}' | sha256sum -c --quiet -
echo "MARK Mac to relay $(now)"
scp -q -P 2228 {SERVER_SSH} new.zip ship.py '80779@127.0.0.1:/D:/SPM测试/t_swap/'
echo "MARK relay to server $(now)"
ssh -p 2228 {SERVER_SSH} 80779@127.0.0.1 'powershell -NoProfile -EncodedCommand {enc}' 2>/dev/null
echo "MARK server part $(now)"
""",
        300,
    )


def ship(a):
    clock = Clock()
    print(f"start {stamp(clock.t0)} China time")
    target = INSTALLED if a.install else REHEARSAL
    backup = (
        ROOT + a.backup
        if a.backup
        else (ROOT if a.install else SWAP)
        + time.strftime(
            "旧版备份_%m%d_%H%M%S", time.gmtime(time.time() + 28800)
        )
    )
    shipped_file = OUT / (
        "shipped_installed.json" if a.install else "shipped_rehearsal.json"
    )
    sync(a.source)
    clock.mark("copy source into the warm build folder")
    clock.mark(f"build ({build(a.full)})")
    serve, manifest, send = pack(shipped_file, target, backup)
    clock.mark(
        f"hash and pack {len(send)} files, {(serve / 'new.zip').stat().st_size / 1e6:.1f} MB"
    )
    with open_tunnel(serve):
        sent = time.time()
        status, out = deliver(serve)
    answered, last, spent = time.time(), None, 0.0
    for line in out.splitlines():
        if line.startswith("MARK "):
            step, t = line[5:].rsplit(" ", 1)
            if last:
                clock.add(step, last, float(t) - last)
                spent += float(t) - last
            last = float(t)
        else:
            print("    " + line)
    clock.add(
        "starting the relay command and reading its answer",
        sent,
        answered - sent - spent,
    )
    total = time.time() - clock.t0
    print(f"end {stamp(time.time())}   TOTAL {total:.1f} s")
    print(f"exe {manifest[NAME + '.exe']}\nsent {send}\nbackup {backup}")
    if status != "Success" or "\nRESULT ok" not in "\n" + out:
        raise Stop("the swap did not finish, read the lines above")
    shipped_file.write_text(json.dumps(manifest, ensure_ascii=False), "utf-8")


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
    try:
        ship(p.parse_args())
    except Stop as e:
        sys.exit(f"STOP: {e}")


if __name__ == "__main__":
    main()
