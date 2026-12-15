import tempfile
from pathlib import Path

PW = "t3st-pa55 密码"


def tmp() -> Path:
    return Path(tempfile.mkdtemp())


def write_bom(path: Path, text: str):
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
