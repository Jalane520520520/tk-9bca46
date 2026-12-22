"""手持仪器（或手输）的 dBm、dBc：存在 MEASRES.dBm_dBc，dBc * 256 + dBm，空是 NULL。
真实样本只有一条：1804 = dBm 12、dBc 7（工厂机上手输后，安装的软件读出 12、7）。
负数、低字节 ≥ 128 没见过，不读。"""

import unittest

from spm_report import decode


class UnpackTest(unittest.TestCase):
    def test_the_one_real_sample(self):
        self.assertEqual(decode.unpack_dbm_dbc(1804), {"dBm": 12, "dBc": 7})

    def test_only_values_whose_storage_is_known_are_read(self):
        self.assertEqual(decode.unpack_dbm_dbc(0), {"dBm": 0, "dBc": 0})
        self.assertEqual(
            decode.unpack_dbm_dbc(127 * 256 + 127), {"dBm": 127, "dBc": 127}
        )
        for packed in (None, -1, -1804, 7 * 256 + 128, 7 * 256 + 255, 32768):
            self.assertEqual(decode.unpack_dbm_dbc(packed), {}, packed)


if __name__ == "__main__":
    unittest.main()
