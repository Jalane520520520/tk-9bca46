from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from spm_report import clock, desktop
from spm_report.atomic import write_atomic
from spm_report.config import ROOT, load_settings
from spm_report.console import say
from spm_report.faultlog import logger
from spm_report.host import is_windows, start_in_windows

CREATE_NO_WINDOW = 0x08000000
ASSOCSTR_EXECUTABLE, ASSOCSTR_FRIENDLYAPPNAME = 2, 4

OK, BAD, UNKNOWN = "通过", "有问题", "没查到"
Result = tuple[str, str]


@dataclass
class Item:
    name: str
    state: str
    value: str


def _ps_json(command: str):
    flags = CREATE_NO_WINDOW if is_windows() else 0
    out = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; {command} | ConvertTo-Json -Compress",
        ],
        capture_output=True,
        timeout=30,
        creationflags=flags,
        check=False,
    )
    text = out.stdout.decode("utf-8", "replace").strip()
    if out.returncode != 0 and not text:
        raise RuntimeError(
            out.stderr.decode("utf-8", "replace").strip()[:200]
            or f"PowerShell 退出码 {out.returncode}"
        )
    return json.loads(text) if text else []


def _as_list(data) -> list:
    if data in (None, ""):
        return []
    return data if isinstance(data, list) else [data]


def _opener(ext: str) -> tuple[str, str]:
    import ctypes
    from ctypes import wintypes

    out = []
    for kind in (ASSOCSTR_FRIENDLYAPPNAME, ASSOCSTR_EXECUTABLE):
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = (
            ctypes.windll.shlwapi.AssocQueryStringW(
                0, kind, ext, "open", buf, ctypes.byref(size)
            )
            == 0
        )
        out.append(buf.value if ok else "")
    return out[0], out[1]


def _reg(hive_name: str, key: str, value: str) -> str:
    import winreg

    with winreg.OpenKey(getattr(winreg, hive_name), key) as handle:
        return str(winreg.QueryValueEx(handle, value)[0])


def check_windows() -> Result:
    ver = sys.getwindowsversion()
    cur = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    kind = _reg("HKEY_LOCAL_MACHINE", cur, "InstallationType")
    name = "Windows 11" if ver.build >= 22000 else f"Windows {ver.major}"
    if kind.lower() != "client":
        name = _reg("HKEY_LOCAL_MACHINE", cur, "ProductName")
    bits = "64 位" if platform.machine().endswith("64") else "32 位"
    value = f"{name}（版本号 {ver.build}，{bits}）"
    if ver.major < 10 or bits != "64 位":
        return BAD, value + "：本软件需要 64 位 Windows 10 或更新"
    return OK, value


def check_webview2() -> Result:
    version = desktop.runtime_version()
    if not version:
        return (
            BAD,
            "没装 WebView2 运行时：窗口打不开，安装包要带上微软离线安装器",
        )
    return OK, version


def check_dotnet() -> Result:
    release = desktop.dotnet_release()
    if release < desktop.DOTNET_MIN:
        return (
            BAD,
            f"Release {release}：低于 4.6.2（{desktop.DOTNET_MIN}），窗口打不开",
        )
    return OK, f"Release {release}"


def check_office() -> Result:
    name, exe = _opener(".docx")
    if not exe:
        return (
            BAD,
            "没有能打开 .docx 的程序（Word、WPS 都没有）：Word 报告打不开；内置 PDF 和打印不受影响",
        )
    return OK, f"Word 报告用 {name or exe} 打开（{exe}）"


def check_antivirus() -> Result:
    names = [
        p.get("displayName", "")
        for p in _as_list(
            _ps_json(
                "Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | Select-Object displayName"
            )
        )
    ]
    names = [n for n in names if n]
    if not names:
        return UNKNOWN, "安全中心没报杀毒软件（服务器版 Windows 没有安全中心）"
    return OK, "、".join(names)


def check_firewall() -> Result:
    rows = _as_list(
        _ps_json("Get-NetFirewallProfile | Select-Object Name,Enabled")
    )
    if not rows:
        return UNKNOWN, "读不到防火墙配置"
    return OK, "，".join(
        f"{r.get('Name')} {'开' if r.get('Enabled') in (True, 1) else '关'}"
        for r in rows
    )


def check_printer() -> Result:
    rows = _as_list(
        _ps_json("Get-CimInstance Win32_Printer | Select-Object Name,Default")
    )
    default = [r.get("Name", "") for r in rows if r.get("Default")]
    if default:
        return OK, f"{default[0]}（共 {len(rows)} 台）"
    if not rows:
        return BAD, "这台电脑没有打印机：一键打印会失败"
    names = "、".join(r.get("Name", "") for r in rows)
    return BAD, f"有 {len(rows)} 台打印机但没设默认（{names}）：一键打印会失败"


def check_odbc() -> Result:
    import pyodbc

    have = [d for d in pyodbc.drivers() if "SQL Server" in d]
    if not have:
        return (
            BAD,
            "没有 SQL Server 驱动：连不上数据库，需装 Microsoft ODBC Driver 18",
        )
    return OK, "、".join(have)


def check_local_sql() -> Result:
    from spm_report.sources import scan_local

    instances = scan_local()
    out = subprocess.run(
        ["sc", "query", "SQLBrowser"],
        capture_output=True,
        timeout=15,
        creationflags=0x08000000 if is_windows() else 0,
        check=False,
    )
    text = out.stdout.decode("mbcs" if is_windows() else "utf-8", "replace")
    browser = (
        "运行中"
        if "RUNNING" in text
        else ("已停止" if "STOPPED" in text else "没装")
    )
    if not instances:
        return (
            OK,
            f"本机没装 SQL Server（远端模式不需要）；SQL Browser {browser}",
        )
    return OK, f"本机实例 {'、'.join(instances)}；SQL Browser {browser}"


def check_install() -> Result:
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "SPMReport"
    if not (
        (base / "振动测量报告.exe").exists()
        or (base / "SPMReport.exe").exists()
    ):
        return OK, "还没装振动测量报告"
    lic = "有证书" if (base / "license.lic").exists() else "没导入证书"
    return OK, f"已装在 {base}；{lic}"


def check_computer() -> Result:
    host = socket.gethostname()
    try:
        ips = sorted(
            {
                str(a[4][0])
                for a in socket.getaddrinfo(host, None, socket.AF_INET)
            }
        )
    except OSError:
        ips = []
    return OK, f"{host}；IP {'、'.join(ips) or '读不到'}"


LOCAL = {".", "(local)", "localhost", "127.0.0.1"}


def parse_server(server: str) -> tuple[str, str, int | None]:
    port = None
    if "," in server:
        server, p = server.rsplit(",", 1)
        port = int(p.strip())
    host, _, instance = server.strip().partition("\\")
    if host.lower() in LOCAL:
        host = "127.0.0.1"
    if not instance and port is None:
        port = 1433
    return host, instance, port


def parse_browser(raw: bytes, instance: str) -> int | None:
    for chunk in raw[3:].decode("ascii", "replace").split(";;"):
        items = chunk.split(";")
        fields = dict(zip(items[0::2], items[1::2]))
        if (
            fields.get("InstanceName", "").lower() == instance.lower()
            and fields.get("tcp", "").isdigit()
        ):
            return int(fields["tcp"])
    return None


def browser_port(host: str, instance: str) -> int | None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        try:
            s.sendto(b"\x03", (host, 1434))
            raw, _ = s.recvfrom(65535)
        except OSError:
            return None
    return parse_browser(raw, instance)


def check_target(paths: Sequence[Path]) -> Result:
    path = next((p for p in paths if p.exists()), None)
    if path is None:
        return (
            UNKNOWN,
            "没找到 settings.ini（还没装或还没连过数据库），跳过连数据库",
        )
    settings = load_settings(path)
    if not settings.server:
        return UNKNOWN, f"{path} 里没填数据库服务器"
    host, instance, port = parse_server(settings.server)
    if port is None:
        port = browser_port(host, instance)
        if port is None:
            return BAD, (
                f"{settings.server}：主机的 SQL Browser（UDP 1434）无响应。"
                "请在数据库主机上启动 SQL Browser 服务，并在防火墙中放行 UDP 1434；或在软件中改为填写「IP 地址,端口」。"
            )
    try:
        socket.create_connection((host, port), timeout=5).close()
    except OSError as e:
        return (
            BAD,
            f"连不上 {host} 的端口 {port}（{e}）：检查地址、主机防火墙是否放行 TCP {port}、网线或网络",
        )
    from spm_report.sources import check_connection

    try:
        dbs = check_connection(settings)
    except RuntimeError as e:
        return BAD, f"端口 {port} 通了，但登录数据库失败：{e}"
    return (
        OK,
        f"{settings.server} 端口 {port} 通，能看到 {len(dbs)} 个库：{'、'.join(dbs[:8])}",
    )


def settings_paths() -> list[Path]:
    installed = (
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs"
        / "SPMReport"
        / "settings.ini"
    )
    return [ROOT / "settings.ini", installed]


def all_checks() -> list[tuple[str, Callable[[], Result]]]:
    return [
        ("Windows 版本", check_windows),
        ("WebView2 运行时", check_webview2),
        (".NET Framework", check_dotnet),
        ("打开 Word 报告", check_office),
        ("杀毒软件", check_antivirus),
        ("防火墙", check_firewall),
        ("默认打印机", check_printer),
        ("数据库驱动", check_odbc),
        ("本机 SQL Server", check_local_sql),
        ("连数据库服务器", lambda: check_target(settings_paths())),
        ("振动测量报告", check_install),
        ("电脑名", check_computer),
    ]


def run_checks(
    checks: Iterable[tuple[str, Callable[[], Result]]],
) -> list[Item]:
    items = []
    for name, fn in checks:
        try:
            state, value = fn()
        except Exception as e:  # one failed check must not stop the others
            logger.exception("selfcheck %s", name)
            state, value = UNKNOWN, f"{type(e).__name__}: {e}"[:300]
        items.append(Item(name, state, value))
    return items


def render(items: list[Item], host: str, when: str) -> str:
    bad = sum(i.state == BAD for i in items)
    unknown = sum(i.state == UNKNOWN for i in items)
    lines = [
        "振动测量报告 · 电脑自检",
        f"电脑：{host}　时间：{when}",
        f"共 {len(items)} 项：有问题 {bad} 项，没查到 {unknown} 项",
        "",
    ]
    lines += [f"[{i.state}] {i.name}：{i.value}" for i in items]
    lines += [
        "",
        "请将此文件原样发送给供应商。本程序仅读取信息，未修改本机的任何设置。",
    ]
    return "\r\n".join(lines) + "\r\n"


def desktop_dir() -> Path:
    try:
        raw = _reg(
            "HKEY_CURRENT_USER",
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            "Desktop",
        )
        path = Path(os.path.expandvars(raw))
        if path.is_dir():
            return path
    except (
        ImportError,
        OSError,
    ):  # no registry, or no such value: the home folder below
        pass
    home = Path.home() / "Desktop"
    return home if home.is_dir() else ROOT


def main(out_dir: Path | None = None, open_file: bool = True) -> Path:
    host = socket.gethostname()
    now = clock.now()
    items = run_checks(all_checks())
    path = (
        out_dir or desktop_dir()
    ) / f"SPM自检_{host}_{now:%Y%m%d-%H%M%S}.txt"
    write_atomic(
        path,
        render(items, host, f"{now:%Y-%m-%d %H:%M:%S}"),
        encoding="utf-8-sig",
    )
    if open_file and is_windows():
        start_in_windows(path)
    return path


if __name__ == "__main__":
    out = None
    if len(sys.argv) > 1 and sys.argv[1] == "--out":
        out = Path(sys.argv[2])
    say(str(main(out_dir=out, open_file=out is None)))
