"""在 Mac 上打 Windows 安装包（11-27 用户：「find the way to package on mac」）。不碰无影、不碰 GitHub。
- PyInstaller 官方 FAQ：「Can I package Windows binaries while running under Linux? No… Please use Wine for this,
  PyInstaller runs fine in Wine.」 https://github.com/pyinstaller/pyinstaller/wiki/FAQ
- Wine：Homebrew 的 wine-stable 2026-09-01 起被禁用；用 Gcenx 打的官方 WineHQ 包（tar + SHA256，不要管理员密码）。
- Windows Python：python.org 的整包安装程序在 Wine 里会卡在 InstallFiles（11-27 实测）；照 cdrx/docker-pyinstaller 的
  Dockerfile 原样「using the msi packages to install … since installing isn't running correctly」逐个 msiexec /i。
- Inno Setup 的编译器 ISCC 在 Wine 里跑（exetup.com「its compiler runs under Wine」）。"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]
HOME = Path.home()
WINE = (
    HOME
    / ".local"
    / "Wine Devel.app"
    / "Contents"
    / "Resources"
    / "wine"
    / "bin"
    / "wine"
)
PREFIX = HOME / ".wine-spm"
DL = HOME / ".local" / "wine-dl"
WORK = HOME / ".local" / "spm-build"
OUT = "out"  # 工作目录里打完唯一留下的文件夹
PY = r"C:\Python312\python.exe"
ISCC = (
    PREFIX
    / "drive_c"
    / "users"
    / os.environ.get("USER", "")
    / "AppData"
    / "Local"
    / "Programs"
    / "Inno Setup 6"
    / "ISCC.exe"
)
NAME = "振动测量报告"
RELEASE_PUB = "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw="
PIP = [
    "-m",
    "pip",
    "install",
    "--disable-pip-version-check",
    "-i",
    "https://mirrors.aliyun.com/pypi/simple/",
    "--trusted-host",
    "mirrors.aliyun.com",
    "--require-hashes",
    "-r",
    "app/requirements.txt",
]

WINE_TAR = (
    "https://github.com/Gcenx/macOS_Wine_builds/releases/download/11.21/wine-devel-11.21-osx64.tar.xz",
    "wine-devel-11.21-osx64.tar.xz",
    "9909b486657e10ab66c7279371ae1f990345b596b3b1b3a0cf21f28af24fa0ce",
)
INNO = (
    "https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe",
    "innosetup-6.7.4.exe",
    "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c",
)
PY_VER = "3.12.8"
PY_MSIS = (
    "core",
    "dev",
    "exe",
    "lib",
    "path",
    "pip",
    "tcltk",
)  # 3.12 没有 tools.msi（python.org 404）


class Stop(Exception):
    pass


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def env():
    e = dict(
        os.environ,
        WINEPREFIX=str(PREFIX),
        WINEDEBUG="-all",
        WINEDLLOVERRIDES="mscoree,mshtml=",
    )
    return e


def stop_wine():
    subprocess.run([str(WINE.parent / "wineserver"), "-k"], env=env())


def wine(args, cwd, log, timeout):
    """在 Wine 里跑一条 Windows 命令；输出写进 log（Wine 的控制台输出接管道会丢，写文件才稳）。"""
    with open(log, "ab") as f:
        f.write(f"\n$ {' '.join(map(str, args))}\n".encode())
        f.flush()
        try:
            return subprocess.run(
                [str(WINE), *map(str, args)],
                cwd=cwd,
                env=env(),
                stdout=f,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            ).returncode
        except KeyboardInterrupt:
            # Wine 的子进程不随 Ctrl-C 停，还在往工作目录写，清理就删不干净。
            stop_wine()
            raise
        except subprocess.TimeoutExpired as err:
            stop_wine()
            raise Stop(
                f"超时 {timeout} 秒：{' '.join(map(str, args))[:120]}（看 {log}）"
            ) from err


def fetch(url, name, want=None):
    DL.mkdir(parents=True, exist_ok=True)
    p = DL / name
    if not p.exists():
        subprocess.run(
            [
                "aria2c",
                "-x8",
                "-s8",
                "--console-log-level=warn",
                "--summary-interval=0",
                "-d",
                str(DL),
                "-o",
                name,
                url,
            ],
            check=True,
        )
    if want and sha256(p) != want:
        raise Stop(f"{name} 的 SHA256 不对，删掉重下：{p}")
    return p


def setup():
    if not WINE.exists():
        tar = fetch(*WINE_TAR)
        subprocess.run(
            ["tar", "-xf", str(tar), "-C", str(WINE.parents[4])], check=True
        )
    log = DL / "setup.log"
    if not (PREFIX / "drive_c").exists():
        subprocess.run(
            [str(WINE.parent / "wineboot"), "--init"],
            env=env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )
    if not (PREFIX / "drive_c" / "Python312" / "python.exe").exists():
        for m in PY_MSIS:
            p = fetch(
                f"https://www.python.org/ftp/python/{PY_VER}/amd64/{m}.msi",
                f"py{PY_VER.replace('.', '')}_{m}.msi",
            )
            if wine(
                ["msiexec", "/i", p, "/qn", "TARGETDIR=C:/Python312"],
                DL,
                log,
                300,
            ):
                raise Stop(f"Python {m}.msi 没装上（看 {log}）")
        (PREFIX / "drive_c" / "Python312" / f"py{PY_VER}.txt").write_text(
            PY_VER
        )
    if not ISCC.exists():
        if (
            wine(
                [
                    fetch(*INNO),
                    "/VERYSILENT",
                    "/SUPPRESSMSGBOXES",
                    "/NORESTART",
                    "/CURRENTUSER",
                ],
                DL,
                log,
                300,
            )
            or not ISCC.exists()
        ):
            raise Stop(f"Inno Setup 没装上（看 {log}）")
    print(f"setup ok: {WINE}  {PREFIX}  {ISCC.name}")


def copy_source(work):
    ci = DEAL / "ci"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "dist", "build")
    for top in ("app", "checks", "installer"):
        shutil.copytree(ci / top, work / top, ignore=skip)
    shutil.copy2(ci / "patch_key.py", work)
    (work / "vendor").mkdir()


def keep_only_out(work):
    """一次打包约 373 MB，只有 out/ 有用；不清的话，打几次 Mac 的盘就满了。"""
    for item in work.iterdir():
        if item.name == OUT:
            continue
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
        except OSError as e:
            # 清不掉只提醒：安装包已经在 out/，结果由打包本身决定，不由清理决定。
            print(f"没清掉 {item}：{e}", file=sys.stderr)


def build(no_runtimes):
    if not no_runtimes:
        raise Stop(
            "正式版（带离线运行时）在 Mac 上还不支持：运行时签名检查在 prepare_runtimes.ps1。用 --no-runtimes 出测试版。"
        )
    for need in (WINE, PREFIX / "drive_c" / "Python312" / "python.exe", ISCC):
        if not need.exists():
            raise Stop(f"缺 {need}：先跑 --setup")
    if not (PREFIX / "drive_c" / "Python312" / f"py{PY_VER}.txt").exists():
        raise Stop(
            f"Wine 里的 Python 不是 {PY_VER}：把 {PREFIX} 移走，再跑 --setup"
        )
    work = WORK / uuid.uuid4().hex[:12]
    (work / OUT).mkdir(parents=True)
    try:
        return build_in(work)
    finally:
        keep_only_out(work)


def build_in(work):
    log = work / OUT / "build.log"
    t0 = time.time()
    r = {
        "work": str(work),
        "release": True,
        "no_runtimes": True,
        "ok": False,
        "step": "",
    }
    try:
        copy_source(work)
        app = work / "app"
        if RELEASE_PUB not in (app / "spm_report" / "license.py").read_text(
            "utf-8"
        ):
            raise Stop("release: 正式公钥不在 license.py")
        r["step"] = "venv"
        if wine([PY, "-m", "venv", ".build-venv"], work, log, 300):
            raise Stop("venv")
        vpy = r".build-venv\Scripts\python.exe"
        r["step"] = "pip"
        if wine([vpy, *PIP], work, log, 1800):
            raise Stop("pip")
        r["step"] = f"pyinstaller {NAME}"
        if wine(
            [
                r"..\.build-venv\Scripts\python.exe",
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--onedir",
                "--windowed",
                "--icon",
                "spm.ico",
                "--name",
                NAME,
                "--collect-submodules",
                "spm_report",
                "run_web.py",
            ],
            app,
            log,
            1800,
        ):
            raise Stop(r["step"])
        d = app / "dist" / NAME
        (d / "pictures").mkdir(exist_ok=True)
        for x in ("report.ini", "settings.example.ini", "queries.sql"):
            shutil.copy2(app / x, d)
        r["step"] = "pyinstaller 发证工具"
        if wine(
            [
                r"..\.build-venv\Scripts\python.exe",
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--onefile",
                "--windowed",
                "--icon",
                "spm.ico",
                "--add-data",
                "spm.ico;.",
                "--name",
                "发证工具",
                "--paths",
                ".",
                "--collect-submodules",
                "spm_report",
                r"tools\license_tool.py",
            ],
            app,
            log,
            1800,
        ):
            raise Stop(r["step"])
        shutil.copy2(app / "dist" / "发证工具.exe", work / "vendor")
        r["step"] = "iscc"
        if wine(
            [ISCC, "/DNoRuntimes", r"installer\SPMReport.iss"], work, log, 900
        ):
            raise Stop("iscc")
        setup_exe = work / OUT / f"{NAME}_测试版_安装.exe"
        if not (
            setup_exe.exists()
            and (d / f"{NAME}.exe").exists()
            and (work / "vendor" / "发证工具.exe").exists()
        ):
            raise Stop("exe missing")
        r.update(
            ok=True,
            step="",
            installer=str(setup_exe),
            size=setup_exe.stat().st_size,
            sha256=sha256(setup_exe).upper(),
        )
    except (Stop, OSError) as e:
        # OSError 多半是盘满（11-28 ENOSPC）：写进结果，清理后才看得到原因。
        r["error"] = str(e)
    r["secs"] = int(time.time() - t0)
    (work / OUT / "build_result.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=1), "utf-8"
    )
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if r["ok"]:
        print("只构建完成；未安装、未启动、未验证升级、未发布。")
    return 0 if r["ok"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--setup",
        action="store_true",
        help=f"装 Wine + Windows Python {PY_VER} + Inno Setup 6.7.4（核哈希）",
    )
    ap.add_argument(
        "--no-runtimes",
        action="store_true",
        help="测试版安装包（不带离线运行时）",
    )
    a = ap.parse_args(argv)
    try:
        if a.setup:
            setup()
            return 0
        return build(a.no_runtimes)
    except Stop as e:
        print(f"停：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
