from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import make_license as ml


def issued_dir() -> Path:
    return Path(
        os.environ.get("SPM_ISSUED_DIR", Path.home() / "Documents" / "SPM发证")
    )


def load_ledger(d: Path) -> dict:
    p = d / "台账.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {"issued": {}}


def save_ledger(d: Path, led: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "台账.json").write_text(
        json.dumps(led, ensure_ascii=False, indent=1), "utf-8"
    )


CODE_OK = re.compile(r"^[0-9A-F]{4}(-[0-9A-F]{4}){3}$")
CODE_IN = re.compile(r"(?<![0-9A-F-])[0-9A-F]{4}(-[0-9A-F]{4}){3}(?![0-9A-F-])")


def _norm_date(text: str) -> str:
    text = text.strip()
    m = re.fullmatch(
        r"(\d{4})\s*[-－—–.．。·・/／、年\s]\s*(\d{1,2})\s*[-－—–.．。·・/／、月\s]\s*(\d{1,2})\s*日?",
        text,
    )
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else text


ROOT_DIR = Path(__file__).resolve().parent.parent


def do_issue(  # noqa: PLR0913
    key, customer, machine, expires, out=None, ledger=None, reset_admin=False
) -> dict:
    found = CODE_IN.search(machine.upper())
    machine = found.group(0) if found else machine.strip().upper()
    if not CODE_OK.match(machine):
        return {
            "ok": False,
            "msg": "机器码格式不对：应该像 ABCD-1234-EF56-7890，请从客户屏幕上复制",
        }
    expires = _norm_date(expires)
    if not customer.strip():
        return {"ok": False, "msg": "请填客户名"}
    if len(customer.strip()) > 50 or any(ord(c) < 32 for c in customer.strip()):
        return {"ok": False, "msg": "客户名要在 50 个字以内，并且只写一行"}
    if expires and not re.match(r"^\d{4}-\d{2}-\d{2}$", expires):
        return {"ok": False, "msg": "到期日要写成 2027-12-31，或者留空（长期）"}
    if expires:
        try:
            day = datetime.date.fromisoformat(expires)
        except ValueError:
            return {
                "ok": False,
                "msg": f"到期日 {expires} 不是真实日期，要写成 2027-12-31，或者留空（长期）",
            }
        if day < datetime.date.today():
            return {
                "ok": False,
                "msg": f"到期日 {expires} 已经过了，这张证书一出来就不能用",
            }
    ld = Path(ledger) if ledger else issued_dir()
    try:
        led = load_ledger(ld)
        led["issued"]
    except (ValueError, TypeError, KeyError, IndexError):
        return {
            "ok": False,
            "msg": f"台账坏了，这次没有出证书，记录也没动：{ld / '台账.json'}，请联系供应商",
        }
    data = ml.issue(
        ml.load_key(key),
        customer.strip(),
        machine,
        expires or None,
        reset_admin=reset_admin,
    )
    safe = re.sub(r'[\\/:*?"<>|]', "_", customer.strip())
    folder = Path(out) if out else issued_dir() / f"{safe}_{machine[:4]}"
    folder.mkdir(parents=True, exist_ok=True)
    fname = "重设管理员.lic" if reset_admin else "license.lic"
    (folder / fname).write_text(
        json.dumps(data, ensure_ascii=False, indent=1), "utf-8"
    )
    led["issued"][data["serial"]] = {
        k: data[k] for k in ("customer", "machine", "issued", "expires")
    } | ({"reset_admin": True} if reset_admin else {})
    save_ledger(ld, led)
    return {
        "ok": True,
        "msg": f"已出证书：{folder / fname}（编号 {data['serial']}）",
        "path": str(folder / fname),
        "serial": data["serial"],
    }


def say(e: Exception) -> str:
    if isinstance(e, ml.KeyMissing):
        return str(e)
    if isinstance(e, FileNotFoundError):
        return "找不到文件：" + Path(e.filename or "").name
    if isinstance(e, SystemExit):
        return str(e)
    return f"{type(e).__name__}: {e}"


def cli(a) -> dict:
    key = a.key or ml.default_key_path()
    try:
        if a.cmd == "newkey":
            return {
                "ok": True,
                "pub": ml.new_key(Path(a.out)),
                "msg": "已生成私钥",
            }
        if a.cmd == "issue":
            return do_issue(
                key, a.customer, a.machine, a.expires, a.out, a.ledger
            )
    except (SystemExit, Exception) as e:  # noqa: BLE001
        return {"ok": False, "msg": say(e)}
    return {"ok": False, "msg": "不认识的命令"}


def _reveal(path):
    if sys.platform.startswith("win"):
        import subprocess

        subprocess.Popen(["explorer", "/select,", str(path)])


def _copy_file(path):
    import subprocess

    lit = str(path).replace("'", "''")
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"Set-Clipboard -LiteralPath '{lit}'",
        ],
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def gui():
    import tkinter as tk

    BG, INK, MUTED, LINE, BLUE = (
        "#ffffff",
        "#1d1d1f",
        "#6e6e73",
        "#d2d2d7",
        "#bb2227",
    )
    FONT = "Microsoft YaHei UI"
    root = tk.Tk()
    root.title("SPM 发证")
    root.configure(bg=BG)
    root.resizable(False, False)
    ico = Path(getattr(sys, "_MEIPASS", ROOT_DIR)) / "spm.ico"
    if ico.exists():
        try:
            root.iconbitmap(str(ico))
        except tk.TclError:
            pass
    f = tk.Frame(root, bg=BG, padx=32, pady=28)
    f.pack()
    tk.Label(f, text="发证书", bg=BG, fg=INK, font=(FONT, 20, "bold")).pack(
        anchor="w", pady=(0, 18)
    )
    v = {k: tk.StringVar() for k in ("machine", "customer", "expires")}

    def field(parent, label, key, hint=""):  # noqa: PLR0913
        tk.Label(parent, text=label, bg=BG, fg=INK, font=(FONT, 10)).pack(
            anchor="w"
        )
        e = tk.Entry(
            parent,
            textvariable=v[key],
            width=44,
            relief="flat",
            font=(FONT, 11),
            bg="#f5f5f7",
            fg=INK,
            insertbackground=INK,
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=BLUE,
        )
        e.pack(anchor="w", ipady=7, pady=(4, 2))
        tk.Label(parent, text=hint, bg=BG, fg=MUTED, font=(FONT, 9)).pack(
            anchor="w", pady=(0, 12)
        )
        return e

    def button(parent, text, cmd, primary=False):  # noqa: PLR0913
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            relief="flat",
            cursor="hand2",
            font=(FONT, 11, "bold" if primary else "normal"),
            bg=BLUE if primary else "#f5f5f7",
            fg="#ffffff" if primary else INK,
            activebackground="#9a1b1f" if primary else LINE,
            activeforeground="#ffffff" if primary else INK,
            padx=16,
            pady=7,
            bd=0,
        )

    field(f, "机器码", "machine", "客户发来的那一串，整句粘贴也行")
    field(f, "客户名", "customer")
    field(f, "到期日", "expires", "可以不填（长期有效）。例如 2027-12-31")
    reset = tk.BooleanVar()
    tk.Checkbutton(
        f,
        text="重设管理员（现场忘记管理员密码时勾选）",
        variable=reset,
        bg=BG,
        fg=INK,
        font=(FONT, 10),
        activebackground=BG,
        selectcolor=BG,
    ).pack(anchor="w", pady=(0, 12))
    cur = {"path": None}
    out = tk.StringVar()

    def safe(fn, *args):
        try:
            return fn(*args)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "msg": say(e)}

    def keep_on_screen():
        root.update_idletasks()
        bottom = root.winfo_screenheight() - 60
        if root.winfo_rooty() + root.winfo_height() > bottom:
            root.geometry(
                f"+{root.winfo_x()}+{max(0, bottom - root.winfo_height() - 30)}"
            )

    def issue_cmd(*_):
        r = safe(
            do_issue,
            None,
            v["customer"].get(),
            v["machine"].get(),
            v["expires"].get(),
            None,
            None,
            reset.get(),
        )
        cur["path"] = r.get("path")
        out.set(
            f"证书已出好，发给 {v['customer'].get().strip()} 就行"
            if r.get("ok")
            else r["msg"]
        )
        msg.configure(fg="#1a7f37" if r.get("ok") else "#d70015")
        if r.get("ok"):
            done.pack(anchor="w", pady=(8, 0))
            keep_on_screen()
        else:
            done.pack_forget()

    button(f, "出证书", issue_cmd, True).pack(fill="x")
    root.bind("<Return>", issue_cmd)
    msg = tk.Label(
        f,
        textvariable=out,
        bg=BG,
        fg=MUTED,
        font=(FONT, 10),
        wraplength=400,
        justify="left",
    )
    msg.pack(anchor="w", pady=(12, 0))
    done = tk.Frame(f, bg=BG)

    def copy_cmd():
        try:
            _copy_file(cur["path"])
            out.set("已复制，到微信里按 Ctrl+V 发给客户")
        except Exception:  # noqa: BLE001
            out.set("复制没成功，请点「打开文件夹」把文件拖到微信")

    button(done, "复制证书文件", copy_cmd).pack(side="left")
    button(done, "打开文件夹", lambda: _reveal(cur["path"])).pack(
        side="left", padx=(8, 0)
    )

    root.mainloop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", dest="cmd", nargs="?", const="")
    ap.add_argument("cmd2", nargs="?")
    ap.add_argument("--customer", default="")
    ap.add_argument("--machine", default="")
    ap.add_argument("--expires", default="")
    ap.add_argument("--out")
    ap.add_argument("--key")
    ap.add_argument("--ledger")
    ap.add_argument("--log")
    a = ap.parse_args()
    if a.cmd is None:
        return gui()
    a.cmd = a.cmd or a.cmd2
    r = cli(a)
    if a.log:
        Path(a.log).parent.mkdir(parents=True, exist_ok=True)
        Path(a.log).write_text(json.dumps(r, ensure_ascii=False), "utf-8")
    elif sys.stdout:
        print(json.dumps(r, ensure_ascii=False))
    sys.exit(0 if r.get("ok") else 1)


if __name__ == "__main__":
    main()
