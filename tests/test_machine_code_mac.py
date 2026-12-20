"""Mac 开发机的机器码不能跟着网卡地址变（10-31：私有 Wi-Fi 地址让开发证书三天换了 3 次码，11 个测试一直红）。"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import pc_identity as identity


@unittest.skipUnless(sys.platform == "darwin", "只管 Mac")
class MacMachineCodeTest(unittest.TestCase):
    def test_code_ignores_network_address(self):
        codes = set()
        for node in (0x52349ACC03BC, 0x62A8C4119CF1):
            with mock.patch("uuid.getnode", return_value=node):
                codes.add(identity.raw_machine_id())
        self.assertEqual(len(codes), 1)

    def test_uses_hardware_uuid(self):
        self.assertRegex(
            identity.raw_machine_id(),
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        )


if __name__ == "__main__":
    unittest.main()
