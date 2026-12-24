"""Which computer this is: the PC code (机器码) the Provider issues a certificate for.

Reading is separate from remembering. `read_identity` only reads (and, when PowerShell does not answer on
Windows, falls back to the hardware UUID saved earlier); `machine_code` is the one place that saves a fresh one.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from spm_report.config import ROOT
from spm_report.sealed import (
    OLD_SEAL_FIELD,
    NotSealed,
    Slot,
    delete_all,
    read_texts,
    save_everywhere,
    sealed_text,
    unseal,
)

M_UNREADABLE = (
    "无法读取本机硬件信息。请重新启动软件；如问题仍然存在，请联系供应商。"
)
SAVED_UUID_NAME = "pc_hardware_uuid.json"
SAVED_UUID = Slot("spm-hardware-uuid|", "uuid")
# What older versions wrote on client PCs. Read once on the first start after the update, then moved.
OLD_SAVED_UUID_NAME = "machine_id.json"
OLD_SAVED_UUID = Slot("spmid|", "uuid", OLD_SEAL_FIELD)
UUID_SHAPE = r"[0-9A-Fa-f-]{32,36}"
SAVED_UUID_SHAPE = r"[0-9a-f-]{32,36}"  # what is saved is already lower case


class PcCodeUnreadable(ValueError):
    """Nothing about this PC could be read, so there is no PC code to give or to check a certificate against."""


class Identity(NamedTuple):
    raw: str  # what the PC code is made from; "" when nothing could be read
    guid: str  # Windows MachineGuid ("" elsewhere or when unreadable)
    live_uuid: (
        str  # hardware UUID PowerShell answered just now ("" when it did not)
    )


def _fmt(h: str, groups: int = 4) -> str:
    return "-".join(h[i * 4 : i * 4 + 4] for i in range(groups)).upper()


def _saved_uuid_paths(name: str = SAVED_UUID_NAME) -> list[Path]:
    paths = [Path(ROOT) / name]
    program_data = os.environ.get("ProgramData")
    if program_data:
        paths.append(Path(program_data) / "SPMReport" / name)
    return paths


def _valid_uuid(text: str, slot: Slot, guid: str) -> str | None:
    try:
        hardware_uuid = unseal(text, slot, guid)
    except NotSealed:
        return None
    if isinstance(hardware_uuid, str) and re.fullmatch(
        SAVED_UUID_SHAPE, hardware_uuid
    ):
        return hardware_uuid
    return None


def recall_hardware_uuid(guid: str) -> str | None:
    """The hardware UUID read earlier on this PC. Counts only if it is sealed with this PC's MachineGuid,
    so a copy from another PC or a hand-edited file is ignored. The files of the old kind count too until
    they are moved (move_old_saved_uuid)."""
    for name, slot in (
        (SAVED_UUID_NAME, SAVED_UUID),
        (OLD_SAVED_UUID_NAME, OLD_SAVED_UUID),
    ):
        for text in read_texts(_saved_uuid_paths(name)):
            hardware_uuid = _valid_uuid(text, slot, guid)
            if hardware_uuid:
                return hardware_uuid
    return None


def remember_hardware_uuid(guid: str, hardware_uuid: str) -> None:
    if recall_hardware_uuid(guid) == hardware_uuid:
        return
    save_everywhere(
        _saved_uuid_paths(),
        sealed_text(SAVED_UUID, guid, hardware_uuid),
    )


def move_old_saved_uuid(guid: str) -> None:
    """The one-time move: files of the old kind are written again under the new name, then deleted.
    Files that do not unseal for this PC are left alone."""
    old_paths = _saved_uuid_paths(OLD_SAVED_UUID_NAME)
    for text in read_texts(old_paths):
        hardware_uuid = _valid_uuid(text, OLD_SAVED_UUID, guid)
        if hardware_uuid:
            save_everywhere(
                _saved_uuid_paths(),
                sealed_text(SAVED_UUID, guid, hardware_uuid),
            )
            delete_all(old_paths)
            return


def _windows_guid() -> str:
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        )
        return str(winreg.QueryValueEx(key, "MachineGuid")[0]).lower()
    except (ImportError, OSError):  # no registry, or no value
        return ""


def _windows_hardware_uuid() -> str:
    with contextlib.suppress(
        OSError, subprocess.SubprocessError
    ):  # no PowerShell, or timed out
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
            check=False,
        ).stdout.strip()
        if re.fullmatch(UUID_SHAPE, out) and set(
            out.replace("-", "").lower()
        ) - {"f", "0"}:
            return out.lower()
    return ""


def _windows_identity() -> Identity:
    guid, live_uuid = _windows_guid(), _windows_hardware_uuid()
    hardware_uuid = live_uuid
    if (
        guid and not live_uuid
    ):  # PowerShell slow, blocked or empty: use the UUID this PC gave last time
        hardware_uuid = recall_hardware_uuid(guid) or ""
    raw = "|".join(part for part in (guid, hardware_uuid) if part)
    return Identity(raw, guid, live_uuid)


def _mac_os_identity() -> Identity:
    """Development Mac: the hardware UUID. uuid.getnode() is a private network-card address that changes
    (10-31: three different codes in three days)."""
    with contextlib.suppress(
        OSError, subprocess.SubprocessError
    ):  # no ioreg, or timed out
        out = subprocess.run(
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
        found = re.search(r'"IOPlatformUUID" = "([0-9A-Fa-f-]{36})"', out)
        if found:
            return Identity(found.group(1).lower(), "", "")
    return Identity("", "", "")


def _linux_identity() -> Identity:
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        with contextlib.suppress(
            OSError
        ):  # not there on this system: try the next
            return Identity(Path(path).read_text().strip(), "", "")
    import uuid

    return Identity(str(uuid.getnode()), "", "")


def read_identity() -> Identity:
    if sys.platform == "win32":
        return _windows_identity()
    if sys.platform == "darwin":
        return _mac_os_identity()
    return _linux_identity()


def raw_machine_id() -> str:
    return read_identity().raw


_CODE: str | None = None
_UNREADABLE = False  # remembered too: asking again would wait for PowerShell's 20 seconds again


def machine_code() -> str:
    """The PC code. Raises PcCodeUnreadable when nothing about this PC can be read."""
    global _CODE, _UNREADABLE
    if _CODE is None and not _UNREADABLE:
        identity = read_identity()
        if not identity.raw:
            _UNREADABLE = True
        else:
            if identity.guid:
                move_old_saved_uuid(identity.guid)
            if identity.guid and identity.live_uuid:
                remember_hardware_uuid(identity.guid, identity.live_uuid)
            _CODE = _fmt(
                hashlib.sha256(("SPM-v1|" + identity.raw).encode()).hexdigest()
            )
    if _CODE is None:
        raise PcCodeUnreadable(M_UNREADABLE)
    return _CODE


def forget_machine_code() -> None:
    """Read the PC again on the next call (the answer is kept for the life of the process otherwise)."""
    global _CODE, _UNREADABLE
    _CODE, _UNREADABLE = None, False
