"""The database error type and the plain-words error text of the SQL source (moved
out of sql.py unchanged; sql.py re-exports every name)."""

from __future__ import annotations

import re
from typing import NamedTuple


class NotSpm(NamedTuple):
    """What the driver's own error says about a Database that is not Condmaster's."""

    no_table: bool
    no_access: bool


class DbError(RuntimeError):
    no_table = False
    no_access = False

    @classmethod
    def from_driver(cls, e: Exception, text: str) -> "DbError":
        """An error that says `text`, marked with what the driver's error `e` tells about the Database."""
        err = cls(text)
        err.no_table, err.no_access = not_spm(e)
        return err


def port_hint(server: str) -> str:
    port = server.rsplit(",", 1)[1].strip() if "," in server else "1433"
    tail = "" if port == "1433" else "（默认 1433）"
    return f"请检查服务器地址、端口 {port}{tail} 和防火墙设置"


def not_spm(e: Exception) -> NotSpm:
    text = str(e)
    return NotSpm(
        "invalid object name" in text.lower() or "对象名" in text,
        "cannot open database" in text.lower() or "4060" in text,
    )


class DbTarget(NamedTuple):
    """Where the app tried to connect."""

    server: str
    remote: bool  # another computer, not this one
    auth: str = ""  # "windows" or "sql"; "" when not known


def friendly_error(
    e: Exception, target: DbTarget, midway: bool = False, no_local: bool = False
) -> str:
    server, remote, auth = target
    text = str(e)
    low = text.lower()
    if (
        "18452" in low
        or "不受信任的域" in text
        or "untrusted domain" in low
        or (
            remote
            and auth == "windows"
            and ("18456" in low or "登录失败" in text or "login failed" in low)
        )
    ):
        return "连接远端主机时，请使用「SQL 身份验证」"
    if "login failed" in low or "18456" in low or "登录失败" in text:
        return "登录失败：账号或密码错误"
    if no_local:
        return "本机未安装 SQL Server，请选择「远端主机」"
    if midway:
        return "连接已中断，请重试"
    if "\\" in server and (
        "08001" in low
        or "instance" in low
        or "timeout" in low
        or "unable to complete" in low
        or "could not open a connection" in low
        or "named pipes" in low
        or "error locating" in low
    ):
        return f"未找到 {server}，请改为填写服务器 IP 地址和端口（如 192.168.1.10,1433）"
    if "im002" in low or "data source name not found" in low:
        return "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商"
    # 10054 / 08S01 = 连接被对方断开（主机重启、网络掉线；两台真测 11-03 曾显示成「检查账号和密码」）
    if (
        "08001" in low
        or "timeout" in low
        or "hyt00" in low
        or "10060" in low
        or "10061" in low
        or "could not open" in low
        or "10054" in low
        or "08s01" in low
        or "communication link failure" in low
        or "forcibly closed" in low
        or "强迫关闭" in text
    ):
        if remote:
            return f"无法连接到主机 {server}：{port_hint(server)}"
        return f"无法连接到本机数据库 {server}，请启动 SQL Server 服务"
    code = re.findall(r"\((\d{3,5})\)", text)
    return "连接失败，请检查服务器地址、账号和密码" + (
        f"（错误号 {code[-1]}）" if code else ""
    )
