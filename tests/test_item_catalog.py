"""The Item catalog: one table of Items, asked by the tick list, the Alarm-value boxes and the Reports."""

import unittest

from spm_report import measurement_catalog as catalog

# The table the Reports and the Alarm-value boxes printed before ticket 70, copied as it was.
ALARM_ITEMS_BEFORE = [
    ("HDm", "HDn"),
    ("HDc", "HDn"),
    ("位移 Rms", "µm"),
    ("速度 RMS", "mm/sec"),
    ("加速度 Rms", "m/s²"),
    ("速度峰值", "mm/sec"),
    ("速度峰峰值", "mm/sec"),
    ("HDrp", "dB"),
]


class OneItemTable(unittest.TestCase):
    def test_the_items_that_take_alarm_values_are_the_eight_of_the_reports(
        self,
    ):
        self.assertEqual(
            [(i.label, i.unit) for i in catalog.alarm_items()],
            ALARM_ITEMS_BEFORE,
        )

    def test_an_item_gives_its_unit_and_measuring_technique(self):
        hdm = catalog.item("HDm")
        self.assertEqual(
            (hdm.unit, hdm.technique, hdm.can_have_alarm_values),
            ("HDn", "冲击脉冲", True),
        )
        rms = catalog.item("速度 RMS")
        self.assertEqual(
            (rms.unit, rms.technique, rms.can_have_alarm_values),
            ("mm/sec", "振动速度", True),
        )
        hdrp = catalog.item("HDrp")
        self.assertEqual(
            (hdrp.unit, hdrp.technique, hdrp.can_have_alarm_values),
            ("dB", "高清包络", True),
        )

    def test_an_acceleration_item_can_be_ticked_but_takes_no_alarm_value(self):
        acc = catalog.item("速度 RMS（加速度）")
        self.assertEqual(
            (acc.unit, acc.technique, acc.can_have_alarm_values),
            ("mm/sec", "振动加速度", False),
        )

    def test_an_unknown_label_is_no_item(self):
        self.assertIsNone(catalog.item("轴承温度"))

    def test_the_default_ticks_are_items_that_take_alarm_values(self):
        self.assertEqual(
            catalog.DEFAULT_ITEMS, ("HDm", "HDc", "速度 RMS", "HDrp")
        )
        for label in catalog.DEFAULT_ITEMS:
            self.assertTrue(catalog.item(label).can_have_alarm_values, label)


def _value(label, unit, supported=True):
    return {
        "key": label,
        "label": label,
        "unit": unit,
        "supported": supported,
        "reason": "" if supported else catalog.NEED_SAMPLE,
    }


class TwoSetups:
    """A Source whose Database has two Assignments of 振动速度 in different units."""

    def measurement_catalog(self, db):
        return [
            {
                "kind": 2,
                "assignment": 2,
                "name": "a",
                "reason": "",
                "values": [
                    _value("速度 RMS", "mm/sec"),
                    _value("位移 Rms", "µm", supported=False),
                ],
            },
            {
                "kind": 2,
                "assignment": 3,
                "name": "b",
                "reason": "",
                "values": [_value("速度 RMS", "in/s"), _value("HDrp", "dB")],
            },
        ]


class TickList(unittest.TestCase):
    def test_a_source_that_reads_its_catalog_is_taken_as_it_is(self):
        self.assertEqual(
            catalog.catalog_for(TwoSetups(), "db1"),
            TwoSetups().measurement_catalog("db1"),
        )

    def test_a_source_that_only_names_its_techniques_gets_their_items(self):
        class Old:
            def techniques(self, db):
                return {2: "振动速度"}

        got = catalog.catalog_for(Old(), "d")
        self.assertEqual([g["name"] for g in got], ["振动速度"])
        self.assertIn("速度 RMS", [v["label"] for v in got[0]["values"]])

    def test_a_source_that_says_nothing_or_fails_gives_no_items(self):
        class Boom:
            def techniques(self, db):
                raise RuntimeError("x")

        self.assertEqual(catalog.catalog_for(object(), "d"), [])
        self.assertEqual(catalog.catalog_for(Boom(), "d"), [])

    def test_no_database_asks_the_source_nothing(self):
        class Strict:
            def techniques(self, db):
                raise AssertionError("must not be asked")

        self.assertEqual(catalog.catalog_for(Strict(), ""), [])

    def test_only_readable_items_can_be_ticked_and_the_first_unit_wins(self):
        self.assertEqual(
            catalog.tickable_items(TwoSetups(), "db1"),
            [("速度 RMS", "mm/sec"), ("HDrp", "dB")],
        )


if __name__ == "__main__":
    unittest.main()
