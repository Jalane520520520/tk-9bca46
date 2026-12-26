import sys
from unittest.mock import patch

from spm_report.config import Settings


class FakeConn:
    def __init__(self, driver, database):
        self.driver, self.database, self.closed = driver, database, False

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.description, self.rows = conn, [], []

    def execute(self, query, params=()):
        self.conn.driver.log.append((self.conn.database, query, params))
        answer = self.conn.driver.answers.get(
            (self.conn.database, query), self.conn.driver.answers.get(query)
        )
        if isinstance(answer, Exception):
            raise answer
        cols, self.rows = answer if answer is not None else ([], [])
        self.description = [(c,) for c in cols]
        return self

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchmany(self, size):
        rows, self.rows = self.rows[:size], self.rows[size:]
        return rows

    def close(self):
        pass


class FakePyodbc:
    def __init__(self, answers=None, drivers=(), connect_error=None):
        self.answers, self._drivers, self.connect_error = (
            answers or {},
            list(drivers),
            connect_error,
        )
        self.log, self.connects, self.conns = [], [], []

    def drivers(self):
        return list(self._drivers)

    def connect(self, text, autocommit=None, timeout=None):
        self.connects.append((text, autocommit, timeout))
        if self.connect_error:
            raise self.connect_error
        database = dict(p.split("=", 1) for p in text.split(";"))["DATABASE"]
        conn = FakeConn(self, database)
        self.conns.append(conn)
        return conn


def remote_settings(**kw):
    base = dict(
        server="10.0.0.5,1433",
        auth="sql",
        user="test-user",
        password="test-password",
        driver="Test Driver",
        mode="远端",
    )
    base.update(kw)
    return Settings(**base)


def use(fake):
    return patch.dict(sys.modules, {"pyodbc": fake})


def _braced(text, i):
    """The value in {...} that starts at text[i]; "}}" inside is one "}". Returns (value, next index)."""
    val = ""
    while not (text[i] == "}" and text[i + 1 : i + 2] != "}"):
        val += text[i]
        i += 2 if text[i] == "}" else 1
    return val, i + 1


def odbc_fields(text):
    """The ODBC reading of a connection string: {KEY: value}. The one reader the tests share."""
    out, i = {}, 0
    while i < len(text):
        j = text.index("=", i)
        key, i = text[i:j], j + 1
        if text[i : i + 1] == "{":
            val, i = _braced(text, i + 1)
        else:
            k = text.find(";", i)
            k = len(text) if k < 0 else k
            val, i = text[i:k], k
        out[key] = val
        i += 1
    return out
