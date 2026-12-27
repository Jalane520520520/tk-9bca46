
import sys
from pathlib import Path

from PIL import Image

MAX_BYTES = 300 * 1024
NARROWEST_READABLE_WIDTH = 400


class TooBig(Exception):
    pass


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
        if image.width < NARROWEST_READABLE_WIDTH:
            raise TooBig(f"{path}: {path.stat().st_size // 1024} KB at {image.width} px wide")
        image = image.resize(
            (int(image.width * 0.85), int(image.height * 0.85)), Image.LANCZOS
        )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(f"{arg}: {shrink(Path(arg)) // 1024} KB")
