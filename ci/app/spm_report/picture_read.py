"""Reading a measuring-point picture: upright, the way every output draws it, or
PictureUnreadable when the file cannot be read all the way."""

from __future__ import annotations

import dataclasses
import io
import struct
from pathlib import Path
from typing import Optional


class PictureUnreadable(Exception):
    """The file is not a picture Pillow can read (damaged, missing, wrong kind)."""


@dataclasses.dataclass(frozen=True)
class Picture:
    data: bytes
    media_type: str


def upright_picture(path: Path) -> Optional[bytes]:
    """The photo turned upright as PNG/JPEG bytes; None only when it is already
    upright (nothing to do). A file that cannot be read is PictureUnreadable."""
    from PIL import Image, ImageOps

    try:
        with Image.open(path) as im:
            if im.getexif().get(0x0112, 1) in (0, 1):
                return None
            kind = im.format if im.format in ("JPEG", "PNG") else "PNG"
            out = io.BytesIO()
            ImageOps.exif_transpose(im).save(
                out, kind, **({"quality": 95} if kind == "JPEG" else {})
            )
            return out.getvalue()
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as e:
        raise PictureUnreadable(f"{path.name}: {e}") from e


def check_picture(data: bytes) -> None:
    """Read the whole picture once, turned upright the way a Report draws it. A file
    whose header reads but whose picture does not (a photo cut short) is
    PictureUnreadable, so it is refused when it is uploaded, not when it is printed."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as im:
            ImageOps.exif_transpose(im).load()
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as e:
        raise PictureUnreadable(str(e)) from e


def _media_type(data: bytes) -> str:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as im:
        return Image.MIME.get(im.format or "", "application/octet-stream")


def picture_for_report(path: Path) -> Picture:
    """What every output draws for a measuring-point picture: the bytes, upright,
    and their kind read from the bytes themselves (not from the file name)."""
    data = upright_picture(path)
    if data is None:
        try:
            data = path.read_bytes()
        except OSError as e:
            raise PictureUnreadable(f"{path.name}: {e}") from e
    return Picture(data, _media_type(data))


def _top_down_bmp_fixed(data: bytes) -> bytes:
    """bmp 有一种“从上往下存”的写法（高度是负数，Windows 截图常见），Word 库读不了，
    这里翻成普通写法；其他图片原样返回。"""
    if len(data) < 54 or data[:2] != b"BM":
        return data
    offset = struct.unpack_from("<I", data, 10)[0]
    width, height = struct.unpack_from("<ii", data, 18)
    bpp, compression = struct.unpack_from("<HI", data, 28)
    if height >= 0 or compression not in (0, 3):
        return data
    row = ((bpp * width + 31) // 32) * 4
    rows = [
        data[offset + i * row : offset + (i + 1) * row] for i in range(-height)
    ]
    fixed = bytearray(data[:offset]) + b"".join(reversed(rows))
    struct.pack_into("<i", fixed, 22, -height)
    return bytes(fixed)


def word_picture(path: Path) -> io.BytesIO:
    """The picture for Word's add_picture, upright; a damaged one is PictureUnreadable.
    The file on disk is never touched."""
    data = picture_for_report(path).data
    if path.suffix.lower() == ".bmp":
        data = _top_down_bmp_fixed(data)
    return io.BytesIO(data)
