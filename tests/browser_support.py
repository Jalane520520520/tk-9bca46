"""The browser the page checks open (ticket 52).

Windows: Microsoft Edge, the client's app window is Edge WebView2, and Windows already
has it. Elsewhere: Google Chrome. SPM_BROWSER names another installed channel.
"""

import os
import sys


def browser_channel(platform=None, env=None):
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    named = env.get("SPM_BROWSER", "").strip()
    if named:
        return named
    return "msedge" if platform == "win32" else "chrome"
