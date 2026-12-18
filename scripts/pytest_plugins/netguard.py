"""TEST-ONLY plugin (load with -p netguard). Not part of the app.

Refuses every non-loopback socket connection and makes pyodbc.connect fail, so a
test run can never reach the factory server or any database.
"""

import socket

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0", ""}


def _check(address):
    if isinstance(address, tuple) and address and address[0] not in LOCAL:
        raise OSError(f"netguard: blocked connection to {address[0]}")


def connect(self, address):
    _check(address)
    return _real_connect(self, address)


def connect_ex(self, address):
    _check(address)
    return _real_connect_ex(self, address)


socket.socket.connect = connect
socket.socket.connect_ex = connect_ex

try:
    import pyodbc

    def _blocked(*a, **k):
        raise pyodbc.Error("netguard", "pyodbc.connect blocked during checks")

    pyodbc.connect = _blocked
except ImportError:
    pass
