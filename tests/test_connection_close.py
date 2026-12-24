"""12-15 抚顺现场：换数据库时预览还没做完，连接在读数途中被关，整个程序闪退（0xc0000005）。"""

import threading
import unittest
from typing import ClassVar

from spm_report.config import Settings
from spm_report.sources.sql import SqlSource


class SlowConnection:
    description: ClassVar[list] = [("name",)]

    def __init__(self):
        self.reading, self.go_on = threading.Event(), threading.Event()
        self.closed = self.closed_while_reading = False

    def cursor(self):
        return Cursor(self)

    def close(self):
        self.closed = True
        self.closed_while_reading |= self.reading.is_set()


class Cursor:
    def __init__(self, conn):
        self.conn, self.description = conn, conn.description

    def execute(self, sql, params):
        pass

    def fetchall(self):
        self.conn.reading.set()
        self.conn.go_on.wait(5)
        self.conn.reading.clear()
        return [("FSTG",)]

    def close(self):
        pass


class CloseWhileReadingTest(unittest.TestCase):
    def test_close_waits_for_the_running_read(self):
        source = SqlSource(Settings(), {"databases": "SELECT name FROM d"})
        conn = source._conns["master"] = SlowConnection()
        rows = []
        reader = threading.Thread(
            target=lambda: rows.extend(source._run("master", "databases"))
        )
        reader.start()
        self.assertTrue(conn.reading.wait(5))
        closer = threading.Thread(target=source.close)
        closer.start()
        closer.join(0.2)
        conn.go_on.set()
        reader.join(5)
        closer.join(5)
        self.assertFalse(conn.closed_while_reading)
        self.assertEqual(rows, [{"name": "FSTG"}])
        self.assertTrue(conn.closed)
        self.assertEqual(source._conns, {})


if __name__ == "__main__":
    unittest.main()
