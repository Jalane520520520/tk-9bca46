# 查：现场电脑没有证书打不开；有「这台电脑专用」的证书才能开；拷到别的电脑打不开；注销后原电脑也打不开；到期打不开；全程中文提示
# 对照合同 验收/第16条_合同.md 的 19 项。在 GitHub 两台各自独立的干净 Windows（A、B）上跑，最后只打一行：第16条 ✓ / 第16条 ✗ 卡在：…
# 用法：python checks/第16条.py A1|A2|A3|B1|B2|B3|final      （每个阶段写 out/res_*.json，final 合并）
import json, os, shutil
from c16_core import APP, DIST, OUT, ROLE, W, block_outbound, copytree, machine_code_of, os_name, rec, run_exe, step, vend, wait_art
from c16_stage_a import A1, A2, A3  # noqa: F401  (started by name below)


def B1():
    rec(0, None, ("B：无影 " if os.environ.get("WUYING") else "B：") + os_name())
    copytree(DIST, APP); block_outbound(APP / "SPMReport.exe")
    r = run_exe(APP); code = machine_code_of(r["text"]) or ""
    (OUT / "B-code").mkdir(exist_ok=True); (OUT / "B-code" / "code.txt").write_text(code, "utf-8")
    (OUT / "bcode.txt").write_text(code, "utf-8")


def B2():
    bcode = (OUT / "bcode.txt").read_text("utf-8")
    d = W / "A-package"
    ok = wait_art("A-package", d)
    res = {"open": False, "code": None, "text": "等不到 A 的包", "bcode": bcode}
    if ok:
        appA = W / "appA"
        shutil.rmtree(appA, ignore_errors=True); shutil.unpack_archive(str(d / "app.zip"), str(appA))
        for name in ("license_state.json", "last_seen.json"):
            (appA / name).unlink(missing_ok=True)
        block_outbound(appA / "SPMReport.exe")
        r = run_exe(appA); res = {**r, "bcode": bcode}
    (OUT / "B-result").mkdir(exist_ok=True); (OUT / "B-result" / "result.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")


def B3():
    bcode = (OUT / "bcode.txt").read_text("utf-8")

    @step(12)
    def _():
        if not wait_art("A-revoked", W / "A-revoked"):
            return rec(12, False, "等不到 A 跑完")
        v = vend("issue", "--customer", "SPM客户（新电脑）", "--machine", bcode, "--out", str(W / "发出的证书"))
        shutil.copy(v["path"], APP / "license.lic")
        r = run_exe(APP, exercise=True)
        rec(12, r["open"], f"给 B 发新证书：B {'正常打开' if r['open'] else '打不开'}；{r['text'].strip()[:90]}")


def final():
    rows = {}
    for who in ("A", "B"):
        d = W / f"res{who}"
        for f in d.rglob(f"res_{who}.json"):
            for item, ok, note in json.loads(f.read_text("utf-8")):
                rows.setdefault(item, []).append((ok, note))
    seen = "；".join(n for _, n in rows.get(0, [])) or "没记到系统"
    a_win11 = "Windows 11" in seen
    b_wuying = "无影" in seen
    rows[0] = [(True if (a_win11 and b_wuying) else None,
                f"老板 10-26 定的环境 = 一台 Win11 + 无影。实际：{seen}"
                + ("" if a_win11 else "；A 不是 Win11") + ("" if b_wuying else "；B 还不是无影"))]
    table = ["| # | 结果 | 实际 |", "|---|---|---|"]
    bad = []
    for i in list(range(1, 20)) + [0]:
        got = rows.get(i)
        if not got:
            ok, note = False, "没有跑到（没有这一项的结果）"
        else:
            ok = False if any(o is False for o, _ in got) else (None if any(o is None for o, _ in got) else True)
            note = "；".join(n for _, n in got)
        table.append(f"| {i if i else '环境'} | {'✓' if ok else '✗' if ok is False else '没验到'} | {note} |")
        if ok is not True:
            bad.append((i, '没过' if ok is False else '没验到', note))
    (OUT / "第16条_结果表.md").write_text("\n".join(table), "utf-8")
    if not bad:
        print("第16条 ✓")
    else:
        first = bad[0]
        nums = "、".join(str(b[0]) if b[0] else "环境" for b in bad)
        print(f"第16条 ✗ 卡在：第 {first[0] if first[0] else '环境'} 项{first[1]}：{first[2][:90]}（19 项里没过/没验到的：{nums}）")


globals()[ROLE]()
