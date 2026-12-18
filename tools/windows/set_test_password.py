r"""在测试 Windows 机上把 admin 设成统一测试密码（值在 Galaxy .env 的 SPM_TEST_ADMIN_PW）。
先把 spm_report 拷到 C:\spm_1128\src；不带 --set 只列账号；带 --set 先备份三份账号文件再改，逐份核对。
用法：python set_test_password.py <密码> [--set]   只用于测试机，绝不用于客户电脑。"""

import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, r"C:\spm_1128\src")
from spm_report import auth

paths = [
    Path(os.environ["LOCALAPPDATA"]) / "Programs" / "SPMReport" / "users.json"
] + [
    Path(os.environ[k]) / "SPMReport" / "accounts.dat"
    for k in ("ProgramData", "LOCALAPPDATA")
    if os.environ.get(k)
]
ok = []
for p in paths:
    if not p.exists():
        print(p, "MISSING")
        continue
    d = auth._open(p)
    if d is None:
        print(p, "CANNOT_OPEN")
        continue
    print(p, "users=", {n: u.get("role") for n, u in d["users"].items()})
    ok.append(p)
if len(sys.argv) > 2 and sys.argv[2] == "--set":
    pw = sys.argv[1]
    bk = (
        Path(os.environ["LOCALAPPDATA"])
        / "SPMReport-backups"
        / ("before_pwreset_" + time.strftime("%Y%m%d_%H%M%S"))
    )
    bk.mkdir(parents=True)
    for i, p in enumerate(ok):
        shutil.copy2(p, bk / f"{i}_{p.name}")
        auth.set_password("admin", pw, role="admin", path=p)
        print(p, "verify_new=", auth.verify("admin", pw, path=p))
    print("backup=", bk)
