from __future__ import annotations

import configparser
import io
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from spm_report.atomic import write_atomic
from spm_report.host import is_windows

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)


class CaseKeptParser(configparser.ConfigParser):
    """settings.ini keys are Chinese words and kept as written (the standard parser lowercases them)."""

    def optionxform(self, optionstr: str) -> str:
        return optionstr


def _read(path: Path) -> Optional[configparser.ConfigParser]:
    """None when the file is missing, or damaged and set aside as <name>.bad (ticket 50)."""
    from spm_report import state_files

    got = state_files.read_raw(path)
    if got is None:
        return None
    raw, text = got
    cp = CaseKeptParser(interpolation=None)
    try:
        cp.read_string(text, str(path))
    except configparser.Error:
        state_files.set_aside(path, raw)  # the bytes as read: a BOM stays in
        return None
    return cp


def _lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def documents_dir() -> Path:
    if is_windows():
        try:
            import os
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                path = Path(
                    os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0])
                )
            if path.is_dir():
                return path
        except OSError:
            pass
    docs = Path.home() / "Documents"
    return docs if docs.is_dir() else Path.home()


def default_output_dir() -> Path:
    return documents_dir() / "振动测量报告"


@dataclass
class Settings:
    source: str = "none"
    server: str = ""
    auth: str = "windows"
    user: str = ""
    password: str = ""
    driver: str = "auto"
    databases: List[str] = field(default_factory=list)
    mode: str = ""
    host: str = ""
    port: str = ""
    output_dir: Path = field(default_factory=default_output_dir)


@dataclass
class ReportConfig:
    title: str = "旋转机械振动测试报告"
    header_logo: Optional[Path] = None
    footer_lines: List[str] = field(default_factory=list)
    limits: List[str] = field(default_factory=list)
    picture_dir: Path = ROOT / "pictures"
    ending: List[str] = field(
        default_factory=lambda: ["目的", "测量", "工况", "校核", "评价"]
    )
    signatures: List[str] = field(default_factory=list)
    page2: bool = True
    page2_labels: List[str] = field(default_factory=list)
    note: str = ""
    techniques: Dict[str, Tuple[str, str]] = field(default_factory=dict)


def server_string(mode: str, host: str, port: str = "") -> str:
    if mode == "远端":
        if (
            "\\" in host
        ):  # 电脑名\实例名：端口由主机的 SQL Browser（UDP 1434）告诉我们，这时不能再写端口
            return host
        return f"{host},{port or '1433'}"
    return host


def save_db_settings(
    values: Dict[str, str], path: Optional[Path] = None
) -> None:
    from spm_report.secret import protect

    path = path or ROOT / "settings.ini"
    cp = _read(path)
    if cp is None:
        cp = CaseKeptParser(interpolation=None)
    if not cp.has_section("数据源"):
        cp.add_section("数据源")
    sec = cp["数据源"]
    sec["类型"] = "sql"
    for key in ("模式", "主机", "端口", "登录方式", "账号"):
        sec[key] = values.get(key, "")
    sec["服务器"] = server_string(
        values.get("模式", ""), values.get("主机", ""), values.get("端口", "")
    )
    sec["密码"] = ""
    sec["密码密文"] = (
        protect(values.get("密码", ""), path.parent)
        if values.get("密码")
        else ""
    )
    if "数据库" in values:
        sec["数据库"] = values["数据库"]
    buf = io.StringIO()
    cp.write(buf)
    write_atomic(path, buf.getvalue())


def load_settings(path: Optional[Path] = None) -> Settings:
    path = path or ROOT / "settings.ini"
    s = Settings()
    cp = _read(path)
    if cp is None:
        return s
    sec = cp["数据源"] if cp.has_section("数据源") else {}
    s.source = sec.get("类型", s.source).strip().lower()
    s.server = sec.get("服务器", "").strip()
    s.auth = sec.get("登录方式", s.auth).strip().lower()
    s.user = sec.get("账号", "").strip()
    s.password = sec.get("密码", "")
    if sec.get("密码密文", ""):
        from spm_report.secret import unprotect

        try:
            s.password = unprotect(sec.get("密码密文", ""), path.parent)
        except (
            ValueError,
            OSError,
        ):  # sealed on another PC, or damaged: ask again
            s.password = ""
    s.mode = sec.get("模式", "").strip()
    s.host = sec.get("主机", "").strip()
    s.port = sec.get("端口", "").strip()
    if s.mode and s.host:
        s.server = server_string(s.mode, s.host, s.port)
    s.driver = sec.get("驱动", s.driver).strip() or "auto"
    s.databases = [
        d.strip() for d in sec.get("数据库", "").split(",") if d.strip()
    ]
    out = sec.get("输出文件夹", "").strip()
    if out and out != "out":
        s.output_dir = (
            (ROOT / out) if not Path(out).is_absolute() else Path(out)
        )
    return s


def load_report(path: Optional[Path] = None) -> ReportConfig:
    path = path or ROOT / "report.ini"
    r = ReportConfig()
    cp = _read(path)
    if cp is None:
        return r
    sec = cp["报告"] if cp.has_section("报告") else {}
    r.title = sec.get("标题", r.title).strip()
    logo = sec.get("页眉图片", "").strip()
    r.header_logo = (ROOT / logo) if logo else None
    r.footer_lines = _lines(sec.get("页脚文字", ""))
    r.limits = _lines(sec.get("限值说明", ""))
    pic = sec.get("测点图片文件夹", "").strip()
    if pic:
        r.picture_dir = ROOT / pic
    ending = sec.get("结尾", "").strip()
    if ending:
        r.ending = [x.strip() for x in ending.split(",") if x.strip()]
    r.signatures = _lines(sec.get("签字栏", ""))
    r.page2 = sec.get("第二页", "是").strip() in ("是", "yes", "true", "1")
    r.page2_labels = _lines(sec.get("第二页图名", "")) or [
        "振动　频谱",
        "振动　时域波形",
        "冲击脉冲　频谱",
        "冲击脉冲　时域波形",
    ]
    r.note = sec.get("表下备注", "").strip()
    if cp.has_section("测量技术"):
        for key, val in cp["测量技术"].items():
            name, _, unit = val.partition("|")
            r.techniques[key.strip()] = (
                name.strip() or key.strip(),
                unit.strip(),
            )
    return r
