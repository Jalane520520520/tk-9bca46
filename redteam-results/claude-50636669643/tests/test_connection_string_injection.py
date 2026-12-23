"""DATABASE= and SERVER= are not braced like UID/PWD: a database name with ; adds keys to the ODBC string."""
from spm_report.config import Settings
from spm_report.sources.sql import connection_string


def test_database_name_cannot_add_odbc_keys():
    s = Settings(server="srv", auth="sql", user="u", password="p")
    cs = connection_string(s, "x;SERVER=evil.example", "ODBC Driver 18 for SQL Server")
    assert cs.count("SERVER=") == 1, cs
