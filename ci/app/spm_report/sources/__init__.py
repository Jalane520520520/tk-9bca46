from __future__ import annotations

from spm_report.config import Settings
from spm_report.sources.sql_errors import DbError as DbError


def make_source(settings: Settings, kind: str = ""):
    kind = (kind or settings.source).lower()
    if kind == "none":
        return NoDatabase()
    if kind == "mock":
        from spm_report.sources.mock import MockSource

        return MockSource()
    if kind == "csv":
        from spm_report.sources.csvdump import CsvSource

        return CsvSource()
    if kind == "sql":
        from spm_report.sources.sql import SqlSource

        return SqlSource(settings)
    raise ValueError(f"未知的数据源类型：{kind}（应为 none、sql、csv 或 mock）")


def check_connection(settings: Settings):
    """The database names found by connecting with these settings; RuntimeError says why not."""
    from spm_report.sources import sql

    return sql.test_connection(settings)


def scan_local():
    """The SQL Server instances installed on this computer."""
    from spm_report.sources import sql

    return sql.scan_local()


class NoDatabase:
    is_mock = False
    not_connected = True

    def list_databases(self):
        return []

    def list_machines(self, database):
        return []

    def readings(self, database, machine):
        return []

    def measurement_catalog(self, database):
        return []

    def close(self):
        pass
