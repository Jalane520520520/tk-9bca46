"""A saved-state file that cannot be read (garbage, GBK text) never stops the app (ticket 50).

The file is renamed to <name>.bad so nothing is lost, defaults are used, and every
page says which file it was until the next start. A UTF-8 BOM (Notepad) is not
damage: the file is read as it is.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

_LOCK = threading.Lock()
DAMAGED: Dict[str, str] = {}  # file name -> what the page says


def set_aside(path: Union[str, Path], raw: Optional[bytes] = None) -> None:
    """Rename a damaged file to <name>.bad. A file rewritten since it was read (bytes no
    longer raw) is left alone and not named: the next read judges it again."""
    path = Path(path)
    bad = path.with_name(path.name + ".bad")
    with _LOCK:
        try:
            if raw is not None and path.read_bytes() != raw:
                return
            os.replace(path, bad)
        except OSError:
            if path.name in DAMAGED:
                return
            kept = f"无法改名为 {bad.name}"
        else:
            kept = f"原文件已保存为 {bad.name}"
        DAMAGED[path.name] = f"{path.name} 已损坏，已改用默认设置；{kept}"


def notices() -> List[str]:
    with _LOCK:
        return list(DAMAGED.values())


def forget() -> None:
    with _LOCK:
        DAMAGED.clear()


def read_raw(path: Union[str, Path]) -> Optional[Tuple[bytes, str]]:
    """(the bytes, the text with any BOM dropped); None when missing or set aside."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    try:
        return raw, raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        set_aside(path, raw)
        return None


def read_text(path: Union[str, Path]) -> Optional[str]:
    """The file as text (BOM dropped); None when it is missing or was set aside."""
    got = read_raw(path)
    return None if got is None else got[1]


def read_json(path: Union[str, Path], default, want: type = object):
    """The file's JSON value; default when it is missing or was set aside."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return default
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError:  # UnicodeDecodeError is one
        set_aside(path, raw)
        return default
    if not isinstance(data, want):
        set_aside(path, raw)
        return default
    return data
