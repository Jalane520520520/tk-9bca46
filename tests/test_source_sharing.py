"""What the two data sources share instead of each keeping a copy."""

import unittest

from spm_report.measurement_catalog import technique_names
from spm_report.sources.sql_errors import DbError, NotSpm, not_spm


class OneDbErrorConstructor(unittest.TestCase):
    def test_the_error_says_the_given_text_and_carries_what_the_driver_said(
        self,
    ):
        err = DbError.from_driver(
            Exception("Invalid object name 'COMPREG'."), "不是 Condmaster 库"
        )
        self.assertEqual(str(err), "不是 Condmaster 库")
        self.assertEqual((err.no_table, err.no_access), (True, False))

    def test_a_driver_error_that_says_nothing_about_the_database_marks_nothing(
        self,
    ):
        err = DbError.from_driver(Exception("timeout"), "连不上")
        self.assertEqual((err.no_table, err.no_access), (False, False))

    def test_the_two_marks_have_names(self):
        got = not_spm(Exception('Cannot open database "X" 4060'))
        self.assertEqual(got, NotSpm(no_table=False, no_access=True))


class OneTechniqueNames(unittest.TestCase):
    def test_each_assignment_gets_the_name_most_points_give_it(self):
        pairs = [
            (2, " 振动 "),
            (2, "振动"),
            (2, "别名"),
            (1, "冲击"),
            ("3", "包络"),
        ]
        self.assertEqual(
            technique_names(pairs), {1: "冲击", 2: "振动", 3: "包络"}
        )

    def test_no_rows_give_no_names(self):
        self.assertEqual(technique_names([]), {})
