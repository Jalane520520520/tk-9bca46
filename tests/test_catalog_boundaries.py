import unittest

from spm_report import decode
from spm_report import measurement_catalog as catalog
from tests.records import record

NO_REC = "无记录"
NOT_SUP = "不支持"
SHOCK_VALUES = {"RPM": 745, "HDm": 30, "HDc": 20}
SPEED_VALUES = {"RPM": 745, "位移Rms": 1.5, "速度Rms": 2.5, "加速度Rms": 7.5}


def val(label, supported, reason="", unit="u", **extra):
    return {
        "key": label,
        "label": label,
        "unit": unit,
        "supported": supported,
        "reason": reason,
        **extra,
    }


def grp(name, values, reason="", assignment=1, kind=None):
    g = {
        "assignment": assignment,
        "name": name,
        "values": values,
        "reason": reason,
    }
    if kind:
        g["kind"] = kind
    return g


class CategoryNames(unittest.TestCase):
    def test_english_names_from_the_site_are_recognised(self):
        self.assertEqual(
            catalog.category(1, "Acceleration 5000 Hz"), "振动加速度"
        )
        self.assertEqual(catalog.category(1, "Velocity 1000 Hz"), "振动速度")

    def test_chinese_names_with_extra_words_still_give_the_plain_name(self):
        self.assertEqual(catalog.category(1, "振动速度 1000Hz"), "振动速度")
        self.assertEqual(catalog.category(1, "振动加速度 5000Hz"), "振动加速度")
        self.assertEqual(catalog.category(1, "高清包络 2"), "高清包络")
        self.assertEqual(catalog.category(1, "冲击脉冲 标准"), "冲击脉冲")

    def test_value_names_decide_the_shock_and_envelope_groups(self):
        self.assertEqual(catalog.category(1, "HDm/HDc"), "冲击脉冲")
        self.assertEqual(catalog.category(1, "LR HR dBm dBc"), "冲击脉冲")
        self.assertEqual(catalog.category(1, "HDrp"), "高清包络")

    def test_unknown_name_is_kept_and_empty_name_is_numbered(self):
        self.assertEqual(catalog.category(1, "现场起的名字"), "现场起的名字")
        self.assertEqual(catalog.category(7, ""), "测量技术 7")


class KindOf(unittest.TestCase):
    def test_each_unverified_shock_pulse_item_alone_is_never_read(self):
        for name in ("LR", "HR", "dBm", "dBc", "lr", "hr", "DBM", "DBC", "dbm"):
            with self.subTest(name=name):
                self.assertIsNone(catalog.kind_of(name, decode.SHOCK))
                self.assertIsNone(catalog.kind_of(name))

    def test_name_alone_gives_the_group_when_there_is_no_record(self):
        self.assertEqual(catalog.kind_of("冲击脉冲"), 1)
        self.assertEqual(catalog.kind_of("振动速度"), 2)
        self.assertEqual(catalog.kind_of("振动加速度"), 3)
        self.assertEqual(catalog.kind_of("高清包络"), 4)
        self.assertEqual(catalog.kind_of("Velocity"), 2)
        self.assertEqual(catalog.kind_of("Acceleration"), 3)

    def test_the_record_family_wins_over_the_name(self):
        self.assertEqual(catalog.kind_of("现场起的名字", decode.SHOCK), 1)
        self.assertEqual(catalog.kind_of("现场起的名字", decode.ENVELOPE), 4)
        self.assertEqual(catalog.kind_of("现场起的名字", decode.VIBRATION), 2)
        self.assertEqual(
            catalog.kind_of("加速度 振动加速度", decode.VIBRATION), 3
        )


class ReadRecord(unittest.TestCase):
    def test_without_a_title_the_record_own_name_decides_the_group(self):
        raw = record(decode.VIBRATION, "振动加速度 5000Hz", SPEED_VALUES, 3)
        fields, values = catalog.read_record(raw)
        self.assertEqual(
            [f[1] for f in fields],
            [
                "位移 Rms（加速度）",
                "速度 RMS（加速度）",
                "加速度 Rms（加速度）",
                "峰值（加速度）",
                "峰峰值（加速度）",
            ],
        )
        self.assertEqual(
            values, {**SPEED_VALUES, "速度峰值": 0.0, "速度峰峰值": 0.0}
        )

    def test_velocity_name_gives_the_five_velocity_fields(self):
        raw = record(
            decode.VIBRATION,
            "振动速度 1000Hz",
            {"RPM": 745, "速度Rms": 2.5, "速度峰值": 4.0},
            2,
        )
        fields, values = catalog.read_record(raw)
        self.assertEqual(
            [f[1] for f in fields],
            ["位移 Rms", "速度 RMS", "加速度 Rms", "速度峰值", "速度峰峰值"],
        )
        self.assertEqual(
            (values["RPM"], values["速度Rms"], values["速度峰值"]),
            (745, 2.5, 4.0),
        )
        self.assertLessEqual(
            set(values),
            {
                "RPM",
                "位移Rms",
                "速度Rms",
                "加速度Rms",
                "速度峰值",
                "速度峰峰值",
            },
        )

    def test_unverified_shock_pulse_name_reads_nothing_even_when_the_record_decodes(
        self,
    ):
        raw = record(decode.SHOCK, "LR HR dBm dBc", SHOCK_VALUES, 1)
        self.assertEqual(decode.decode_symcache(raw)["RPM"], 745)
        self.assertEqual(catalog.read_record(raw, "LR HR dBm dBc"), ([], {}))
        self.assertEqual(catalog.read_record(raw), ([], {}))

    def test_unreadable_input_gives_nothing(self):
        self.assertEqual(
            catalog.read_record("not hex", "HDm/HDc"),
            ([("HDm", "HDm", "HDn"), ("HDc", "HDc", "HDn")], {}),
        )
        self.assertEqual(catalog.read_record(None), ([], {}))

    def test_a_stored_speed_of_zero_means_the_position_was_wrong_and_nothing_is_given(
        self,
    ):
        raw = record(
            decode.SHOCK, "HDm/HDc", {"RPM": 0, "HDm": 30, "HDc": 20}, 1
        )
        self.assertEqual(catalog.read_record(raw, "HDm/HDc")[1], {})


class BuildCatalog(unittest.TestCase):
    def rec(self, assignment, name, own_title=None):
        return {
            "assignment": assignment,
            "tech_name": name,
            "symcache": record(
                decode.SHOCK, own_title or name, SHOCK_VALUES, assignment
            ),
        }

    def test_configured_technique_without_a_name_has_an_empty_name(self):
        for tech in (
            {"assignment": 3},
            {"assignment": 3, "tech_name": None},
            {"assignment": 3, "tech_name": "  "},
        ):
            with self.subTest(tech=tech):
                groups = catalog.build_catalog([tech], [])
                self.assertEqual(
                    [(g["assignment"], g["name"]) for g in groups], [(3, "")]
                )

    def test_a_record_only_counts_for_the_technique_with_its_own_name(self):
        techs = [
            {"assignment": 1, "tech_name": "HDm/HDc"},
            {"assignment": 1, "tech_name": "LR HR dBm dBc"},
        ]
        groups = catalog.build_catalog(techs, [self.rec(1, "HDm/HDc")])
        self.assertEqual(
            [
                (v["label"], v["supported"], v["reason"])
                for v in groups[0]["values"]
            ],
            [("HDm", True, ""), ("HDc", True, "")],
        )
        self.assertEqual(
            [
                (v["label"], v["supported"], v["reason"])
                for v in groups[1]["values"]
            ],
            [
                ("LR", False, NO_REC),
                ("HR", False, NO_REC),
                ("dBm", False, NO_REC),
                ("dBc", False, NO_REC),
            ],
        )

    def test_a_record_with_no_technique_row_makes_its_own_group_under_its_own_name(
        self,
    ):
        groups = catalog.build_catalog([], [self.rec(9, "现场起的名字")])
        self.assertEqual(
            [(g["assignment"], g["name"], g["kind"]) for g in groups],
            [(9, "现场起的名字", 1)],
        )

    def test_a_record_without_any_name_is_called_measurement_technique_and_its_number(
        self,
    ):
        groups = catalog.build_catalog(
            [],
            [
                {
                    "assignment": 9,
                    "symcache": record(decode.SHOCK, "x", SHOCK_VALUES, 9),
                }
            ],
        )
        self.assertEqual(
            [(g["assignment"], g["name"]) for g in groups], [(9, "测量技术 9")]
        )

    def test_a_record_without_a_name_counts_for_every_technique_of_that_number(
        self,
    ):
        techs = [
            {"assignment": 1, "tech_name": "HDm/HDc"},
            {"assignment": 1, "tech_name": "冲击脉冲 2"},
        ]
        groups = catalog.build_catalog(
            techs,
            [
                {
                    "assignment": 1,
                    "symcache": record(decode.SHOCK, "x", SHOCK_VALUES, 1),
                }
            ],
        )
        self.assertEqual([g["name"] for g in groups], ["HDm/HDc", "冲击脉冲 2"])
        self.assertTrue(
            all(v["supported"] for g in groups for v in g["values"][:2])
        )

    def test_the_name_typed_in_the_technique_list_decides_what_is_read_not_the_name_inside_the_record(
        self,
    ):
        groups = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm"}],
            [self.rec(1, "HDm", own_title="LR HR dBm dBc")],
        )
        self.assertEqual(
            [(v["label"], v["supported"]) for v in groups[0]["values"]],
            [("HDm", True), ("HDc", True)],
        )

    def test_stored_elsewhere_counts_as_stored_but_not_readable(self):
        groups = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}],
            [{"assignment": 1, "tech_name": "HDm/HDc", "elsewhere": True}],
        )
        self.assertEqual(
            [(v["supported"], v["reason"]) for v in groups[0]["values"]],
            [(False, NOT_SUP), (False, NOT_SUP)],
        )

    def test_empty_group_explains_itself_and_a_group_with_ticks_does_not(self):
        nothing = catalog.build_catalog(
            [{"assignment": 5, "tech_name": "温度"}], []
        )[0]
        self.assertEqual((nothing["values"], nothing["reason"]), ([], NO_REC))
        unreadable = catalog.build_catalog(
            [{"assignment": 5, "tech_name": "温度"}],
            [{"assignment": 5, "tech_name": "温度", "symcache": "00"}],
        )[0]
        self.assertEqual(
            (unreadable["values"], unreadable["reason"]), ([], NOT_SUP)
        )
        ticks = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}], []
        )[0]
        self.assertEqual(ticks["reason"], "")

    def test_names_in_the_title_that_have_no_reading_are_listed_once_and_greyed_out(
        self,
    ):
        group = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "LR LR"}], []
        )[0]
        self.assertEqual(
            group["values"],
            [
                {
                    "key": "LR",
                    "label": "LR",
                    "unit": "",
                    "supported": False,
                    "reason": NO_REC,
                }
            ],
        )

    def test_acceleration_group_lists_its_two_peaks_under_plain_short_names(
        self,
    ):
        group = catalog.build_catalog(
            [{"assignment": 3, "tech_name": "振动加速度"}], []
        )[0]
        self.assertEqual(
            [v["short"] for v in group["values"][:3]],
            ["位移 Rms", "速度 RMS", "加速度 Rms"],
        )
        self.assertEqual(
            group["values"][3:],
            [
                {
                    "key": "速度峰值",
                    "label": "峰值（加速度）",
                    "short": "峰值",
                    "unit": "m/s²",
                    "supported": False,
                    "reason": NO_REC,
                },
                {
                    "key": "速度峰峰值",
                    "label": "峰峰值（加速度）",
                    "short": "峰峰值",
                    "unit": "m/s²",
                    "supported": False,
                    "reason": NO_REC,
                },
            ],
        )

    def test_velocity_group_short_names_are_the_labels(self):
        group = catalog.build_catalog(
            [{"assignment": 2, "tech_name": "振动速度"}], []
        )[0]
        self.assertEqual(
            [v["short"] for v in group["values"]],
            ["位移 Rms", "速度 RMS", "加速度 Rms", "速度峰值", "速度峰峰值"],
        )


class BytesHelper(unittest.TestCase):
    def test_bad_or_missing_input_is_empty_bytes(self):
        self.assertEqual(catalog.record_bytes("not hex"), b"")
        self.assertEqual(catalog.record_bytes(None), b"")
        self.assertEqual(catalog.record_bytes(""), b"")
        self.assertEqual(catalog.record_bytes("0a0B"), b"\x0a\x0b")
        self.assertEqual(catalog.record_bytes(bytearray(b"ab")), b"ab")


class DisplayGroups(unittest.TestCase):
    def merged(self, *values):
        groups = [
            grp("设置%d" % i, [v], assignment=i, kind=2)
            for i, v in enumerate(values)
        ]
        out = catalog.display_groups(groups)
        self.assertEqual([g["name"] for g in out], ["振动速度"])
        self.assertEqual(len(out[0]["values"]), 1)
        return out[0]["values"][0]

    def test_a_readable_value_beats_a_stored_but_unreadable_one_beats_nothing_stored(
        self,
    ):
        nothing, stored, readable = (
            val("A", False, NO_REC, unit="n"),
            val("A", False, NOT_SUP, unit="s"),
            val("A", True, "", unit="r"),
        )
        for order in (
            (nothing, stored),
            (stored, nothing),
            (nothing, readable),
            (readable, nothing),
            (stored, readable),
            (readable, stored),
            (nothing, stored, readable),
            (readable, stored, nothing),
        ):
            with self.subTest(order=[v["unit"] for v in order]):
                best = max(
                    order,
                    key=lambda v: (
                        2
                        if v["supported"]
                        else 1
                        if v["reason"] == NOT_SUP
                        else 0
                    ),
                )
                self.assertEqual(self.merged(*order)["unit"], best["unit"])

    def test_equal_quality_keeps_the_first_one(self):
        self.assertEqual(
            self.merged(
                val("A", True, unit="first"), val("A", True, unit="second")
            )["unit"],
            "first",
        )
        self.assertEqual(
            self.merged(
                val("A", False, NOT_SUP, unit="first"),
                val("A", False, NOT_SUP, unit="second"),
            )["unit"],
            "first",
        )
        self.assertEqual(
            self.merged(
                val("A", False, NO_REC, unit="first"),
                val("A", False, NO_REC, unit="second"),
            )["unit"],
            "first",
        )

    def test_same_label_twice_inside_one_setup_is_listed_once_with_the_better_one(
        self,
    ):
        out = catalog.display_groups(
            [
                grp(
                    "振动速度",
                    [
                        val("A", False, NO_REC, unit="n"),
                        val("A", True, unit="r"),
                    ],
                    kind=2,
                )
            ]
        )
        self.assertEqual(
            [(v["label"], v["unit"]) for v in out[0]["values"]], [("A", "r")]
        )

    def test_setups_of_one_category_are_one_group_with_their_names_listed(self):
        out = catalog.display_groups(
            [
                grp("Velocity 1000Hz", [val("A", True)], assignment=2),
                grp("振动速度 2", [val("B", True)], assignment=3),
            ]
        )
        self.assertEqual(len(out), 1)
        self.assertEqual(
            (out[0]["name"], out[0]["setups"]),
            ("振动速度", ["Velocity 1000Hz", "振动速度 2"]),
        )
        self.assertEqual([v["label"] for v in out[0]["values"]], ["A", "B"])

    def test_the_group_explains_itself_only_while_it_has_no_ticks(self):
        out = catalog.display_groups(
            [grp("温度", [], reason=NO_REC, assignment=4)]
        )
        self.assertEqual(
            (out[0]["name"], out[0]["values"], out[0]["reason"]),
            ("温度", [], NO_REC),
        )
        out = catalog.display_groups(
            [
                grp("温度", [], reason=NO_REC, assignment=4),
                grp("温度", [], reason=NOT_SUP, assignment=4),
            ]
        )
        self.assertEqual(out[0]["reason"], NOT_SUP)
        out = catalog.display_groups(
            [
                grp("温度", [], reason=NOT_SUP, assignment=4),
                grp("温度", [], reason=NO_REC, assignment=4),
            ]
        )
        self.assertEqual(out[0]["reason"], NOT_SUP)
        out = catalog.display_groups(
            [grp("温度", [val("A", True)], reason="", assignment=4)]
        )
        self.assertEqual(out[0]["reason"], "")

    def test_shock_pulse_group_always_lists_the_six_items_in_the_agreed_order(
        self,
    ):
        built = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}],
            [
                {
                    "assignment": 1,
                    "tech_name": "HDm/HDc",
                    "symcache": record(
                        decode.SHOCK, "HDm/HDc", SHOCK_VALUES, 1
                    ),
                }
            ],
        )
        group = catalog.display_groups(built)[0]
        self.assertEqual(group["name"], "冲击脉冲")
        self.assertEqual(
            [(v["label"], v["supported"]) for v in group["values"]],
            [
                ("HDm", True),
                ("HDc", True),
                ("LR", False),
                ("HR", False),
                ("dBm", False),
                ("dBc", False),
            ],
        )
        self.assertEqual(
            group["values"][2],
            {
                "key": "LR",
                "label": "LR",
                "unit": "",
                "supported": False,
                "reason": NO_REC,
            },
        )
        self.assertEqual(group["reason"], "")

    def test_missing_items_say_unsupported_when_a_shock_record_exists_but_cannot_be_read(
        self,
    ):
        built = catalog.build_catalog(
            [{"assignment": 1, "tech_name": "HDm/HDc"}],
            [{"assignment": 1, "tech_name": "HDm/HDc", "elsewhere": True}],
        )
        group = catalog.display_groups(built)[0]
        self.assertEqual(
            [(v["label"], v["reason"]) for v in group["values"]],
            [(ln, NOT_SUP) for ln in ("HDm", "HDc", "LR", "HR", "dBm", "dBc")],
        )
        self.assertEqual(
            group["values"][3],
            {
                "key": "HR",
                "label": "HR",
                "unit": "",
                "supported": False,
                "reason": NOT_SUP,
            },
        )

    def test_shock_group_with_no_ticks_still_shows_the_six_and_no_group_reason(
        self,
    ):
        group = catalog.display_groups(
            [grp("冲击脉冲", [], reason=NO_REC, kind=1)]
        )[0]
        self.assertEqual(len(group["values"]), 6)
        self.assertTrue(
            all(
                v["reason"] == NO_REC and not v["supported"]
                for v in group["values"]
            )
        )
        self.assertEqual(group["reason"], "")

    def test_kind_given_by_the_catalog_wins_over_the_name(self):
        out = catalog.display_groups(
            [grp("现场起的名字", [val("A", True)], kind=4)]
        )
        self.assertEqual(out[0]["name"], "高清包络")


if __name__ == "__main__":
    unittest.main()
