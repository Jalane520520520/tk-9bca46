import http.cookiejar
import json
import os
import re
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
HOST_IP = sys.argv[2]
OUT = Path(sys.argv[3]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
for f in ("users.json", ".installed", "settings.ini"):
    p = ROOT / f
    if p.exists():
        p.unlink()

from spm_report import auth, web, web_state  # noqa: E402

PORT = 8791
httpd = web.serve("sql", PORT, open_browser=False)
pw = None
data = json.load(open(ROOT / "users.json", encoding="utf-8"))
threading.Thread(target=httpd.serve_forever, daemon=True).start()

jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
BASE = f"http://127.0.0.1:{PORT}"


def call(path, form=None):
    body = (
        urllib.parse.urlencode(form, doseq=True).encode()
        if form is not None
        else None
    )
    try:
        r = op.open(urllib.request.Request(BASE + path, data=body))
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def text(b):
    t = re.sub(
        r"<script.*?</script>|<style.*?</style>",
        " ",
        b.decode("utf-8", "replace"),
        flags=re.S,
    )
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def say(title, status, body, want=None):  # noqa: PLR0913
    t = text(body)
    ok = (
        ""
        if want is None
        else ("  ✔ 符合" if want in t else f"  ✘ 没有出现「{want}」")
    )
    print(f"\n### {title}\nHTTP {status}{ok}\n{t[:420]}")
    return want is None or want in t


ADMIN_PW = sys.argv[4]
auth.set_password("admin", ADMIN_PW)
s, b = call("/login", {"user": "admin", "password": ADMIN_PW})
say("管理员登录", s, b)
results = []


def db_test(title, mode, host, port, auth_kind, user, password, want):  # noqa: PLR0913
    s, b = call(
        "/db/test",
        {
            "mode": mode,
            "host": host,
            "port": port,
            "auth": auth_kind,
            "user": user,
            "password": password,
        },
    )
    results.append((title, say(title, s, b, want)))


LOCAL = r".\SQLEXPRESS"
RW = "Spm#Read2026"
db_test(
    "本机·SQL 验证·错账号",
    "本机",
    LOCAL,
    "",
    "sql",
    "no_such_user",
    RW,
    "账号或密码不对",
)
db_test(
    "本机·SQL 验证·错密码",
    "本机",
    LOCAL,
    "",
    "sql",
    "spm_reader",
    "wrong-pass",
    "账号或密码不对",
)
db_test(
    "远端·SQL 验证·错账号",
    "远端",
    HOST_IP,
    "1433",
    "sql",
    "no_such_user",
    RW,
    "账号或密码不对",
)
db_test(
    "远端·SQL 验证·错密码",
    "远端",
    HOST_IP,
    "1433",
    "sql",
    "spm_reader",
    "wrong-pass",
    "账号或密码不对",
)
db_test(
    "远端·端口不通（1444）",
    "远端",
    HOST_IP,
    "1444",
    "sql",
    "spm_reader",
    RW,
    "连不上服务器",
)
db_test(
    "本机·SQL 验证·对的", "本机", LOCAL, "", "sql", "spm_reader", RW, "连接成功"
)
db_test("本机·Windows 验证", "本机", LOCAL, "", "windows", "", "", "连接成功")
db_test(
    "远端·SQL 验证·对的（主机 IP + 1433）",
    "远端",
    HOST_IP,
    "1433",
    "sql",
    "spm_reader",
    RW,
    "连接成功",
)


def export(tag, mode, host, port):  # noqa: PLR0913
    db_test(
        f"{tag}：测试连接",
        mode,
        host,
        port,
        "sql",
        "spm_reader",
        RW,
        "连接成功",
    )
    s, b = call(
        "/db/save",
        {
            "mode": mode,
            "host": host,
            "port": port,
            "auth": "sql",
            "user": "spm_reader",
            "password": "",
        },
    )
    results.append((f"{tag}：保存", say(f"{tag}：保存", s, b, "已保存")))
    ini = (ROOT / "settings.ini").read_text(encoding="utf-8")
    plain = RW in ini
    print(
        f"\n### {tag}：settings.ini 里密码是不是明文：{'是（不合格）' if plain else '否（只有密文）'}"
    )
    results.append((f"{tag}：密码不是明文", not plain))
    s, b = call("/")
    say(f"{tag}：主页（设备列表）", s, b, "YM-7001")
    form = {
        "db": "BONM",
        "machine": ["YM-7001", "YM-7001A", "PG-7006"],
        "item": ["HDm", "HDc", "速度 RMS", "HDrp"],
        "period": "latest",
        "decimals": "2",
    }
    s, b = call("/generate", form)
    m = re.search(r"download\?f=([^'\"<>]+)", b.decode("utf-8", "replace"))
    say(f"{tag}：生成报告", s, b, "已生成")
    if m:
        name = urllib.parse.unquote(m.group(1))
        s, d = call("/download?f=" + m.group(1))
        (OUT / f"{tag}_{name}").write_bytes(d)
        print(f"保存到 {OUT / (tag + '_' + name)}（{len(d)} 字节，HTTP {s}）")
    results.append((f"{tag}：出了报告文件", bool(m)))


export("本机", "本机", LOCAL, "")
export("远端", "远端", HOST_IP, "1433")

from spm_report.render_report import table_rows  # noqa: E402
from spm_report.sources.csvdump import CsvSource  # noqa: E402
from spm_report.sources.sql import SqlSource  # noqa: E402

csvs, sqls = CsvSource(), SqlSource(web_state.STATE["settings"])
same = 0
total = 0
for m in csvs.list_machines("BONM"):
    if m.no not in ("YM-7001", "YM-7001A", "PG-7006"):
        continue
    a = table_rows(
        csvs.readings("BONM", m),
        ["HDm", "HDc", "速度 RMS", "HDrp"],
        2,
        False,
        None,
    )
    sm = [x for x in sqls.list_machines("BONM") if x.no == m.no][0]
    c = table_rows(
        sqls.readings("BONM", sm),
        ["HDm", "HDc", "速度 RMS", "HDrp"],
        2,
        False,
        None,
    )
    total += 1
    same += a == c
    print(
        f"\n### 对照 {m.no}：CSV {len(a)} 行 / 库 {len(c)} 行 / 逐行一样：{a == c}"
    )
    if m.no == "YM-7001":
        print("抽 5 行（库里读出来的）：")
        for row in c[:5]:
            print("  ", row)
results.append(
    (
        f"库里读出的表格行和 10/8 导出数据逐行一样 {same}/{total} 台",
        same == total and total == 3,
    )
)

print("\n==== 汇总 ====")
for t, ok in results:
    print(("通过  " if ok else "不通过  ") + t)
print("全部通过" if all(ok for _, ok in results) else "有不通过的")
httpd.shutdown()
