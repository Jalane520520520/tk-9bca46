import os
import threading
import time
from pathlib import Path
from typing import Union

_LOCK = threading.Lock()


def write_atomic(
    path: Union[str, Path], data: Union[str, bytes], encoding: str = "utf-8"
) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with _LOCK:  # noqa: PLR1702
        try:
            if isinstance(data, bytes):
                # nosemgrep: state-file-written-in-place
                f = open(tmp, "wb")
            else:
                # nosemgrep: state-file-written-in-place
                f = open(tmp, "w", encoding=encoding)
            with f:
                f.write(data)  # pyright: ignore[reportArgumentType]
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(8):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 7:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
