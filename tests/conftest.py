"""Every test run says which Database it read (ticket 34)."""

from tests import real_database


def pytest_terminal_summary(terminalreporter):
    for line in real_database.SAID:
        terminalreporter.write_line(line)
