from __future__ import annotations

import base64
import secrets
from pathlib import Path

from spm_report.atomic import write_atomic
from spm_report.host import is_windows

_KEY_FILE = ".dev_key"


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), buf), BLOB()
    fn = (
        ctypes.windll.crypt32.CryptProtectData
        if protect
        else ctypes.windll.crypt32.CryptUnprotectData
    )
    ok = (
        fn(
            ctypes.byref(src),
            "SPM报告" if protect else None,
            None,
            None,
            None,
            0x01,
            ctypes.byref(out),
        )
        if protect
        else fn(
            ctypes.byref(src), None, None, None, None, 0x01, ctypes.byref(out)
        )
    )
    if not ok:
        raise OSError(
            "Windows 加密/解密失败（密文可能来自别的电脑或别的 Windows 用户）"
        )
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _dev_key(folder: Path) -> bytes:
    f = folder / _KEY_FILE
    if not f.exists():
        write_atomic(f, secrets.token_bytes(32))
    return f.read_bytes()


def protect(text: str, folder: Path) -> str:
    data = text.encode("utf-8")
    if is_windows():
        return "dpapi:" + base64.b64encode(_dpapi(data, True)).decode()
    key = _dev_key(folder)
    return (
        "dev:"
        + base64.b64encode(
            bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
        ).decode()
    )


def unprotect(blob: str, folder: Path) -> str:
    if not blob:
        return ""
    kind, _, body = blob.partition(":")
    raw = base64.b64decode(body)
    if kind == "dpapi":
        return _dpapi(raw, False).decode("utf-8")
    if kind == "dev":
        key = _dev_key(folder)
        return bytes(b ^ key[i % len(key)] for i, b in enumerate(raw)).decode(
            "utf-8"
        )
    raise ValueError("看不懂的密码格式")
