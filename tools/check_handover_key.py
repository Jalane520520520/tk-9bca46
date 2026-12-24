"""Before a hand-over: the key.pem in every 交客户_v* folder signs for the app's public key.

The private key is never in git, so CI has no hand-over folder to look at; run this on the
machine that holds out/. Folders before 交客户_v1.13 held a test key and are not checked.
Usage, from the project folder: python tools/check_handover_key.py [out folder]
Exit 0 only if there is at least one key and every key matches.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from spm_report.license import PUBLIC_KEY_B64  # noqa: E402
from tools import make_license  # noqa: E402

FIRST_REAL_KEY = (1, 13)
HANDOVER_VERSION = re.compile(r"交客户_v(\d+)\.(\d+)")


def _handover_version(folder_name: str) -> tuple[int, ...]:
    """(1, 13) for 交客户_v1.13; a folder with no version is (0,), before every real key."""
    found = HANDOVER_VERSION.match(folder_name)
    return tuple(int(part) for part in found.groups()) if found else (0,)


def handover_keys(out_dir: Path) -> list[Path]:
    """The key.pem of every hand-over folder that holds the real key, oldest first."""
    return [
        key
        for key in sorted(Path(out_dir).glob("交客户_v*/key.pem"))
        if _handover_version(key.parent.name) >= FIRST_REAL_KEY
    ]


def mismatched_keys(keys: list[Path], app_public_key: str) -> list[Path]:
    """The keys whose public half is not app_public_key."""
    return [
        key
        for key in keys
        if make_license.pub_b64(make_license.load_key(key)) != app_public_key
    ]


def main(argv: list[str]) -> int:
    out_dir = Path(argv[0]) if argv else ROOT / "out"
    keys = handover_keys(out_dir)
    if not keys:
        print(f"没有交付文件夹：{out_dir} 里没有 交客户_v*/key.pem")
        return 1
    wrong = mismatched_keys(keys, PUBLIC_KEY_B64)
    for key in wrong:
        print(f"{key} 不是正式钥匙")
    print(f"查了 {len(keys)} 把钥匙，{len(wrong)} 把不对")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
