"""Make each screenshot quick to load in a pull request, on a phone too: at most
300 KB. One already that small is left as it is (256 colours band a gradient); a
bigger one gets 256 colours, then gets smaller until it fits, and TooBig when it
still does not at 400 pixels wide (scripts/evidence.sh then stops). It stays a PNG (the
workflows upload /tmp/evidence/*.png). Usage: python tools/evidence/shrink.py PNG..."""

import sys
from pathlib import Path

from PIL import Image

MAX_BYTES = 300 * 1024


class TooBig(Exception):
    """Under 400 pixels wide the page cannot be read, so shrinking stops there."""


def shrink(path: Path) -> int:
    if path.stat().st_size <= MAX_BYTES:
        return path.stat().st_size
    image = Image.open(path).convert("RGB")
    while True:
        image.quantize(256, method=Image.Quantize.FASTOCTREE).save(
            path, optimize=True
        )
        if path.stat().st_size <= MAX_BYTES:
            return path.stat().st_size
        if image.width < 400:
            raise TooBig(f"{path}: {path.stat().st_size // 1024} KB at {image.width} px wide")
        image = image.resize(
            (int(image.width * 0.85), int(image.height * 0.85)), Image.LANCZOS
        )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(f"{arg}: {shrink(Path(arg)) // 1024} KB")
