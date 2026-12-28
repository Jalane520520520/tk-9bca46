import datetime
import os
import unittest
from unittest import mock

from tests import real_database
from tests.real_database import (
    FORCE,
    ChosenDatabase,
    FactoryDatabase,
    LocalCopy,
    Unreachable,
    record_sql,
)

FIRST = ("1", "2024-07-23 11:12:23")
SECOND = ("105", "2025-03-21 10:15:21")
MISSING = ("1", "1999-01-01 00:00:00")


def stored(key, symcache=b"\x01"):
    point, measured_at = key
    return {
        "point": int(point),
        "measured_at": datetime.datetime.fromisoformat(measured_at),
        "symcache": symcache,
    }


class FactoryDatabaseRecords(unittest.TestCase):
    def test_one_parameterised_query_for_every_key(self):
        rows = [
            stored(FIRST, b"\x08\x70"),
            stored(SECOND, b"\xab\xcd"),
            stored((SECOND[0], FIRST[1]), b"\xff"),
        ]
        factory = FactoryDatabase()
        with mock.patch.object(factory, "query", return_value=rows) as query:
            got = factory.records("SITEDB", [FIRST, SECOND, MISSING])

        self.assertEqual(got, {FIRST: "0870", SECOND: "ABCD"})
        query.assert_called_once_with(
            "SITEDB",
            record_sql(2, 3),
            (1, 105, MISSING[1], FIRST[1], SECOND[1]),
        )

    def test_the_query_has_one_placeholder_per_parameter(self):
        self.assertEqual(record_sql(2, 3).count("?"), 5)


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
                FactoryDatabase,
                "query",
                side_effect=[[stored(FIRST)], [stored(SECOND)]],
            ) as query,
        ):
            first = chosen.records("SITEDB", [FIRST])
            second = chosen.records("SITEDB", [SECOND])
        self.assertIsInstance(chosen.source, FactoryDatabase)
        self.assertEqual((first, second), ({FIRST: "01"}, {SECOND: "01"}))
        self.assertEqual(query.call_count, 2)


if __name__ == "__main__":
    unittest.main()
