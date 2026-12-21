from spm_report.sources.sql import Settings, connection_string
import inspect


def _s():
    kw = {k: "x" for k in inspect.signature(Settings).parameters}
    return Settings(**{**kw, "server": "10.0.0.5", "auth": "sql", "user": "u", "password": "p"})


def test_odbc18_connection_string_validates_the_server_certificate():
    cs = connection_string(_s(), "db", "ODBC Driver 18 for SQL Server")
    assert "TrustServerCertificate=yes" not in cs, cs


def test_odbc17_connection_string_forces_encryption():
    cs = connection_string(_s(), "db", "ODBC Driver 17 for SQL Server")
    assert "Encrypt=yes" in cs, cs
