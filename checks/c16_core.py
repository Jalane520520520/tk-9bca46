# 第 16 条检查共用的常量和小函数（第16条.py 和 c16_stage_a.py 从这里取）；第16条.py 才是入口
import http.cookiejar, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROLE = sys.argv[1]


W = Path(os.environ.get("W", "W")).resolve()


OUT = Path("out").resolve(); OUT.mkdir(exist_ok=True)





APP, DIST, VEND = W / "app", W / "app_dist", W / "vendor"


TOOL, KEY, LEDGER = VEND / "发证工具.exe", VEND / "key.pem", W / "发出的证书"


REPO, RUN = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_RUN_ID", "")


CODE_RE = r"([0-9A-F]{4}(?:-[0-9A-F]{4}){3})"


MSG = {
    "no": "没有安装证书。请把这串机器码发给供应商：",
    "bad": "安装证书无效：证书被改过，请联系供应商",
    "other": "这张证书不是这台电脑的，请联系供应商",
    "expired": "安装证书已过期（到期日 ",
}


ERR_TEXTS = []  # 每种出错各一份，给第 18 项


PHASE = {}


def rec(item, ok, note):
    """ok: True 过 / False 没过 / None 没验到"""
    f = OUT / f"res_{ROLE[0]}.json"
    d = json.loads(f.read_text("utf-8")) if f.exists() else []
    d.append([item, ok, note]); f.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    print(("✓" if ok else "✗" if ok is False else "?"), item, note, flush=True)


def step(item):
    def deco(fn):
        try:
            fn()
        except Exception as e:  # 一项崩了不拖垮别的项
            rec(item, False, f"检查脚本出错：{type(e).__name__}: {str(e)[:150]}")
    return deco


def run_exe(folder, exercise=False, wait=30):
    exe = Path(folder) / "SPMReport.exe"; log = Path(folder) / "_run.txt"
    env = {**os.environ, "SPM_NO_GUI": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    opened, report = False, 0
    with open(log, "wb") as f:
        p = subprocess.Popen([str(exe), "--no-browser", "--source", "csv"], cwd=str(folder), stdout=f, stderr=subprocess.STDOUT, env=env)
        t0 = time.time()
        while time.time() - t0 < wait and p.poll() is None:
            try:
                if urllib.request.urlopen("http://127.0.0.1:8765/login", timeout=2).status == 200:
                    opened = True; break
            except Exception:
                time.sleep(1)
        if opened and exercise:
            try:
                report = export_report(log)
            except Exception as e:
                print("导出报告出错", e)
        if p.poll() is None:
            p.kill()
        p.wait()
    text = log.read_text("utf-8", errors="replace")
    if not opened:
        ERR_TEXTS.append((p.returncode, text))
    return dict(open=opened, code=p.returncode, text=text, report=report)


def export_report(log):
    pw = re.search(r"初始密码 ([A-Za-z0-9_-]+)", Path(log).read_text("utf-8", errors="replace")).group(1)
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = "http://127.0.0.1:8765"

    def call(path, form=None):
        body = urllib.parse.urlencode(form, doseq=True).encode() if form is not None else None
        try:
            r = op.open(urllib.request.Request(base + path, data=body)); return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    call("/login", {"user": "admin", "password": pw})
    s, b = call("/generate", {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm", "HDc", "速度 RMS", "HDrp"], "period": "latest", "decimals": "2"})
    m = re.search(r"download\?f=([^'\"<>]+)", b.decode("utf-8", "replace"))
    if not m:
        print("没有下载链接：", s, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", b.decode("utf-8", "replace"), flags=re.S)))[-300:])
        print("程序日志：", Path(log).read_text("utf-8", errors="replace")[-400:])
        return 0
    s, d = call("/download?f=" + m.group(1))
    return len(d) if s == 200 else 0


def vend(*args, key=None):
    log = OUT / f"vend_{time.time_ns()}.json"
    subprocess.run([str(TOOL), "--cli", *args, "--key", str(key or KEY), "--ledger", str(LEDGER), "--log", str(log)], timeout=180)
    return json.loads(log.read_text("utf-8"))


def wait_art(name, dest, timeout=720):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = subprocess.run(["gh", "api", f"repos/{REPO}/actions/runs/{RUN}/artifacts", "--jq", ".artifacts[].name"], capture_output=True, text=True)
        if name in r.stdout.split():
            subprocess.run(["gh", "run", "download", RUN, "-R", REPO, "-n", name, "-D", str(dest)], check=True)
            return True
        time.sleep(8)
    return False


def shot(name):
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(OUT / name)
    except Exception as e:
        print("截图失败", e)


def block_outbound(*exes):
    for e in exes:
        subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", f"name=block_{Path(e).stem}", "dir=out", "action=block", f"program={e}"], capture_output=True)


def has(text, key, extra=""):
    return MSG[key] in text and extra in text and "Traceback" not in text


def machine_code_of(text):
    m = re.search(MSG["no"] + CODE_RE, text) or re.search(r"机器码[：:]\s*" + CODE_RE, text)
    return m.group(1) if m else None


def raw_click(x, y):
    """用系统鼠标事件点（不依赖窗口抢到前台：云机上没有人坐在桌面前）"""
    import ctypes, ctypes.wintypes
    u = ctypes.windll.user32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    pt = ctypes.wintypes.POINT(); u.GetCursorPos(ctypes.byref(pt))
    print(f"点击 ({int(x)},{int(y)})，鼠标原来在 ({pt.x},{pt.y})，屏幕 {u.GetSystemMetrics(0)}x{u.GetSystemMetrics(1)}", flush=True)
    u.SetCursorPos(int(x), int(y)); time.sleep(0.2)
    u.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.1); u.mouse_event(0x0004, 0, 0, 0, 0)


def clear_oobe():
    """GitHub 的 Win11 云机桌面上盖着「Choose privacy settings」开机向导，会挡住窗口：把它关掉（客户的电脑没有这个）"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-Process | Where-Object { $_.ProcessName -match 'CloudExperienceHost|oobe|WWAHost' } | ForEach-Object { $_.ProcessName; Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }"],
                       capture_output=True, text=True)
    print("关掉开机向导进程：", r.stdout.strip().replace("\n", ","), flush=True)
    time.sleep(2)


def gui_run(exe, title_part, shot_name, click=None, expect=None):
    """像客户那样双击：开一个有窗口的进程，截图，（可选）点按钮。返回 (窗口有没有出来, 点完后剪贴板)"""
    from pywinauto import Desktop
    clear_oobe()
    try:
        import ctypes
        ctypes.windll.user32.keybd_event(0x1B, 0, 0, 0); ctypes.windll.user32.keybd_event(0x1B, 0, 2, 0)  # Esc：收起开始菜单
    except Exception:
        pass
    p = subprocess.Popen([str(exe)], cwd=str(Path(exe).parent), creationflags=0x10)  # 新控制台，当成双击
    try:
        win = None
        for _ in range(30):
            time.sleep(1)
            try:
                w = Desktop(backend="win32").window(title_re=f".*{title_part}.*")
                if w.exists():
                    win = w; break
            except Exception:
                pass
        shot(shot_name)
        clip = None
        if win and click:
            def read_clip():
                return subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", "Get-Clipboard"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
            subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"], capture_output=True)
            try:
                import ctypes
                btn = win.child_window(title=click, class_name="Button").wrapper_object()
                ctypes.windll.user32.SendMessageW(btn.handle, 0x00F5, 0, 0)  # BM_CLICK：直接发「按下」消息，不要求窗口在最前
                time.sleep(1); clip = read_clip()
            except Exception:
                clip = ""
            if not (expect and expect in (clip or "")):  # Tk 的按钮 pywinauto 认不出来：在按钮那一排按位置点
                r = win.rectangle(); print('窗口矩形', r, flush=True); w, h = r.right - r.left, r.bottom - r.top
                for dy in (34, 28, 40, 22, 46):
                    for dx in (-52, -40, -64, -28):
                        raw_click(r.left + w // 2 + dx, r.top + h - dy); time.sleep(0.6); clip = read_clip()
                        if expect and expect in clip:
                            break
                    if expect and expect in clip:
                        break
        return bool(win), clip
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)


def copytree(a, b):
    if Path(b).exists():
        shutil.rmtree(b)
    shutil.copytree(a, b)


def set_date(dt):
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Service w32time -Force -ErrorAction SilentlyContinue; Set-Date '{dt:%Y-%m-%d %H:%M:%S}'"], capture_output=True)


# ───────────────────────── 阶段 ─────────────────────────
def os_name():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "$o=Get-CimInstance Win32_OperatingSystem; \"$($o.Caption) $($o.OSArchitecture) $($o.Version)\""],
                       capture_output=True, text=True)
    return r.stdout.strip()
