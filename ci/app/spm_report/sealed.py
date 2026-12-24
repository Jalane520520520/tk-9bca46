"""A value kept in a small JSON file and sealed with a key made from this PC.

Two things use it: the latest date the app was started (license.py) and the PC's hardware id (pc_identity.py).
A file copied from another PC, or edited by hand, does not unseal and is ignored.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from spm_report.atomic import write_atomic

SEAL_FIELD = "seal"  # the name of the seal inside the file
OLD_SEAL_FIELD = "mac"  # what older versions called it; read once, then moved (see move_old_saved)


class NotSealed(ValueError):
    """The text is not JSON, has no such field, or its seal does not belong to this PC."""


class Slot(NamedTuple):
    """Which value in which kind of file: `label` starts the key, `field` names the value in the file."""

    label: str
    field: str
    seal_field: str = SEAL_FIELD


def seal(slot: Slot, pc_key: str, value: str) -> str:
    key = hashlib.sha256((slot.label + pc_key).encode()).digest()
    return hmac.new(key, json.dumps(value).encode(), "sha256").hexdigest()


def sealed_text(slot: Slot, pc_key: str, value: str) -> str:
    return json.dumps(
        {slot.field: value, SEAL_FIELD: seal(slot, pc_key, value)}
    )


def unseal(text: str, slot: Slot, pc_key: str) -> str:
    try:
        data = json.loads(text)
        value, given = data[slot.field], data[slot.seal_field]
        sealed = hmac.compare_digest(given, seal(slot, pc_key, value))
    except Exception as error:
        raise NotSealed(slot.field) from error
    if not sealed:
        raise NotSealed(slot.field)
    return value


def read_texts(paths: Iterable[Path]) -> list[str]:
    texts = []
    for path in paths:
        try:
            texts.append(path.read_text("utf-8"))
        except (OSError, ValueError):
            continue  # a missing or unreadable copy is just not there
    return texts


def save_everywhere(paths: Iterable[Path], text: str) -> None:
    """Write the same text to every copy. A copy that cannot be written is skipped: the others still hold it."""
    for path in paths:
        with contextlib.suppress(OSError):  # the other copies still hold it
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, text)


def delete_all(paths: Iterable[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # a copy that cannot be deleted is read as the old kind again next start, and moved again
