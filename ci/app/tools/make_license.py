from __future__ import annotations

import base64
import datetime
import os
import secrets
import sys
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report.license import payload_bytes

KEY_MISSING = "缺私钥文件 key.pem：请放在发证工具.exe 同一个文件夹"


class KeyMissing(FileNotFoundError):
    pass


def default_key_path(exe_dir: Optional[Path] = None) -> Path:
    if os.environ.get("SPM_LICENSE_KEY"):
        return Path(os.environ["SPM_LICENSE_KEY"])
    if exe_dir is None and getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
    if exe_dir is not None and (Path(exe_dir) / "key.pem").exists():
        return Path(exe_dir) / "key.pem"
    return Path.home() / ".ssh" / "spm_license_ed25519"


DEFAULT_KEY = default_key_path()


def pub_b64(priv: Ed25519PrivateKey) -> str:
    return base64.b64encode(
        priv.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    ).decode()


def new_key(path: Path) -> str:
    path = Path(path)
    if path.exists():
        raise SystemExit(f"私钥已存在：{path}（不覆盖）")
    priv = Ed25519PrivateKey.generate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    try:
        path.chmod(0o600)
    except Exception:  # noqa: BLE001, S110
        pass
    return pub_b64(priv)


def load_key(path: Optional[Path] = None) -> Ed25519PrivateKey:
    p = Path(path or default_key_path())
    if not p.exists():
        raise KeyMissing(KEY_MISSING)
    try:
        return serialization.load_pem_private_key(p.read_bytes(), password=None)
    except (ValueError, TypeError, OSError):
        raise KeyMissing(
            "key.pem 打不开：文件坏了或不是发证私钥，请换回正确的 key.pem"
        ) from None


def issue(  # noqa: PLR0913
    priv: Ed25519PrivateKey,
    customer: str,
    machine: str,
    expires: Optional[str] = None,
    issued: Optional[datetime.date] = None,
    serial: Optional[str] = None,
    reset_admin: bool = False,
) -> dict:
    data = {
        "customer": customer,
        "machine": machine.strip().upper(),
        "issued": (issued or datetime.date.today()).isoformat(),
        "expires": expires or None,
        "serial": serial or secrets.token_hex(4).upper(),
    }
    if reset_admin:
        data["reset_admin"] = True
    data["signature"] = base64.b64encode(
        priv.sign(payload_bytes(data))
    ).decode()
    return data
