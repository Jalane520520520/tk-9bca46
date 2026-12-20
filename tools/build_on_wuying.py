"""Build SPMReport.exe + 发证工具.exe ON 无影 from source (10-28). Only ~600 KB of source crosses the border;
dependencies come from the Aliyun PyPI mirror inside China (10-28: 11.5 MB in 4 s). Never send the 60 MB build from the Mac
(10-28: Mac->Gitee 20 KB/s, a 60 MB push died at 58 min).
    .venv/bin/python Project/deal_0929_SPM客户/tools/build_on_wuying.py [--testkey] [--build-only [--no-runtimes]]
--build-only uses a fresh workspace and isolated venv; never installs, launches, cleans or publishes.
Build success in this mode is NOT installation/upgrade or runtime verification.
Default = release (v1.11 review: forgetting a flag must never ship a test-key exe): keep the fixed release key, build SPMReport_安装.exe with Inno Setup, install + upgrade it on 无影, then clear old versions and leave only this package on the desktop.
Prints the build log tail and out/build_result.json from 无影; exit 0 only if both exes exist.
"""

import argparse
import base64
import hashlib
import json
import sys
import time
import uuid
import zipfile
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]
AIS = DEAL.parents[1]
sys.path.insert(0, str(AIS / "Project" / "Funnel-Deal" / "tools"))


def remote():
    import wuying_ca

    return wuying_ca


SRC = AIS / ".tmp" / "spm_src.zip"


def pack():
    with zipfile.ZipFile(SRC, "w", zipfile.ZIP_DEFLATED) as z:  # noqa: PLR1702
        for top in ("app", "checks", "installer"):
            for f in (DEAL / "ci" / top).rglob("*"):
                if (
                    f.is_file()
                    and "__pycache__" not in f.parts
                    and f.suffix != ".pyc"
                ):
                    z.write(f, f.relative_to(DEAL / "ci"))
        z.write(DEAL / "ci" / "patch_key.py", "patch_key.py")
        for name in (
            "build_wuying.ps1",
            "spm_clean.ps1",
            "spm_clean.bat",
            "spm_publish.ps1",
        ):
            z.write(DEAL / "tools" / "windows" / name, "win_test/" + name)
    return SRC.stat().st_size, hashlib.sha256(SRC.read_bytes()).hexdigest()[:16]


def ps(cmd, timeout=900):
    w = remote()
    return w.server(
        f"{w.SSH} {w.q('powershell -NoProfile -Command ' + chr(34) + cmd + chr(34))}",
        timeout,
    )


def result(work_root=r"C:\spm\W"):
    """Read this workspace's result as raw bytes (the SSH console is GBK)."""
    code, out = ps(
        f"[Convert]::ToBase64String([IO.File]::ReadAllBytes('{work_root}\\out\\build_result.json'))",
        120,
    )
    if code:
        return None
    try:
        data = json.loads(
            base64.b64decode(out.strip().splitlines()[-1]).decode("utf-8-sig")
        )
        return data if isinstance(data, dict) else None
    except (ValueError, IndexError):
        return None


def publish():
    code, out = ps(
        "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\spm\\W\\win_test\\spm_publish.ps1",
        600,
    )
    print(out)
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    keys = parser.add_mutually_exclusive_group()
    keys.add_argument(
        "--testkey", action="store_true", help="仅生成测试钥匙版本"
    )
    keys.add_argument(
        "--release",
        action="store_true",
        help="正式公钥版本（默认；兼容旧入口）",
    )
    parser.add_argument(
        "--build-only",
        action="store_true",
        help="独立目录，只构建不安装、不启动、不发布",
    )
    parser.add_argument(
        "--no-runtimes",
        action="store_true",
        help="测试版安装包：不带离线运行时（缺 WebView2/.NET 就停），只能配 --build-only",
    )
    args = parser.parse_args(argv)
    if args.no_runtimes and not args.build_only:
        parser.error("--no-runtimes 只能和 --build-only 一起用")
    release = not args.testkey
    t = time.time()
    global SRC
    if args.build_only:
        SRC = AIS / ".tmp" / ("spm_src_" + uuid.uuid4().hex + ".zip")
    size, rid = pack()
    work_root = (
        (r"C:\spm_build_" + uuid.uuid4().hex)
        if args.build_only
        else r"C:\spm\W"
    )
    archive = work_root + ".zip" if args.build_only else "C:/spm_src.zip"
    print(f"source zip {size} bytes, run id {rid}, workspace {work_root}")
    w = remote()
    if w.put_big(str(SRC), archive):
        return 1
    if args.build_only:
        unpack = (
            f"if (Test-Path '{work_root}') {{ 'workspace already exists'; exit 1 }}; "
            f"New-Item -ItemType Directory -ErrorAction Stop '{work_root}' | Out-Null; "
            f"tar.exe -xf '{archive}' -C '{work_root}'; "
            f"if ($LASTEXITCODE) {{ exit 1 }}; (Get-ChildItem '{work_root}' -Recurse -File).Count"
        )
    else:
        unpack = (
            "Remove-Item -Recurse -Force C:\\spm -ErrorAction SilentlyContinue; "
            "if (Test-Path C:\\spm) { 'C:\\spm still there'; exit 1 }; "
            "New-Item -ItemType Directory -Force C:\\spm\\W | Out-Null; tar.exe -xf C:\\spm_src.zip -C C:\\spm\\W; "
            "if ($LASTEXITCODE) { exit 1 }; (Get-ChildItem C:\\spm\\W -Recurse -File).Count"
        )
    code, out = ps(unpack)
    print("unpacked files:", out.strip())
    if code:
        print("工作目录创建或解压失败，不打包")
        return 1
    w.ensure_awake()
    log = work_root + r"\build.log" if args.build_only else r"C:\spm\build.log"
    flags = (
        (" -Release" if release else "")
        + (" -BuildOnly" if args.build_only else "")
        + (" -NoRuntimes" if args.no_runtimes else "")
    )
    code, out = ps(
        f"powershell -NoProfile -ExecutionPolicy Bypass -File {work_root}\\win_test\\build_wuying.ps1 "
        f"-RunId {rid} -WorkRoot {work_root}{flags} *> {log}; Get-Content {log} -Tail 20",
        1500,
    )
    print(out)
    print(f"build call exit {code}")
    for _ in range(60):
        r = result(work_root)
        if isinstance(r, dict) and r.get("run_id") == rid:
            break
        time.sleep(10)
    else:
        print(f"10 分钟没等到这次的结果（run id {rid}）")
        return 1
    print(f"total {int(time.time() - t)} s")
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if r.get("run_id") != rid:
        print(f"结果是旧的（run id {r.get('run_id')}，这次是 {rid}）")
        return 1
    if r.get("ok") is not True:
        print(f"打包失败在：{r.get('step')}")
        return 1
    if args.build_only:
        required = (
            ("build_only", "spmreport_exe", "tool_exe")
            + (("release", "installer") if release else ())
            + (("no_runtimes",) if args.no_runtimes else ())
        )
        if not all(r.get(k) is True for k in required):
            print("只构建结果缺失或不属于安全模式")
            return 1
        print("只构建完成；未安装、未启动、未验证升级、未发布。")
        return 0
    if "证书" not in r.get("no_license_msg", ""):
        print("不放证书启动时没有出现证书提示")
        return 1
    if release and not all(
        r.get(k) is True
        for k in ("release", "installer", "install_ok", "upgrade_keeps_users")
    ):
        print(
            "正式版没做完：要 release / installer / install_ok / upgrade_keeps_users 都是 true"
        )
        return 1
    if not all(r.get(k) is True for k in ("spmreport_exe", "tool_exe")):
        return 1
    return publish() if release else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
