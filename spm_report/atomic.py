"""One safe write for every state file: write a temp file, then replace the real file (ticket 22).

A failure at any point (disk full, power off, killed) leaves the old file as it was.
"""

import os
import threading
import time
from pathlib import Path
from typing import IO, Any, Union

# Windows keeps a file busy for a moment while a virus scanner or an open Word looks at it, and
# os.replace then raises PermissionError. Try again, waiting REPLACE_WAIT, 2 x REPLACE_WAIT ...
# between tries: 0.1 + 0.2 + ... + 0.7 = 2.8 s in all, then give up.
REPLACE_TRIES = 8
REPLACE_WAIT = 0.1


def _temp_path(path: Path) -> Path:
    """A temp name no other save shares: the server answers each request on its own thread, so
    two saves of one file can run at once, and they must not write into one temp file."""
    return path.with_name(
        f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )


def _write_to_disk(f: IO[Any], data: Union[str, bytes]) -> None:
    f.write(data)
    f.flush()
    os.fsync(f.fileno())


def _write_temp(tmp: Path, data: Union[str, bytes], encoding: str) -> None:
    if isinstance(data, bytes):
        with open(tmp, "wb") as f:
            _write_to_disk(f, data)
    else:
        with open(tmp, "w", encoding=encoding) as f:
            _write_to_disk(f, data)


def _replace_with_retry(tmp: Path, path: Path) -> None:
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT * (attempt + 1))


def write_atomic(
    path: Union[str, Path], data: Union[str, bytes], encoding: str = "utf-8"
) -> None:
    path = Path(path)
    tmp = _temp_path(path)
    try:
        _write_temp(tmp, data, encoding)
        _replace_with_retry(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
