# 查：本程序出报告时不占着数据库的 1433，现场的监控软件照常连 1433 取数据；出完报告库里不留本程序的未结束事务
# 对照需求清单第 24 条的检查（做完是什么样）。单角色 H = 装了 SQL Server Express + 10/8 数据的 Windows
# 用法：python checks/第24条.py H|final      最后只打一行：第24条 ✓ / 第24条 ✗ 卡在：…
import faulthandler, datetime, http.cookiejar, json, os, re, socket, subprocess, sys, threading, time, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROLE = sys.argv[1]
APP = Path(os.environ.get("APP", "app")).resolve()
OUT = Path("out").resolve(); OUT.mkdir(exist_ok=True)
PW = "Ci#Admin2026"
READER, READER_PW = "spm_reader", "Spm#Read2026"
LOCAL = r".\SQLEXPRESS"
PORT = 8793
ERRS = []   # 客户在各种出错时看到的话（第 12 项）
SQLS = []   # 程序执行过的每条 SQL（第 10 项）


def rec(item, ok, note):
    """ok: True 过 / False 没过 / None 没验到"""
    f = OUT / f"res_{ROLE}.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else []
    d.append([item, ok, note]); f.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    print(("✓" if ok else "✗" if ok is False else "?"), item, note, flush=True)


def guard(item):
    def deco(fn):
        try:
            fn()
        except Exception as e:
            rec(item, False, f"检查脚本出错：{type(e).__name__}: {str(e)[:160]}")
    return deco


def words(b):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", b.decode("utf-8", "replace"), flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def start_app():
    os.chdir(APP); sys.path.insert(0, str(APP))
    for f in ("users.json", ".installed", "settings.ini"):
        (APP / f).unlink(missing_ok=True)
    from spm_report import auth, web
    import spm_report.license as lic
    lic.check = lambda *a, **k: (True, "（第 20 条检查：证书归第 16 条管，这里跳过）")
    from spm_report.sources import sql as sqlmod
    orig = sqlmod.SqlSource._run

    def spy(self, database, name, params=()):
        SQLS.append(self.queries.get(name, ""))
        return orig(self, database, name, params)
    sqlmod.SqlSource._run = spy
    httpd = web.serve("sql", PORT, open_browser=False)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    auth.set_password("admin", PW)
    return web, sqlmod


class Client:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        st, b = self.call("/login", {"user": "admin", "password": PW})
        self.login = (st, words(b)[:80])

    def call(self, path, form=None, timeout=90):
        faulthandler.dump_traceback_later(timeout - 5, file=open(OUT / "卡住时各线程在干什么.txt", "a"), exit=False)  # 万一卡住，留下证据
        try:
            return self._call(path, form, timeout)
        finally:
            faulthandler.cancel_dump_traceback_later()

    def _call(self, path, form=None, timeout=90):
        body = urllib.parse.urlencode(form, doseq=True).encode() if form is not None else None
        try:
            r = self.op.open(urllib.request.Request(f"http://127.0.0.1:{PORT}" + path, data=body), timeout=timeout)
            return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test(self, mode, host, port="", auth="sql", user=READER, pw=READER_PW):
        t0 = time.time()
        s, b = self.call("/db/test", {"mode": mode, "host": host, "port": port, "auth": auth, "user": user, "password": pw})
        t = words(b)
        return t, time.time() - t0

    def save(self, mode, host, port=""):
        s, b = self.call("/db/save", {"mode": mode, "host": host, "port": port, "auth": "sql", "user": READER, "password": ""})
        return words(b)

    def report(self, machines=("YM-7001", "YM-7001A", "PG-7006")):
        form = {"db": "BONM", "machine": list(machines), "item": ["HDm", "HDc", "速度 RMS", "HDrp"], "period": "latest", "decimals": "2"}
        t0 = time.time()
        s, b = self.call("/generate", form)
        m = re.search(r"download\?f=([^'\"<>]+)", b.decode("utf-8", "replace"))
        if not m:
            return s, words(b), None, time.time() - t0
        s2, d = self.call("/download?f=" + m.group(1))
        return s, words(b), d, time.time() - t0


def docx_text(data, name):
    p = OUT / name; p.write_bytes(data)
    return zipfile.ZipFile(p).read("word/document.xml").decode("utf-8")


def same_as_csv(web, sqlmod):
    from spm_report.render_report import table_rows
    from spm_report.sources.csvdump import CsvSource
    csvs, sqls = CsvSource(), sqlmod.SqlSource(web.STATE["settings"])
    diff, total, five = 0, 0, []
    for m in csvs.list_machines("BONM"):
        if m.no not in ("YM-7001", "YM-7001A", "PG-7006"):
            continue
        a = table_rows(csvs.readings("BONM", m), ["HDm", "HDc", "速度 RMS", "HDrp"], 2, False, None)
        sm = [x for x in sqls.list_machines("BONM") if x.no == m.no][0]
        c = table_rows(sqls.readings("BONM", sm), ["HDm", "HDc", "速度 RMS", "HDrp"], 2, False, None)
        diff += sum(1 for x, y in zip(a, c) if x != y) + abs(len(a) - len(c)); total += len(a)
        five += c[:2]
    return diff, total, five[:5]


def ps(cmd, t=240):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=t)



def pyodbc_conn(user=True):
    import pyodbc
    from spm_report.sources.sql import _pick_driver
    drv = _pick_driver(pyodbc)
    extra = ";TrustServerCertificate=yes" if "18" in drv else ""
    auth = f"UID={READER};PWD={READER_PW}" if user else "Trusted_Connection=yes"
    return pyodbc.connect(f"DRIVER={{{drv}}};SERVER=127.0.0.1,1433;DATABASE=BONM;{auth}{extra}", timeout=10, autocommit=True)


def H():
    web, sqlmod = start_app()
    c = Client()
    me = os.getpid()
    c.test("远端", "127.0.0.1", "1433"); c.save("远端", "127.0.0.1", "1433")

    mon = {"ok": 0, "bad": 0, "err": ""}   # 模拟现场的监控软件：一直连 1433 取数
    stop = threading.Event()

    def monitor():
        while not stop.is_set():
            try:
                k = pyodbc_conn(); n = k.execute("select count(*) from sys.tables").fetchone()[0]; k.close()
                mon["ok" if n > 0 else "bad"] += 1
            except Exception as e:
                mon["bad"] += 1; mon["err"] = str(e)[:100]
            time.sleep(0.3)
    th = threading.Thread(target=monitor, daemon=True); th.start()

    @guard(1)
    def _():
        s, msg, d, sec = c.report()
        stop.set(); th.join(5)
        after = []
        for _i in range(5):
            try:
                k = pyodbc_conn(); after.append(k.execute("select count(*) from sys.tables").fetchone()[0] > 0); k.close()
            except Exception as e:
                after.append(False); mon["err"] = str(e)[:100]
        listen = ps("Get-NetTCPConnection -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess | ConvertTo-Json -Compress").stdout
        rows = json.loads(listen or "[]"); rows = rows if isinstance(rows, list) else [rows]
        on1433 = sorted({r["OwningProcess"] for r in rows if r["LocalPort"] == 1433})
        names = {p: ps(f"(Get-Process -Id {p}).ProcessName").stdout.strip() for p in on1433}
        ours = sorted({r["LocalPort"] for r in rows if r["OwningProcess"] == me})
        k = pyodbc_conn(False)
        sess = k.execute("select s.session_id, (select count(*) from sys.dm_tran_session_transactions t where t.session_id=s.session_id) "
                         "from sys.dm_exec_sessions s where s.program_name like 'SPM%'").fetchall()
        k.close()
        open_tx = sum(1 for _sid, n in sess if n)
        (OUT / "监听端口和会话.txt").write_text(f"监听 1433 的进程：{names}\n本程序（进程 {me}）监听的端口：{ours}\n库里本程序的会话（会话号, 未结束事务数）：{[tuple(x) for x in sess]}\n监控软件导出中取数：成功 {mon['ok']} 次，失败 {mon['bad']} 次 {mon['err']}\n导出后取数：{after}\n", "utf-8")
        a = bool(d) and 1433 not in ours and all("sqlservr" in n.lower() for n in names.values()) and bool(names)
        b = mon["bad"] == 0 and mon["ok"] >= 3 and all(after)
        cc = open_tx == 0
        rec(1, a and b and cc, f"①监听 1433 的是 {list(names.values())}，本程序只监听 {ours}：{'对' if a else '不对'}；②监控软件在导出中取数成功 {mon['ok']} 次、失败 {mon['bad']} 次，导出后 {sum(after)}/5 次成功：{'对' if b else '不对'} {mon['err']}；③导出后库里本程序留下 {len(sess)} 个会话、{open_tx} 个未结束事务（要 0 个）：{'对' if cc else '不对'}")


def final():
    W = Path(os.environ.get("W", "W")).resolve(); got = []
    for f in (W / "resH").rglob("res_H.json"):
        got += json.loads(f.read_text("utf-8"))
    ok = [g for g in got if g[0] == 1]
    (OUT / "第24条_结果表.md").write_text("| # | 结果 | 实际 |\n|---|---|---|\n" + "\n".join(f"| {g[0]} | {'✓' if g[1] else '✗'} | {g[2]} |" for g in got), "utf-8")
    if ok and all(g[1] for g in ok):
        print("第24条 ✓")
    else:
        print(f"第24条 ✗ 卡在：{(ok[0][2] if ok else '没有跑到')[:200]}")


globals()[ROLE]()
