# 第 16 条检查的 A 机阶段 A1、A2、A3（第16条.py 按阶段名调用）；共用的常量和小函数在 c16_core.py
import datetime, json, re, shutil, subprocess, time
from c16_core import APP, DIST, ERR_TEXTS, MSG, OUT, PHASE, TOOL, W, block_outbound, copytree, gui_run, has, machine_code_of, os_name, rec, run_exe, set_date, step, vend, wait_art


def A1():
    rec(0, None, "A：" + os_name())
    copytree(DIST, APP)
    block_outbound(APP / "SPMReport.exe", TOOL)
    st = {}

    @step(1)
    def _():
        r = run_exe(APP); st["code"] = machine_code_of(r["text"])
        txt = (APP / "机器码.txt").read_text("utf-8-sig") if (APP / "机器码.txt").exists() else ""
        ok = (not r["open"]) and r["code"] not in (0, None) and st["code"] and has(r["text"], "no") and st["code"] in txt and MSG["no"] in txt
        rec(1, bool(ok), f"退出码 {r['code']}；机器码 {st['code']}；机器码.txt 内容{'一致' if txt and MSG['no'] in txt else '不对：' + txt[:40]}；程序说：{r['text'].strip()[:120]}")

    @step(2)
    def _():
        c = [st.get("code")] + [machine_code_of(run_exe(APP)["text"]) for _ in range(2)]
        rec(2, None, f"同一进程重启 3 次机器码：{c}（{'一样' if len(set(c)) == 1 and c[0] else '不一样'}）；真正重启电脑、换网口在 GitHub 上做不到，没验到")

    @step(4)
    def _():
        exe = APP / "SPMReport.exe"
        okw, clip = gui_run(exe, "安装证书", "窗口_没有证书.png", click="复制", expect=st.get("code"))
        rec(4, bool(okw and clip and st.get("code") and st["code"] in clip), f"窗口出来：{okw}；点「复制」后剪贴板：{clip!r}；截图 窗口_没有证书.png（机器码.txt 的一致性见第 1 项）")

    @step(5)
    def _():
        v = vend("issue", "--customer", "SPM客户", "--machine", st["code"], "--out", str(W / "发出的证书"))
        shutil.copy(v["path"], APP / "license.lic"); shutil.copy(v["path"], OUT / "orig_license.lic")
        r = run_exe(APP, exercise=True)
        rec(5, r["open"], f"有这台电脑的证书：登录页{'能' if r['open'] else '打不开'}；程序说：{r['text'].strip()[:100]}")
        rec(19, r["open"] and r["report"] > 10000, f"有证书时登录并导出报告：{r['report']} 字节")

    @step(6)
    def _():
        okw, _c = gui_run(TOOL, "发证", "窗口_发证工具.png")
        files = list((W / "发出的证书").rglob("license.lic"))
        rec(6, bool(okw and files), f"发证窗口能双击打开：{okw}；出的文件：{[str(f.relative_to(W)) for f in files][:2]}；输入 机器码、客户名，点「出证书」= 3 步；注：GitHub 上是 Windows Server 2025 且装着 Python，不是干净 Win11")

    @step(7)
    def _():
        lic = json.loads((OUT / "orig_license.lic").read_text("utf-8")); res = []
        for field, val in (("customer", "别的公司"), ("machine", lic["machine"][:-1] + ("0" if lic["machine"][-1] != "0" else "1")), ("expires", "2099-12-31")):
            d = dict(lic); d[field] = val
            (APP / "license.lic").write_text(json.dumps(d, ensure_ascii=False), "utf-8")
            r = run_exe(APP); res.append((field, (not r["open"]) and has(r["text"], "bad")))
        shutil.copy(OUT / "orig_license.lic", APP / "license.lic")
        rec(7, all(x for _, x in res), f"改 3 处：{res}")

    @step(16)
    def _():
        other = W / "other.pem"
        vend("newkey", "--out", str(other))
        v = vend("issue", "--customer", "冒牌", "--machine", st["code"], "--out", str(W / "冒牌"), key=other)
        shutil.copy(v["path"], APP / "license.lic")
        r = run_exe(APP); shutil.copy(OUT / "orig_license.lic", APP / "license.lic")
        rec(16, (not r["open"]) and has(r["text"], "bad"), f"别的私钥签的证书（客户名、机器码都对）：{'打不开' if not r['open'] else '竟然打开了'}；{r['text'].strip()[:80]}")

    @step(17)
    def _():
        bad = [str(p.relative_to(DIST)) for p in DIST.rglob("*") if p.is_file() and (p.suffix.lower() in (".pem", ".key") or "ed25519" in p.name.lower() or ("private" in p.name.lower() and not p.name.lower().startswith("api-ms-win")))]
        for p in DIST.rglob("*"):
            if p.is_file() and p.stat().st_size < 3_000_000 and p.suffix.lower() in ("", ".txt", ".ini", ".json", ".lic", ".cfg"):
                try:
                    if b"PRIVATE KEY" in p.read_bytes():
                        bad.append(str(p.relative_to(DIST)))
                except Exception:
                    pass
        py = [p.name for p in DIST.rglob("*.py")][:5]
        rec(17, not bad and (DIST / "SPMReport.exe").exists() and not py, f"安装文件夹里私钥文件 {len(bad)} 个 {bad[:3]}；明文 .py {len(py)} 个 {py}；SPMReport.exe 存在：{(DIST / 'SPMReport.exe').exists()}")

    (OUT / "A-package").mkdir(exist_ok=True)
    shutil.make_archive(str(OUT / "A-package" / "app"), "zip", APP)
    (OUT / "A-code.txt").write_text(st.get("code") or "", "utf-8"); PHASE["code"] = st.get("code")
    shutil.copy(OUT / "A-code.txt", OUT / "A-package" / "A-code.txt")


def A2():
    code = (OUT / "A-code.txt").read_text("utf-8") if (OUT / "A-code.txt").exists() else ""

    @step(3)
    def _():
        d = W / "B-code"
        ok = wait_art("B-code", d)
        b = (d / "code.txt").read_text("utf-8").strip() if ok else ""
        rec(3, bool(ok and b and code and b != code), f"A 机器码 {code}；B 机器码 {b}")

    @step(8)
    def _():
        d = W / "B-result"
        if not wait_art("B-result", d):
            return rec(8, False, "等不到 B 的结果")
        j = json.loads((d / "result.json").read_text("utf-8"))
        ok = (not j["open"]) and has(j["text"], "other") and j["bcode"] and j["bcode"] in j["text"]
        rec(8, bool(ok), f"B 上：{'打不开' if not j['open'] else '竟然打开了'}；退出码 {j['code']}；B 显示{'了' if j['bcode'] and j['bcode'] in j['text'] else '没有'}自己的机器码；程序说：{j['text'].strip()[:140]}")

    @step(9)
    def _():
        r = [run_exe(APP)["open"] for _ in range(2)]
        rec(9, all(r), f"B 拒绝之后回头在 A 连开 2 次：{r}")

    @step(10)
    def _():
        rec(10, None, "注销已删（用户 11-02 否决），这项不再查")

    @step(11)
    def _():
        rec(11, None, "注销已删（用户 11-02 否决），这项不再查")
    (OUT / "A-revoked").mkdir(exist_ok=True); (OUT / "A-revoked" / "ok.txt").write_text("done", "utf-8")


def A3():
    code = (OUT / "A-code.txt").read_text("utf-8")
    app2 = W / "app2"; copytree(DIST, app2)
    exp = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    now0, t0 = datetime.datetime.now(), time.time()
    try:
        v = vend("issue", "--customer", "到期测试", "--machine", code, "--expires", exp, "--out", str(W / "到期"))
        shutil.copy(v["path"], app2 / "license.lic")
        r0 = run_exe(app2)
        set_date(now0 + datetime.timedelta(days=2))
        r1 = run_exe(app2)
        rec(13, bool(r0["open"] and (not r1["open"]) and has(r1["text"], "expired", exp)), f"到期前能开：{r0['open']}；到期日 {exp}、系统日期拨到 +2 天：{'打不开' if not r1['open'] else '竟然打开了'}；{r1['text'].strip()[:90]}")
        set_date(now0 + datetime.timedelta(seconds=time.time() - t0))  # 拨回
        r2 = run_exe(app2)
        rec(14, (not r2["open"]) and has(r2["text"], "expired", exp), f"系统日期拨回到期日之前：{'仍然打不开' if not r2['open'] else '又能开了'}；{r2['text'].strip()[:90]}")
    except Exception as e:
        rec(13, False, f"检查出错：{type(e).__name__}: {str(e)[:120]}")
    finally:
        set_date(now0 + datetime.timedelta(seconds=time.time() - t0))
        subprocess.run(["powershell", "-NoProfile", "-Command", "Start-Service w32time -ErrorAction SilentlyContinue"], capture_output=True)

    @step(18)
    def _():
        bad = [t[:60] for c, t in ERR_TEXTS if c in (0, None) or "Traceback" not in t and not re.search(r"[一-鿿]", t) or "Traceback" in t]
        rec(18, bool(ERR_TEXTS) and not bad, f"本机共 {len(ERR_TEXTS)} 次打不开：都是中文一句话、没有 Traceback、退出码非 0：{'是' if not bad else '否 ' + str(bad[:2])}")

    @step(15)
    def _():
        rec(15, None, "程序文件被防火墙禁止出站，上面各项照样得到同样结果；但整台 GitHub 机器是联网的、做不到真断网，没验到")
