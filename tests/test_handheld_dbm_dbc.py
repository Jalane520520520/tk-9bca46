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
