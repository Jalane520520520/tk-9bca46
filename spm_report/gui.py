from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

from spm_report.cli import generate
from spm_report.config import load_settings
from spm_report.console import say
from spm_report.host import is_windows
from spm_report.made_files import NO_ACCOUNT, register_made, start_made
from spm_report.sources import DbError, make_source


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = load_settings()
        self.source = make_source(self.settings)
        self.machines = []
        self.last_file = None

        root.title("振动测试报告")
        root.resizable(False, False)
        frm = ttk.Frame(root, padding=16)
        frm.grid()
        ttk.Label(frm, text="数据库").grid(row=0, column=0, sticky="w", pady=4)
        self.db = ttk.Combobox(frm, state="readonly", width=32)
        self.db.grid(row=0, column=1, pady=4)
        self.db.bind("<<ComboboxSelected>>", lambda e: self.load_machines())
        ttk.Label(frm, text="设备").grid(row=1, column=0, sticky="w", pady=4)
        self.machine = ttk.Combobox(frm, state="readonly", width=32)
        self.machine.grid(row=1, column=1, pady=4)
        btns = ttk.Frame(frm)
        btns.grid(row=2, column=0, columnspan=2, pady=(10, 4))
        self.go = ttk.Button(btns, text="生成报告", command=self.make)
        self.go.grid(row=0, column=0, padx=4)
        ttk.Button(btns, text="打开文件夹", command=self.open_folder).grid(
            row=0, column=1, padx=4
        )
        self.status = ttk.Label(frm, text="", width=46, wraplength=340)
        self.status.grid(row=3, column=0, columnspan=2, sticky="w")
        if getattr(self.source, "is_mock", False):
            self.say("当前是演示数据（settings.ini 里 类型 = mock）")
        self.load_databases()

    def say(self, text):
        self.status.config(text=text)

    def load_databases(self):
        try:
            dbs = self.source.list_databases()
        except DbError as e:
            self.say(f"连不上数据库：{e}")
            return
        self.db["values"] = dbs
        if dbs:
            self.db.current(0)
            self.load_machines()

    def load_machines(self):
        try:
            self.machines = self.source.list_machines(self.db.get())
        except DbError as e:
            self.say(f"读设备列表出错：{e}")
            return
        self.machine["values"] = [f"{m.no}  {m.name}" for m in self.machines]
        if self.machines:
            self.machine.current(0)
        else:
            self.machine.set("")

    def make(self):
        i = self.machine.current()
        if i < 0:
            self.say("先选一台设备")
            return
        try:
            path = generate(
                self.source,
                self.db.get(),
                self.machines[i].no,
                self.settings.output_dir,
            )
        except (
            DbError,
            OSError,
            ValueError,
        ) as e:
            self.say(f"生成失败：{e}")
            return
        self.last_file = path
        self.say(f"已生成：{path.name}")

    def open_folder(self):
        folder = str(self.settings.output_dir)
        os.makedirs(folder, exist_ok=True)
        register_made(self.settings.output_dir, NO_ACCOUNT)
        if is_windows():
            start_made(folder)
        else:
            subprocess.run(["open", folder], check=False)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = tk.Tk()
    app = App(root)
    if "--selftest" in argv:
        app.make()
        say("selftest: " + app.status.cget("text"))
        root.after(300, root.destroy)
    root.mainloop()
    app.source.close()


if __name__ == "__main__":
    main()
