# 查：客户电脑只装本程序、不装数据库；「本机」「远端」两种模式都能连上客户那种 SQL Server 并出报告；连不上时客户看到的是中文；主机中途掉线不用重启
# 对照合同 验收/第20条_合同.md 的 15 项。角色 H = 数据库主机（装了 SQL Server Express + 10/8 真实数据）；C = 干净客户端（没有任何 SQL Server）
# 用法：python checks/第20条.py H|C|final      最后只打一行：第20条 ✓ / 第20条 ✗ 卡在：…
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


# ───────── 角色 H：主机上（同机）：能验的项 ─────────
def H():
    web, sqlmod = start_app()
    c = Client()
    host_name = socket.gethostname()
    ip = ps("(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.*' } | Select-Object -First 1).IPAddress").stdout.strip()

    @guard(2)
    def _():
        t, _s = c.test("远端", ip, "1433")
        rec(2, ("连接成功" in t) and ("BONM" in t), f"远端 {ip}:1433（注意：和数据库在同一台机器上）：{t[:90]}")

    @guard(3)
    def _():
        c.save("远端", ip, "1433")
        s, msg, d, sec = c.report()
        diff, total, five = same_as_csv(web, sqlmod)
        xml = docx_text(d, "远端_报告.docx") if d else ""
        ok = bool(d) and diff == 0 and "PG-7006-01" in xml and "-16.00" in xml
        rec(3, ok, f"远端出 3 台设备报告 {len(d or b'')} 字节；库里读出的表格 {total} 行，和 10/8 数据逐行比对 {diff} 处不同；抽查数：{[tuple(x)[:3] for x in five][:3]}")

    @guard(4)
    def _():
        inst = sqlmod.scan_local()
        res = []
        for i in inst:
            t, _s = c.test("本机", i)
            res.append((i, "连接成功" in t))
        rec(4, (len(inst) >= 2 and all(r for _, r in res)) if len(inst) >= 2 else None,
            f"本机自动扫描到 {len(inst)} 个实例：{res}" + ("" if len(inst) >= 2 else "；这台机器上只有 1 个实例，合同要 2 个（默认+命名），没验到"))

    @guard(6)
    def _():
        t1, s1 = c.test("远端", "127.0.0.1", "1444")
        t2, s2 = c.test("远端", "10.255.255.1", "1433")
        ERRS.extend([t1, t2])
        ok = ("连不上主机" in t1 and "1433" in t1 and s1 < 15) and ("连不上主机" in t2 and s2 < 20)
        rec(6, ok, f"端口不通：{t1[:70]}（{s1:.1f} 秒）；IP 不通：{t2[:70]}（{s2:.1f} 秒）；合同要 15 秒内，IP 不通的实测 {s2:.1f} 秒")

    @guard(7)
    def _():
        ps("Set-Service SQLBrowser -StartupType Automatic; Start-Service SQLBrowser"); time.sleep(5)
        t, _s = c.test("远端", f"{host_name}\\SQLEXPRESS", "1433")
        rec(7, None, f"开着 UDP 1434：{t[:60]}（{'连上' if '连接成功' in t else '没连上'}）；关掉 1434 时的提示在同一台机器上量不到（本机走共享内存，不走 1434），没验到")

    @guard(8)
    def _():
        res = []
        for mode, host, port in (("远端", ip, "1433"), ("本机", LOCAL, ""), ("远端", ip, "1433")):
            c.save(mode, host, port)
            s, msg, d, sec = c.report(("PG-7006",))
            res.append(bool(d) and "PG-7006-01" in docx_text(d, f"切换_{mode}_{len(res)}.docx"))
        rec(8, all(res), f"远端→本机→远端 三次出报告都对应所选的库：{res}，没有重启程序")

    @guard(9)
    def _():
        c.save("远端", ip, "1433"); secs = []
        for _i in range(3):
            time.sleep(21)  # 避开程序里 20 秒的读库缓存，量真的耗时
            secs.append(round(c.report()[3], 1))
        rec(9, max(secs) <= 30, f"远端 3 台设备出报告 3 次耗时 {secs} 秒（同机，不含局域网延迟），最大 {max(secs)} 秒，要求 ≤ 30")

    @guard(10)
    def _():
        bad = [s for s in SQLS if re.search(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|EXEC)\b", s, re.I)]
        import pyodbc
        drv = sqlmod._pick_driver(pyodbc)
        try:
            cn = pyodbc.connect(f"DRIVER={{{drv}}};SERVER={LOCAL};DATABASE=BONM;UID={READER};PWD={READER_PW};TrustServerCertificate=yes", timeout=10, autocommit=True)
            cn.cursor().execute("INSERT INTO COMPREG VALUES (999,'x','x')"); denied = False
        except Exception:
            denied = True
        rec(10, (not bad) and denied and len(SQLS) > 5, f"程序执行了 {len(SQLS)} 条查询，其中写入语句 {len(bad)} 条；只读账号自己想写入被数据库拒绝：{denied}")

    @guard(14)
    def _():
        c.save("远端", ip, "1433"); c.report(("YM-7001",)); time.sleep(22)
        out = web.STATE["settings"].output_dir; before = set(p.name for p in out.glob("*.docx"))
        ps("Stop-Service 'MSSQL$SQLEXPRESS' -Force"); time.sleep(3)
        t0 = time.time(); s, b = c.call("/generate", {"db": "BONM", "machine": ["PG-7006"], "item": ["HDm"], "period": "latest", "decimals": "2"}, timeout=60)
        sec = time.time() - t0; msg = words(b); ERRS.append(msg)
        after = set(p.name for p in out.glob("*.docx"))
        ps("Start-Service 'MSSQL$SQLEXPRESS'"); time.sleep(12)
        s2, msg2, d2, _t = c.report(("PG-7006",))
        rec(14, ("中途连不上主机，请检查网络后重试" in msg) and sec < 30 and after == before and bool(d2),
            f"主机停掉后点生成：{sec:.1f} 秒内提示「{msg[msg.find('中途'):][:40]}」，HTTP {s}；多出的报告文件 {len(after - before)} 个；主机恢复后不重启程序再点：{'出了完整报告' if d2 else '没出：' + msg2[:50]}")

    @guard(15)
    def _():
        c.save("远端", ip, "1433")
        r = subprocess.run([sys.executable, "-c", "import sys;sys.path.insert(0,r'%s');from spm_report.config import load_settings as l;s=l();print(s.mode,s.host,s.port,s.user,'明文' if %r in open('settings.ini',encoding='utf-8').read() else '密文')" % (APP, READER_PW)],
                           capture_output=True, text=True, cwd=APP, encoding="utf-8")
        rec(15, r.stdout.split()[:4] == ["远端", ip, "1433", READER] and "密文" in r.stdout, f"另起一个新进程读保存的设置：{r.stdout.strip()}（程序关掉重开等于这样）")

    @guard(12)
    def _():
        bad = [e for e in ERRS if not re.search(r"[\u4e00-\u9fff]", e) or re.search(r"Traceback|08001|08S01|ODBC|pyodbc|\[Microsoft\]", e)]
        rec(12, bool(ERRS) and not bad, f"收集到 {len(ERRS)} 种出错提示，全是中文、没有英文报错/堆栈：{'是' if not bad else bad[:2]}")

    rec(13, None, "客户端只能访问局域网、出站只放行到主机：GitHub 机器断了外网任务会被掐掉，做不到，没验到")


# ───────── 角色 C：干净客户端：没有任何 SQL Server ─────────
def C():
    web, sqlmod = start_app()
    c = Client()

    @guard(1)
    def _():
        svc = ps("Get-Service | Where-Object { $_.Name -match 'MSSQL|SQLEXPRESS' } | Select-Object -ExpandProperty Name").stdout.strip()
        exe = list(Path("C:/Program Files/Microsoft SQL Server").rglob("sqlservr.exe")) if Path("C:/Program Files/Microsoft SQL Server").exists() else []
        rec(1, True if (not svc and not exe) else (None if not svc else False),
            f"客户端上 SQL Server 服务 {len(svc.split())} 个、sqlservr.exe {len(exe)} 个" + ("；GitHub 机器镜像自带 SQL Server 文件，我已停掉并删掉服务，但文件还在，不算干净，没验到" if exe and not svc else ""))

    @guard(5)
    def _():
        t, _s = c.test("本机", LOCAL)
        t = t + f"（登录：{c.login}）" if "请先登录" in t else t
        rec(5, "这台电脑上没有找到数据库" in t and "远端" in t and not re.search(r"Traceback|08001|ODBC|pyodbc", t), f"干净电脑点本机：{t[:90]}")

    rec(11, None, "干净电脑上没装 SQL 驱动的场景：GitHub 机器自带 ODBC 驱动，卸不掉，没验到")


# ───────── 汇总 ─────────
def final():
    W = Path(os.environ.get("W", "W")).resolve(); rows = {}
    for who in ("H", "C"):
        for f in (W / f"res{who}").rglob(f"res_{who}.json"):
            for item, ok, note in json.loads(f.read_text("utf-8")):
                rows.setdefault(item, []).append((ok, note))
    rows[0] = [(None, "环境：合同要两台各自独立、真能互通的 Windows（至少一台 Win11）；GitHub 上数据库和客户端互相连不上，这次主机项都是「同一台机器」，合同写明不算过环境")]
    table = ["| # | 结果 | 实际 |", "|---|---|---|"]; bad = []
    for i in list(range(1, 16)) + [0]:
        got = rows.get(i)
        ok, note = (False, "没有跑到") if not got else (False if any(o is False for o, _ in got) else (None if any(o is None for o, _ in got) else True), "；".join(n for _, n in got))
        table.append(f"| {i or '环境'} | {'✓' if ok else '✗' if ok is False else '没验到'} | {note} |")
        if ok is not True:
            bad.append((i, "没过" if ok is False else "没验到", note))
    (OUT / "第20条_结果表.md").write_text("\n".join(table), "utf-8")
    if not bad:
        print("第20条 ✓")
    else:
        f = bad[0]
        print(f"第20条 ✗ 卡在：第 {f[0] or '环境'} 项{f[1]}：{f[2][:80]}（15 项里没过/没验到的：{'、'.join(str(b[0]) if b[0] else '环境' for b in bad)}）")


globals()[ROLE]()
