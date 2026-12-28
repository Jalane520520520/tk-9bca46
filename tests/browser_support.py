import os
import sys


def browser_channel(platform=None, env=None):
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    named = env.get("SPM_BROWSER", "").strip()
    if named:
        return named
    return "msedge" if platform == "win32" else "chrome"
