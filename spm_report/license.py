from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional, Tuple

from spm_report.atomic import write_atomic
from spm_report.config import ROOT

LICENSE_NAME = "license.lic"
CODE_NAME = "机器码.txt"
STATE_NAME = "license_state.json"
PUBLIC_KEY_B64 = "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw="

M_NO = "未找到安装证书。请将以下机器码发送给供应商："
M_BAD = "安装证书无效（文件已被修改），请联系供应商"
M_OTHER = "该证书与本机不匹配，请联系供应商"
M_UNREADABLE = "无法读取本机信息，请重新打开软件，仍不行请联系供应商"
ID_NAME = "machine_id.json"
# A saved "latest date seen" more than this past the certificate's end date is a wrong clock, not a real expiry
MAX_PAST_END = datetime.timedelta(days=366)


def _fmt(h: str, groups: int = 4) -> str:
    return "-".join(h[i * 4 : i * 4 + 4] for i in range(groups)).upper()


_UUID_RE = re.compile(r"[0-9a-f-]{32,36}")


def _id_key(guid: str) -> bytes:
    return hashlib.sha256(("spmid|" + guid).encode()).digest()


def _id_mac(guid: str, uuid: str) -> str:
    return hmac.new(
        _id_key(guid), json.dumps(uuid).encode(), "sha256"
    ).hexdigest()


def _id_paths():
    ps = [Path(ROOT) / ID_NAME]
    pd = os.environ.get("ProgramData")
    if pd:
        ps.append(Path(pd) / "SPMReport" / ID_NAME)
    return ps


def _recall_uuid(guid: str) -> Optional[str]:
    """The hardware UUID read earlier on this PC. Counts only if it is sealed with this PC's MachineGuid,
    so a copy from another PC or a hand-edited file is ignored."""
    for p in _id_paths():
        try:
            d = json.loads(p.read_text("utf-8"))
            if hmac.compare_digest(
                d["mac"], _id_mac(guid, d["uuid"])
            ) and _UUID_RE.fullmatch(d["uuid"]):
                return d["uuid"]
        except Exception:  # noqa: BLE001, S112
            continue
    return None


def _remember_uuid(guid: str, uuid: str) -> None:
    if _recall_uuid(guid) == uuid:
        return
    body = json.dumps({"uuid": uuid, "mac": _id_mac(guid, uuid)})
    for p in _id_paths():
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(p, body)
        except Exception:  # noqa: BLE001, S110
            pass


def _raw_machine_id() -> str:
    parts = []
    if sys.platform == "win32":
        guid = hw = ""
        try:
            import winreg

            k = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
            )
            guid = str(winreg.QueryValueEx(k, "MachineGuid")[0]).lower()
        except Exception:  # noqa: BLE001, S110
            pass
        try:
            out = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_ComputerSystemProduct).UUID",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=0x08000000,
            ).stdout.strip()
            if re.fullmatch(r"[0-9A-Fa-f-]{32,36}", out) and set(
                out.replace("-", "").lower()
            ) - {"f", "0"}:
                hw = out.lower()
        except Exception:  # noqa: BLE001, S110
            pass
        if guid and hw:
            _remember_uuid(guid, hw)
        elif guid:  # PowerShell slow, blocked or empty: use the UUID this PC gave last time, so the code does not change
            hw = _recall_uuid(guid) or ""
        parts = [p for p in (guid, hw) if p]
    elif (
        sys.platform == "darwin"
    ):  # 开发机：硬件 UUID；uuid.getnode() 是会变的私有网卡地址（10-31 三天换 3 次码）
        try:
            out = subprocess.run(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
            m = re.search(r'"IOPlatformUUID" = "([0-9A-Fa-f-]{36})"', out)
            if m:
                parts.append(m.group(1).lower())
        except Exception:  # noqa: BLE001, S110
            pass
    else:
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                parts.append(Path(p).read_text().strip())
                break
            except Exception:  # noqa: BLE001, S110
                pass
        if not parts:
            import uuid

            parts.append(str(uuid.getnode()))
    return "|".join(parts)


_CODE: Optional[str] = None


def machine_code() -> str:
    global _CODE
    if _CODE is None:
        raw = _raw_machine_id()
        _CODE = (
            _fmt(hashlib.sha256(("SPM-v1|" + raw).encode()).hexdigest())
            if raw
            else ""
        )  # nothing readable: no shared code
    return _CODE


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


def _state_paths(folder: Path):
    ps = [folder / STATE_NAME]
    pd = os.environ.get("ProgramData")
    if pd:
        ps.append(Path(pd) / "SPMReport" / STATE_NAME)
    return ps


def _mac(machine: str, last_seen: str) -> str:
    key = hashlib.sha256(("spmstate|" + machine).encode()).digest()
    return hmac.new(key, json.dumps(last_seen).encode(), "sha256").hexdigest()


def _reg_read() -> Optional[str]:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        return winreg.QueryValueEx(
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SPMReport"),
            "state",
        )[0]
    except Exception:  # noqa: BLE001
        return None


def _reg_write(text: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg

        winreg.SetValueEx(
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\SPMReport"),
            "state",
            0,
            winreg.REG_SZ,
            text,
        )
    except Exception:  # noqa: BLE001, S110
        pass


def _state_limit(exp: Optional[str]) -> Optional[datetime.date]:
    if not exp:
        return None
    try:
        return datetime.date.fromisoformat(exp) + MAX_PAST_END
    except OverflowError:  # an end date in the last year the calendar has
        return datetime.date.max


def _read_state(
    folder: Path, machine: str, limit: Optional[datetime.date] = None
) -> str:
    last = ""
    texts = []
    for p in _state_paths(folder):
        try:
            texts.append(p.read_text("utf-8"))
        except Exception:  # noqa: BLE001, S110
            pass
    r = _reg_read()
    if r:
        texts.append(r)
    for t in texts:
        try:
            d = json.loads(t)
            if hmac.compare_digest(
                d["mac"], _mac(machine, d["last_seen"])
            ) and (
                limit is None
                or datetime.date.fromisoformat(d["last_seen"]) <= limit
            ):
                last = max(last, d["last_seen"])
        except Exception:  # noqa: BLE001, S112
            continue
    return last


def _write_state(folder: Path, machine: str, last_seen: str) -> None:
    body = {"last_seen": last_seen, "mac": _mac(machine, last_seen)}
    _reg_write(json.dumps(body))
    for p in _state_paths(folder):
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(p, json.dumps(body))
        except Exception:  # noqa: BLE001, S110
            pass


def _write_code_file(folder: Path, text: str) -> None:
    try:
        write_atomic(folder / CODE_NAME, text + "\n")
    except Exception:  # noqa: BLE001, S110
        pass


def check(  # noqa: PLR0913
    folder: Optional[Path] = None,
    today: Optional[datetime.date] = None,
    public_key_b64: Optional[str] = None,
    machine: Optional[str] = None,
) -> Tuple[bool, str]:
    folder = Path(folder or ROOT)
    machine = machine or machine_code()
    today = today or datetime.date.today()  # noqa: TID251
    if not machine:
        return False, M_UNREADABLE
    path = folder / LICENSE_NAME
    if not path.exists():
        msg = M_NO + machine
        _write_code_file(folder, msg)
        return False, msg
    ok, why, data = _judge(
        path.read_bytes(), folder, machine, today, public_key_b64
    )
    if why == M_OTHER_FULL:
        _write_code_file(folder, M_NO + machine)
        return False, M_OTHER + "\n这台电脑的机器码：" + machine
    if data is not None:
        limit = _state_limit(data.get("expires"))
        last = _read_state(folder, machine, limit)
        seen = max(today, datetime.date.fromisoformat(last)) if last else today
        if (
            limit is None or seen <= limit
        ):  # a far-off date is not saved: it would expire the certificate for good
            _write_state(folder, machine, seen.isoformat())
    return ok, why


M_OTHER_FULL = "__other_machine__"


def _judge(  # noqa: PLR0913
    raw: bytes,
    folder: Path,
    machine: str,
    today: datetime.date,
    public_key_b64: Optional[str],
) -> Tuple[bool, str, Optional[dict]]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        valid = _verify(data["signature"], payload_bytes(data), public_key_b64)
    except Exception:  # noqa: BLE001
        return False, M_BAD, None
    if not valid:
        return False, M_BAD, None
    if data.get("machine") != machine:
        return False, M_OTHER_FULL, None
    if not isinstance(data.get("serial"), (str, type(None))):
        return False, M_BAD, None
    exp = data.get("expires")
    try:
        if exp and not (
            isinstance(exp, str)
            and len(exp) == 10
            and exp[4] == "-"
            and exp[7] == "-"
        ):
            raise ValueError
        if exp:
            datetime.date.fromisoformat(exp)
    except ValueError:
        return False, f"证书到期日 {exp} 无效，请联系供应商重新签发", None
    last = _read_state(folder, machine, _state_limit(exp))
    seen = max(today, datetime.date.fromisoformat(last)) if last else today
    if exp and seen > datetime.date.fromisoformat(exp):
        return False, f"安装证书已过期（到期日 {exp}），请联系供应商续期", data
    return (
        True,
        f"安装证书有效：{data.get('customer')}"
        + (f"，到期日 {exp}" if exp else "，长期有效"),
        data,
    )


M_IMPORTED = "证书已导入，请重新启动软件"


def import_license(  # noqa: PLR0913
    src: Path,
    folder: Optional[Path] = None,
    public_key_b64: Optional[str] = None,
    machine: Optional[str] = None,
) -> Tuple[bool, str]:
    folder = Path(folder or ROOT)
    machine = machine or machine_code()
    if not machine:
        return False, M_UNREADABLE
    target = folder / LICENSE_NAME
    try:
        raw = Path(src).read_bytes()
    except Exception:  # noqa: BLE001
        return False, "无法读取该文件，请重新选择"
    ok, why, data = _judge(
        raw,
        folder,
        machine,
        datetime.date.today(),  # noqa: TID251
        public_key_b64,  # noqa: RUF100, TID251
    )
    if ok and data.get("reset_admin"):  # pyright: ignore[reportOptionalMemberAccess]
        return False, "此文件为重设管理员证书，请在登录页点击「忘记密码」导入"
    if not ok:
        return False, (
            M_OTHER + "\n这台电脑的机器码：" + machine
        ) if why == M_OTHER_FULL else why
    tmp = folder / (LICENSE_NAME + ".new")
    try:
        old = target.read_bytes() if target.exists() else None
        if old is not None and old != raw:
            try:
                serial = (
                    json.loads(old.decode("utf-8-sig")).get("serial") or "未知"
                )
            except Exception:  # noqa: BLE001
                serial = "未知"
            # nosemgrep: state-file-written-in-place
            (folder / f"license_旧_{serial}.lic").write_bytes(old)
        tmp.write_bytes(raw)
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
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
    try:
        from spm_report.config import ROOT

        if (ROOT / "spm.ico").exists():
            root.iconbitmap(str(ROOT / "spm.ico"))
    except Exception:  # noqa: BLE001, S110
        pass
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

        root = tk.Tk()
        try:
            ui = _build_popup(root, why)
        except Exception:
            root.destroy()
            raise
        root.mainloop()
        return ui["state"]["imported"]
    except Exception as e:  # noqa: BLE001
        text = f"无法打开安装证书窗口：{type(e).__name__}: {e}\n{why}\n"
        try:
            # nosemgrep: state-file-written-in-place
            (Path(folder or ROOT) / "弹窗错误.txt").write_text(text, "utf-8")
        except Exception:  # noqa: BLE001, S110
            pass
        print(text, flush=True)  # noqa: T201
        try:
            input("请将上方机器码发送给供应商，按回车键关闭")
        except Exception:  # noqa: BLE001, S110
            pass
        return False


def check_reset(
    raw: bytes,
    machine: Optional[str] = None,
    public_key_b64: Optional[str] = None,
) -> dict:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        good = _verify(data["signature"], payload_bytes(data), public_key_b64)
    except Exception:  # noqa: BLE001
        raise ValueError("证书无效（已被修改或非供应商签发）") from None
    if not good:
        raise ValueError("证书无效（已被修改或非供应商签发）")
    machine = machine or machine_code()
    if not machine:
        raise ValueError(M_UNREADABLE)
    if data.get("machine") != machine:
        raise ValueError("该证书与本机不匹配，请将机器码发送给供应商重新签发")
    if not data.get("reset_admin"):
        raise ValueError("该文件不是重设证书，请联系供应商重新签发")
    return data
