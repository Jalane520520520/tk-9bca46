import os
import sys

NO_CHROME = (
    "没有浏览器（Windows 用 Edge，其他用 Chrome），Playwright 打不开：{}"
)


def browser_channel(platform=None, env=None):
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    named = env.get("SPM_BROWSER", "").strip()
    if named:
        return named
    return "msedge" if platform == "win32" else "chrome"
