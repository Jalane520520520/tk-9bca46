"""Make each screenshot quick to load in a pull request, on a phone too: at most
300 KB. One already that small is left as it is (256 colours band a gradient); a
bigger one gets 256 colours, then gets smaller until it fits. It stays a PNG (the
workflows upload /tmp/evidence/*.png). Usage: python tools/evidence/shrink.py PNG..."""

import sys
from pathlib import Path

from PIL import Image

MAX_BYTES = 300 * 1024


def shrink(path: Path) -> int:
    if path.stat().st_size <= MAX_BYTES:
        return path.stat().st_size
    image = Image.open(path).convert("RGB")
    while True:
        image.quantize(256, method=Image.Quantize.FASTOCTREE).save(
            path, optimize=True
        )
        if path.stat().st_size <= MAX_BYTES or image.width < 400:
            return path.stat().st_size
        image = image.resize(
            (int(image.width * 0.85), int(image.height * 0.85)), Image.LANCZOS
        )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(f"{arg}: {shrink(Path(arg)) // 1024} KB")
