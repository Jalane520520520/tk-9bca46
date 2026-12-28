import os
import unittest
from unittest import mock

from tests import real_database
from tests.real_database import (
    FORCE,
    RECORD_SQL,
    ChosenDatabase,
    FactoryDatabase,
    LocalCopy,
    Unreachable,
)

FIRST = ("1", "2024-07-23 11:12:23")
SECOND = ("105", "2025-03-21 10:15:21")
MISSING = ("1", "1999-01-01 00:00:00")


class FactoryDatabaseRecords(unittest.TestCase):
    def test_one_parameterised_query_per_key(self):
        answers = {
            (1, FIRST[1]): [{"symcache": b"\x08\x70"}],
            (105, SECOND[1]): [{"symcache": b"\xab\xcd"}],
            (1, MISSING[1]): [],
        }
        asked = []

        def query(database, sql, params):
            asked.append((database, sql, params))
            return answers[params]

        factory = FactoryDatabase()
        with mock.patch.object(factory, "query", side_effect=query):
            got = factory.records("SITEDB", [FIRST, SECOND, MISSING])

        self.assertEqual(got, {FIRST: "0870", SECOND: "ABCD"})
        self.assertEqual(
            asked,
            [("SITEDB", RECORD_SQL, params) for params in answers],
        )


class ChosenDatabaseRecords(unittest.TestCase):
    def setUp(self):
        said = mock.patch.object(real_database, "say")
        said.start()
        self.addCleanup(said.stop)

    def test_unreachable_factory_falls_back_to_the_local_copy(self):
        chosen = ChosenDatabase()
        with (
            mock.patch.dict(os.environ, {FORCE: ""}),
            mock.patch.object(
                FactoryDatabase, "query", side_effect=Unreachable("down")
            ),
        ):
            got = chosen.records("SITEDB", [FIRST, MISSING])
        self.assertIsInstance(chosen.source, LocalCopy)
        self.assertEqual(set(got), {FIRST})

    def test_forced_local_never_asks_the_factory(self):
        chosen = ChosenDatabase()
        with (
            mock.patch.dict(os.environ, {FORCE: "local"}),
            mock.patch.object(
                FactoryDatabase, "query", side_effect=AssertionError("asked")
            ),
        ):
            got = chosen.records("SITEDB", [SECOND])
        self.assertIsInstance(chosen.source, LocalCopy)
        self.assertEqual(set(got), {SECOND})

    def test_reachable_factory_is_kept_for_later_calls(self):
        chosen = ChosenDatabase()
        with (
            mock.patch.dict(os.environ, {FORCE: ""}),
            mock.patch.object(
                FactoryDatabase, "query", return_value=[{"symcache": b"\x01"}]
            ) as query,
        ):
            first = chosen.records("SITEDB", [FIRST])
            second = chosen.records("SITEDB", [SECOND])
        self.assertIsInstance(chosen.source, FactoryDatabase)
        self.assertEqual((first, second), ({FIRST: "01"}, {SECOND: "01"}))
        self.assertEqual(query.call_count, 2)


if __name__ == "__main__":
    unittest.main()
