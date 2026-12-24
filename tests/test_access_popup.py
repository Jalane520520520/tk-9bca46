import contextlib
import io
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from spm_report import config
from spm_report import license as lic
from tests.access_support import A, B, tmp


class PopupText(unittest.TestCase):
    def test_the_machine_code_is_split_off_on_its_own(self):
        self.assertEqual(
            lic._popup_lines(
                "未找到安装证书。请将以下机器码发送给供应商：" + A
            ),
            ("未找到安装证书。请将以下机器码发送给供应商：", A),
        )
        self.assertEqual(
            lic._popup_lines(
                "该证书与本机不匹配\n这台电脑的机器码：" + B + "  "
            ),
            ("该证书与本机不匹配\n这台电脑的机器码：", B),
        )

    def test_the_last_code_is_taken_and_the_sentence_loses_trailing_space_only(
        self,
    ):
        self.assertEqual(lic._popup_lines(f"旧 {A} 新 {B}"), (f"旧 {A} 新", B))
        self.assertEqual(
            lic._popup_lines("码 AAAA-1111-BBBB"), ("码", "AAAA-1111-BBBB")
        )
        self.assertEqual(
            lic._popup_lines(" 前面有空格 " + A), (" 前面有空格", A)
        )

    def test_text_without_a_code_stays_whole(self):
        self.assertEqual(
            lic._popup_lines("无法读取该文件，请重新选择"),
            ("无法读取该文件，请重新选择", ""),
        )
        self.assertEqual(
            lic._popup_lines("aaaa-1111-bbbb"), ("aaaa-1111-bbbb", "")
        )
        self.assertEqual(lic._popup_lines("AAAA-1111"), ("AAAA-1111", ""))
        self.assertEqual(lic._popup_lines(""), ("", ""))


class TclError(Exception):
    """tkinter.TclError of the fake module: what a real Tk raises when it cannot start."""


def fake_tkinter():
    mod = types.ModuleType("tkinter")
    vars(mod)["TclError"] = TclError
    return mod


class FakeTk:
    class Var:
        def __init__(self, root=None, value=""):
            self.root, self.v = root, value

        def set(self, v):
            self.v = v

        def get(self):
            return self.v

    class Widget:
        def __init__(self, parent=None, **kw):
            self.parent, self.kw, self.packed = parent, kw, None

        def pack(self, **kw):
            self.packed = kw

    class Root:
        def __init__(self):
            self.log, self.clip = [], []

        def title(self, t):
            self.log.append(("title", t))

        def resizable(self, a, b):
            self.log.append(("resizable", a, b))

        def iconbitmap(self, p):
            self.log.append(("icon", p))
            if self.icon_fail:
                raise TclError("bitmap not defined")

        icon_fail = False

        def clipboard_clear(self):
            self.clip = []
            self.log.append("clear")

        def clipboard_append(self, t):
            self.clip.append(t)

        def update(self):
            self.log.append("update")

        def destroy(self):
            self.log.append("destroy")

    def __init__(self):
        mod = fake_tkinter()
        outer = self
        outer.widgets = []

        def widget(kind):
            class W(FakeTk.Widget):
                def __init__(self, parent=None, **kw):
                    super().__init__(parent, **kw)
                    self.kind = kind
                    outer.widgets.append(self)

            return W

        mod.StringVar, mod.Label, mod.Frame, mod.Button = (
            FakeTk.Var,
            widget("label"),
            widget("frame"),
            widget("button"),
        )
        mod.filedialog = types.SimpleNamespace(
            askopenfilename=lambda **kw: outer.picked
        )
        outer.picked = ""
        self.module = mod

    def buttons(self):
        return {w.kw["text"]: w for w in self.widgets if w.kind == "button"}


class PopupWindow(unittest.TestCase):
    def build(self, why, **root_attrs):
        fake = FakeTk()
        root = FakeTk.Root()
        for k, v in root_attrs.items():
            setattr(root, k, v)
        with mock.patch.dict(sys.modules, {"tkinter": fake.module}):
            ui = lic._build_popup(root, why)
        return fake, root, ui

    def test_the_window_has_a_title_is_fixed_in_size_and_shows_the_sentence_and_the_code_apart(
        self,
    ):
        fake, root, ui = self.build(lic.M_NO + A)
        self.assertIn(("title", "振动测量报告 · 安装证书"), root.log)
        self.assertIn(("resizable", False, False), root.log)
        self.assertEqual((ui["msg"].get(), ui["code"].get()), (lic.M_NO, A))
        self.assertEqual(ui["buttons"], ["复制", "导入证书", "关闭"])
        self.assertEqual(
            [w.kw["width"] for w in fake.buttons().values()], [10, 10, 10]
        )
        labels = [w for w in fake.widgets if w.kind == "label"]
        self.assertEqual(labels[0].kw["wraplength"], 460)
        self.assertEqual(labels[1].kw["fg"], "#bb2227")
        self.assertEqual(labels[0].packed, {"pady": (16, 4)})
        self.assertEqual(labels[1].packed, {"pady": (0, 10)})

    def test_the_sentence_and_the_code_are_shown_in_the_window_itself_the_buttons_side_by_side_in_a_row(
        self,
    ):
        fake, root, ui = self.build(lic.M_NO + A)
        self.assertIs(ui["msg"].root, root)
        self.assertIs(ui["code"].root, root)
        sentence, code = [w for w in fake.widgets if w.kind == "label"]
        self.assertIs(sentence.parent, root)
        self.assertIs(code.parent, root)
        self.assertIs(sentence.kw["textvariable"], ui["msg"])
        self.assertIs(code.kw["textvariable"], ui["code"])
        self.assertEqual(sentence.kw["justify"], "left")
        self.assertEqual(sentence.kw["padx"], 20)
        self.assertEqual(sentence.kw["font"][0], "Microsoft YaHei")
        self.assertEqual(code.kw["font"][0], "Consolas")
        self.assertGreater(code.kw["font"][1], sentence.kw["font"][1])
        self.assertEqual(code.kw["font"][2], "bold")
        (row,) = [w for w in fake.widgets if w.kind == "frame"]
        self.assertIs(row.parent, root)
        self.assertEqual(row.packed, {"pady": (0, 14)})
        for button in fake.buttons().values():
            self.assertIs(button.parent, row)
            self.assertEqual(button.packed, {"side": "left", "padx": 6})

    def test_copy_puts_the_code_on_the_clipboard_or_the_whole_text_when_there_is_no_code(
        self,
    ):
        fake, root, _ui = self.build(lic.M_NO + A)
        fake.buttons()["复制"].kw["command"]()
        self.assertEqual(root.clip, [A])
        self.assertEqual(root.log[-1], "update")
        fake, root, _ui = self.build("无法读取该文件")
        fake.buttons()["复制"].kw["command"]()
        self.assertEqual(root.clip, ["无法读取该文件"])

    def test_close_closes_the_window(self):
        fake, root, _ui = self.build("x")
        fake.buttons()["关闭"].kw["command"]()
        self.assertEqual(root.log[-1], "destroy")

    def test_a_good_import_closes_the_window_and_tells_the_caller_to_carry_on(
        self,
    ):
        _fake, root, ui = self.build("x")
        with mock.patch.object(
            lic, "import_license", return_value=(True, lic.M_IMPORTED)
        ) as imp:
            ui["import_path"](Path("/some/new.lic"))
        imp.assert_called_once_with(Path("/some/new.lic"))
        self.assertTrue(ui["state"]["imported"])
        self.assertEqual(root.log[-1], "destroy")

    def test_a_refused_import_shows_the_reason_with_the_code_apart_and_keeps_the_window(
        self,
    ):
        _fake, root, ui = self.build("x")
        with mock.patch.object(
            lic,
            "import_license",
            return_value=(False, lic.M_OTHER + "\n这台电脑的机器码：" + A),
        ):
            ui["import_path"](Path("/some/bad.lic"))
        self.assertFalse(ui["state"]["imported"])
        self.assertNotIn("destroy", root.log)
        self.assertEqual(
            (ui["msg"].get(), ui["code"].get()),
            (lic.M_OTHER + "\n这台电脑的机器码：", A),
        )

    def test_the_import_button_asks_for_a_lic_file_and_a_cancel_changes_nothing(
        self,
    ):
        fake, root, _ui = self.build("x")
        seen = {}
        fake.module.filedialog.askopenfilename = lambda **kw: (
            seen.update(kw),
            fake.picked,
        )[1]
        with (
            mock.patch.object(lic, "import_license") as imp,
            mock.patch.dict(sys.modules, {"tkinter": fake.module}),
        ):
            fake.buttons()["导入证书"].kw["command"]()
            imp.assert_not_called()
            fake.picked = "/some/new.lic"
            imp.return_value = (True, "ok")
            fake.buttons()["导入证书"].kw["command"]()
            imp.assert_called_once_with(Path("/some/new.lic"))
        self.assertEqual(seen["title"], "选供应商发来的安装证书")
        self.assertEqual(
            seen["filetypes"], [("安装证书", "*.lic"), ("所有文件", "*.*")]
        )
        self.assertIs(seen["parent"], root)

    def test_our_own_icon_is_used_when_the_program_folder_has_one_and_a_broken_icon_does_not_stop_the_window(
        self,
    ):
        folder = tmp()
        (folder / "spm.ico").write_bytes(b"ico")
        with mock.patch.object(config, "ROOT", folder):
            _fake, root, ui = self.build("x")
        self.assertIn(("icon", str(folder / "spm.ico")), root.log)
        with mock.patch.object(config, "ROOT", folder):
            _fake, root, ui = self.build("x", icon_fail=True)
        self.assertEqual(ui["buttons"], ["复制", "导入证书", "关闭"])
        with mock.patch.object(config, "ROOT", tmp()):
            _fake, root, ui = self.build("x")
        self.assertFalse(
            [e for e in root.log if isinstance(e, tuple) and e[0] == "icon"]
        )


class Notify(unittest.TestCase):
    def test_the_automatic_tests_switch_the_window_off(self):
        fake = fake_tkinter()
        fake.Tk = mock.Mock(side_effect=AssertionError("a window was opened"))
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "1"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
        ):
            self.assertIs(lic.notify("x"), False)
        fake.Tk.assert_not_called()
        for other in ("0", "", "true", "yes"):
            root = mock.Mock()
            fake.Tk = mock.Mock(return_value=root)
            with (
                self.subTest(value=other),
                mock.patch.dict(os.environ, {"SPM_NO_GUI": other}),
                mock.patch.dict(sys.modules, {"tkinter": fake}),
                mock.patch.object(
                    lic,
                    "_build_popup",
                    return_value={"state": {"imported": True}},
                ),
            ):
                self.assertIs(lic.notify("x", tmp()), True)
            fake.Tk.assert_called_once_with()

    def test_the_window_is_built_in_the_new_root_with_the_reason(self):
        root = mock.Mock()
        fake = fake_tkinter()
        fake.Tk = mock.Mock(return_value=root)
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch.object(
                lic, "_build_popup", return_value={"state": {"imported": False}}
            ) as bp,
        ):
            lic.notify("缺证书 " + A, tmp())
        bp.assert_called_once_with(root, "缺证书 " + A)

    def test_when_the_window_cannot_open_the_reason_is_written_down_printed_and_the_console_waits(
        self,
    ):
        folder = tmp()
        out = io.StringIO()
        fake = fake_tkinter()
        fake.Tk = mock.Mock(side_effect=TclError("no display"))
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch("builtins.input") as inp,
            contextlib.redirect_stdout(out),
        ):
            self.assertIs(lic.notify("原因 " + A, folder), False)
        text = "无法打开安装证书窗口：TclError: no display\n原因 " + A + "\n"
        self.assertEqual((folder / "弹窗错误.txt").read_text("utf-8"), text)
        self.assertEqual(out.getvalue(), text + "\n")
        inp.assert_called_once_with("请将上方机器码发送给供应商，按回车键关闭")

    def test_a_failure_while_building_the_window_closes_the_half_made_window_first(
        self,
    ):
        folder = tmp()
        root = mock.Mock()
        fake = fake_tkinter()
        fake.Tk = mock.Mock(return_value=root)
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch.object(lic, "_build_popup", side_effect=TclError("bad")),
            mock.patch("builtins.input"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            lic.notify("x", folder)
        root.destroy.assert_called_once()
        self.assertIn(
            "TclError: bad", (folder / "弹窗错误.txt").read_text("utf-8")
        )

    def test_after_the_window_closes_the_caller_learns_whether_a_certificate_was_imported(
        self,
    ):
        for imported in (True, False):
            root = mock.Mock()
            fake = fake_tkinter()
            fake.Tk = mock.Mock(return_value=root)
            with (
                self.subTest(imported=imported),
                mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
                mock.patch.dict(sys.modules, {"tkinter": fake}),
                mock.patch.object(
                    lic,
                    "_build_popup",
                    return_value={"state": {"imported": imported}},
                ),
            ):
                self.assertEqual(lic.notify("x", tmp()), imported)
            root.mainloop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
