from __future__ import annotations

import base64
import contextlib
import datetime
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple, Optional, Tuple

from spm_report import clock, clock_floor
from spm_report.atomic import write_atomic
from spm_report.config import ROOT
from spm_report.console import say
from spm_report.pc_identity import M_UNREADABLE, PcCodeUnreadable, machine_code
from spm_report.sealed import (
    OLD_SEAL_FIELD,
    Slot,
    delete_all,
    read_texts,
    save_everywhere,
    sealed_text,
    unseal,
)

LICENSE_NAME = "license.lic"
CODE_NAME = "机器码.txt"
STATE_NAME = "last_seen.json"
OLD_STATE_NAME = (
    "license_state.json"  # written by older versions; read once, then moved
)
PUBLIC_KEY_B64 = "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw="

M_NO = "未找到安装证书。请将以下机器码发送给供应商："
M_BAD = "安装证书无效（文件已被修改），请联系供应商"
M_OTHER = "该证书与本机不匹配，请联系供应商"
M_BAD_END = "证书到期日（{exp}）无效，请联系供应商重新签发证书。"
M_EXPIRED = "安装证书已过期（到期日 {exp}），请联系供应商续期。"
M_CLOCK_BACK = "系统日期早于本机已记录的日期（{seen}），无法验证证书。请将系统日期改为当前日期，然后重新启动软件。"
LAST_SEEN = Slot("spm-last-seen|", "last_seen")
OLD_LAST_SEEN = Slot("spmstate|", "last_seen", OLD_SEAL_FIELD)
# A saved "latest date seen" more than this past the certificate's end date is a wrong clock, not a real expiry
MAX_PAST_END = datetime.timedelta(days=366)


def payload_bytes(data: dict) -> bytes:
    body = {
        k: data.get(k)
        for k in ("customer", "machine", "issued", "expires", "serial")
    }
    if data.get("reset_admin"):
        body["reset_admin"] = True
    return json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _verify(
    sig_b64: str, payload: bytes, public_key_b64: Optional[str]
) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey,
    )

    try:
        Ed25519PublicKey.from_public_bytes(
            base64.b64decode(public_key_b64 or PUBLIC_KEY_B64)
        ).verify(base64.b64decode(sig_b64), payload)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _state_paths(folder: Path, name: str = STATE_NAME) -> list[Path]:
    paths = [folder / name]
    program_data = os.environ.get("ProgramData")
    if program_data:
        paths.append(Path(program_data) / "SPMReport" / name)
    return paths


def _reg_read() -> Optional[str]:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        return winreg.QueryValueEx(
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SPMReport"),
            "state",
        )[0]
    except (ImportError, OSError):  # no registry here, or no value yet
        return None


def _reg_write(text: str) -> None:
    if sys.platform != "win32":
        return
    with contextlib.suppress(ImportError, OSError):  # the files keep the copy
        import winreg

        winreg.SetValueEx(
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\SPMReport"),
            "state",
            0,
            winreg.REG_SZ,
            text,
        )


def _end_date(expires) -> Optional[datetime.date]:
    """The certificate's end date; None when it has none (permanent). ValueError if it is not YYYY-MM-DD."""
    if not expires:
        return None
    if not (
        isinstance(expires, str)
        and len(expires) == 10
        and expires[4] == "-"
        and expires[7] == "-"
    ):
        raise ValueError(expires)
    return datetime.date.fromisoformat(expires)


def _latest_known_day(end: datetime.date) -> datetime.date:
    """Today, or a later day the event log or the files prove: a clock set back does
    not make an expired certificate good again (the licence's own defence)."""
    proven = clock_floor.known_floor(_state_limit(end))
    return max(d for d in (clock.today(), proven) if d)


def _state_limit(end: Optional[datetime.date]) -> Optional[datetime.date]:
    if end is None:
        return None
    try:
        return end + MAX_PAST_END
    except OverflowError:  # an end date in the last year the calendar has
        return datetime.date.max


def _saved_dates(
    folder: Path, machine: str, old_kind: bool
) -> list[datetime.date]:
    """Every date a copy of this kind holds that is sealed for this PC (the registry copy is read as both kinds:
    it keeps its name, only what is inside changed)."""
    slot = OLD_LAST_SEEN if old_kind else LAST_SEEN
    texts = read_texts(
        _state_paths(folder, OLD_STATE_NAME if old_kind else STATE_NAME)
    )
    registry = _reg_read()
    if registry:
        texts.append(registry)
    dates = []
    for text in texts:
        try:
            dates.append(
                datetime.date.fromisoformat(unseal(text, slot, machine))
            )
        except (ValueError, TypeError):  # NotSealed is a ValueError
            continue
    return dates


def read_last_seen(
    folder: Path, machine: str, limit: Optional[datetime.date]
) -> Optional[datetime.date]:
    """The latest date any saved copy holds. A copy that is not sealed for this PC, or holds a date past
    `limit` (a wrong clock, see MAX_PAST_END), does not count. `limit=None` means no end date to bound by.
    Copies of the old kind count until they are moved (move_old_last_seen)."""
    dates = _saved_dates(folder, machine, False) + _saved_dates(
        folder, machine, True
    )
    return max((d for d in dates if limit is None or d <= limit), default=None)


def move_old_last_seen(folder: Path, machine: str) -> None:
    """The one-time move: the latest date of the old kind is written again in the new kind (files and registry),
    and the old files are deleted."""
    old = _saved_dates(folder, machine, True)
    if not old:
        return
    write_last_seen(folder, machine, max(old))
    delete_all(_state_paths(folder, OLD_STATE_NAME))


def write_last_seen(
    folder: Path, machine: str, last_seen: datetime.date
) -> None:
    text = sealed_text(LAST_SEEN, machine, last_seen.isoformat())
    _reg_write(text)
    save_everywhere(_state_paths(folder), text)


def _write_code_file(folder: Path, text: str) -> None:
    with contextlib.suppress(
        OSError
    ):  # a read-only folder: the popup still shows the code
        write_atomic(folder / CODE_NAME, text + "\n")


class Verdict(NamedTuple):
    ok: bool
    why: str
    data: Optional[
        dict
    ]  # the certificate; None when refused before its dates were looked at
    save_as: Optional[
        datetime.date
    ]  # the latest date to save for this start; None = do not save


def check(
    folder: Optional[Path] = None,
    today: Optional[datetime.date] = None,
    public_key_b64: Optional[str] = None,
    machine: Optional[str] = None,
) -> Tuple[bool, str]:
    folder = Path(folder or ROOT)
    today = today or clock.today()
    try:
        machine = machine or machine_code()
    except PcCodeUnreadable:
        return False, M_UNREADABLE
    move_old_last_seen(folder, machine)
    path = folder / LICENSE_NAME
    if not path.exists():
        msg = M_NO + machine
        _write_code_file(folder, msg)
        return False, msg
    verdict = _judge(path.read_bytes(), folder, machine, today, public_key_b64)
    if verdict.why == M_OTHER_FULL:
        _write_code_file(folder, M_NO + machine)
        return False, M_OTHER + "\n这台电脑的机器码：" + machine
    if verdict.save_as is not None:
        write_last_seen(folder, machine, verdict.save_as)
    return verdict.ok, verdict.why


M_OTHER_FULL = "__other_machine__"


def _judge(
    raw: bytes,
    folder: Path,
    machine: str,
    today: datetime.date,
    public_key_b64: Optional[str],
) -> Verdict:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        valid = _verify(data["signature"], payload_bytes(data), public_key_b64)
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):  # not a certificate
        return Verdict(False, M_BAD, None, None)
    if not valid:
        return Verdict(False, M_BAD, None, None)
    if data.get("machine") != machine:
        return Verdict(False, M_OTHER_FULL, None, None)
    if not isinstance(data.get("serial"), (str, type(None))):
        return Verdict(False, M_BAD, None, None)
    exp = data.get("expires")
    try:
        end = _end_date(exp)
    except ValueError:
        return Verdict(False, M_BAD_END.format(exp=exp), None, None)
    limit = _state_limit(end)
    last = read_last_seen(folder, machine, limit)
    proven = clock_floor.known_floor(limit)
    # the PC is at least as late as anything it remembers or proves; a small difference is Windows' time sync
    if proven and proven - today <= clock_floor.TOLERANCE:
        proven = None
    seen = max(d for d in (today, last, proven) if d)
    # a far-off date is not saved: it would expire the certificate for good; a permanent one needs no date
    save_as = seen if limit is not None and seen <= limit else None
    if end is not None and seen > end and today <= end:
        return Verdict(False, M_CLOCK_BACK.format(seen=seen), data, save_as)
    if end is not None and seen > end:
        return Verdict(False, M_EXPIRED.format(exp=exp), data, save_as)
    return Verdict(
        True,
        f"安装证书有效：{data.get('customer')}"
        + (f"，到期日 {exp}" if exp else "，长期有效"),
        data,
        save_as,
    )


M_IMPORTED = "证书已导入，请重新启动软件"


def import_license(
    src: Path,
    folder: Optional[Path] = None,
    public_key_b64: Optional[str] = None,
    machine: Optional[str] = None,
) -> Tuple[bool, str]:
    folder = Path(folder or ROOT)
    try:
        machine = machine or machine_code()
    except PcCodeUnreadable:
        return False, M_UNREADABLE
    target = folder / LICENSE_NAME
    try:
        raw = Path(src).read_bytes()
    except OSError:
        return False, "无法读取该文件，请重新选择"
    verdict = _judge(
        raw,
        folder,
        machine,
        clock.today(),
        public_key_b64,
    )
    if verdict.ok and (verdict.data or {}).get("reset_admin"):
        return False, "此文件为重设管理员证书，请在登录页点击「忘记密码」导入"
    if not verdict.ok:
        return False, (
            M_OTHER + "\n这台电脑的机器码：" + machine
        ) if verdict.why == M_OTHER_FULL else verdict.why
    try:
        old = target.read_bytes() if target.exists() else None
        if old is not None and old != raw:
            try:
                serial = (
                    json.loads(old.decode("utf-8-sig")).get("serial") or "未知"
                )
            except (
                ValueError,
                AttributeError,
            ):  # the old file is not readable JSON
                serial = "未知"
            write_atomic(folder / f"license_旧_{serial}.lic", old)
        write_atomic(target, raw)
    except OSError:
        return (
            False,
            "无法将证书写入安装目录（权限不足）。请手动将证书文件复制到："
            + str(folder),
        )
    return True, M_IMPORTED


def _popup_lines(text: str) -> Tuple[str, str]:
    m = re.findall(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){2,3}", text)
    if not m:
        return text, ""
    code = m[-1]
    return text.replace(code, "").rstrip(), code


def _build_popup(root, why: str) -> dict:
    import tkinter as tk

    root.title("振动测量报告 · 安装证书")
    root.resizable(False, False)
    with contextlib.suppress(
        tk.TclError
    ):  # an icon Tk cannot read: keep its own
        from spm_report.config import ROOT

        if (ROOT / "spm.ico").exists():
            root.iconbitmap(str(ROOT / "spm.ico"))
    sentence0, code0 = _popup_lines(why)
    msg = tk.StringVar(root, value=sentence0)
    codev = tk.StringVar(root, value=code0)
    # pady 元组只能给 pack()：给 Label 会 TclError，10-30 版因此整个窗口没出来
    tk.Label(
        root,
        textvariable=msg,
        wraplength=460,
        justify="left",
        font=("Microsoft YaHei", 11),
        padx=20,
    ).pack(pady=(16, 4))
    tk.Label(
        root, textvariable=codev, font=("Consolas", 16, "bold"), fg="#bb2227"
    ).pack(pady=(0, 10))
    token = code0 or why

    def render(text):
        sx, cx = _popup_lines(text)
        msg.set(sx)
        codev.set(cx)

    def copy():
        root.clipboard_clear()
        root.clipboard_append(token)
        root.update()

    state = {"imported": False}

    def import_path(p):
        ok, text = import_license(p)
        if ok:
            state["imported"] = True
            root.destroy()
        else:
            render(text)

    def pick():
        from tkinter import filedialog

        p = filedialog.askopenfilename(
            parent=root,
            title="选供应商发来的安装证书",
            filetypes=[("安装证书", "*.lic"), ("所有文件", "*.*")],
        )
        if p:
            import_path(Path(p))

    row = tk.Frame(root)
    row.pack(pady=(0, 14))
    buttons = [("复制", copy), ("导入证书", pick), ("关闭", root.destroy)]
    for text, cmd in buttons:
        tk.Button(row, text=text, width=10, command=cmd).pack(
            side="left", padx=6
        )
    return {
        "msg": msg,
        "code": codev,
        "buttons": [t for t, _ in buttons],
        "import_path": import_path,
        "state": state,
    }


def notify(why: str, folder: Optional[Path] = None) -> bool:
    if os.environ.get("SPM_NO_GUI") == "1":
        return False
    try:
        import tkinter as tk
    except ImportError as e:
        return _console_notice(why, folder, e)
    try:
        root = tk.Tk()
        try:
            ui = _build_popup(root, why)
        except Exception:
            root.destroy()
            raise
        root.mainloop()
        return ui["state"]["imported"]
    except (tk.TclError, OSError) as e:  # no screen, or Tk cannot start
        return _console_notice(why, folder, e)


def _console_notice(why: str, folder: Optional[Path], error: Exception) -> bool:
    """The popup could not open: leave the reason in a file and say it on the console."""
    text = f"无法打开安装证书窗口：{type(error).__name__}: {error}\n{why}\n"
    with contextlib.suppress(OSError):
        write_atomic(Path(folder or ROOT) / "弹窗错误.txt", text)
    say(text)
    with contextlib.suppress(
        EOFError, RuntimeError, OSError
    ):  # no console to wait on
        input("请将上方机器码发送给供应商，按回车键关闭")
    return False


def check_reset(
    raw: bytes,
    machine: Optional[str] = None,
    public_key_b64: Optional[str] = None,
) -> dict:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        good = _verify(data["signature"], payload_bytes(data), public_key_b64)
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):  # not a certificate
        raise ValueError("证书无效（已被修改或非供应商签发）") from None
    if not good:
        raise ValueError("证书无效（已被修改或非供应商签发）")
    machine = (
        machine or machine_code()
    )  # PcCodeUnreadable is a ValueError with M_UNREADABLE
    if data.get("machine") != machine:
        raise ValueError("该证书与本机不匹配，请将机器码发送给供应商重新签发")
    if not data.get("reset_admin"):
        raise ValueError("该文件不是重设证书，请联系供应商重新签发")
    try:
        end = _end_date(data.get("expires"))
    except ValueError:
        raise ValueError("证书无效（已被修改或非供应商签发）") from None
    if (
        end is not None and _latest_known_day(end) > end
    ):  # good through its last day
        raise ValueError("该重设证书已过期，请联系供应商重新签发")
    return data
