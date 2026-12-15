"""Shared fakes for tests that need a data source without a database.

`Src` is the in-memory source the web tests already use; it is re-exported
here so new tests do not copy it. Two machines in `db1`, one in `db2`, and the
reading item is "速度 RMS".
"""

from tests.test_web_boundaries import Src, vel  # noqa: F401
