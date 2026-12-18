import re
import sys
import unittest
from pathlib import Path

DEAL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEAL / "ci" / "app" / "tools"))
import make_license as ml  # noqa: E402


class HandoverKeyTest(unittest.TestCase):
    def test_every_handover_key_matches_app(self):
        app_pub = re.search(
            r'PUBLIC_KEY[^=]*=\s*"([^"]+)"',
            (DEAL / "ci/app/spm_report/license.py").read_text("utf-8"),
        ).group(1)
        keys = sorted((DEAL / "out").glob("交客户_v*/key.pem"))
        if not keys:
            self.skipTest("没有交付文件夹")
        for k in keys:
            if k.parent.name < "交客户_v1.13":
                continue
            self.assertEqual(
                ml.pub_b64(ml.load_key(str(k))), app_pub, f"{k} 不是正式钥匙"
            )


if __name__ == "__main__":
    unittest.main()
