import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
OUT = ROOT / "out/theme_review_1108"


def main():
    isolated = Path(tempfile.mkdtemp(prefix="spm_theme_review_"))
    for k in (
        "SPM_STATE_DIR",
        "ProgramData",
        "LOCALAPPDATA",
        "SPM_LAUNCHER_DIR",
    ):
        os.environ[k] = str(isolated / k)
    from app_shot import app

    from spm_report import auth, quick

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    with app(limit=120) as a:

        def shot(pg, name, kind="live route"):
            if pg.locator(".snack.on").count():
                pg.wait_for_function(
                    "getComputedStyle(document.querySelector('.snack.on')).opacity === '1'"
                )
            a.shot(pg, OUT / (name + ".png"))
            manifest.append(
                {"name": name, "platform": "Mac Chrome", "capture": kind}
            )

        pg = a.page()
        shot(pg, "01_login")
        pg.fill("[name=user]", "admin")
        pg.fill("[name=password]", "wrong-password")
        pg.keyboard.press("Enter")
        pg.wait_for_selector(".err")
        shot(pg, "02_login_error")
        pg.goto(f"http://127.0.0.1:{a.port}/forgot")
        shot(pg, "03_reset_password_certificate")
        saved, saved_mirrors = auth.USERS_PATH, auth._mirrors
        auth.USERS_PATH = isolated / "first_run.json"
        auth._mirrors = lambda path: []
        try:
            pg.goto(f"http://127.0.0.1:{a.port}/")
            pg.wait_for_selector('form[action="/setup"]')
            shot(pg, "04_first_password")
        finally:
            auth.USERS_PATH, auth._mirrors = saved, saved_mirrors
        auth.set_password("操作员", "review-123456", role="operator")
        quick.save(
            [
                {
                    "name": "常用设备 · 最新测量",
                    "db": "BONM",
                    "m": ["YM-7001"],
                    "items": ["HDm", "HDc", "速度 RMS"],
                    "period": "latest",
                    "color": 3,
                }
            ]
        )
        pg.goto(f"http://127.0.0.1:{a.port}/")
        a.login(pg)
        shot(pg, "05_main_report")
        pg.locator("[name=period][value=range]").check()
        pg.locator("[name=with_time]").check()
        shot(pg, "06_time_switch")
        pg.locator("details").filter(
            has=pg.locator("summary b", has_text="高级选项")
        ).locator("summary").click()
        pg.locator("[name=title]").focus()
        pg.locator("table.th").scroll_into_view_if_needed()
        shot(pg, "07_advanced_settings")
        pg.locator("#thfor").select_option(index=1)
        pg.locator("table.th").scroll_into_view_if_needed()
        shot(pg, "08_device_alarm_settings")
        pg.goto(f"http://127.0.0.1:{a.port}/admin")
        shot(pg, "09_accounts")
        pg.goto(f"http://127.0.0.1:{a.port}/admin?edit=admin")
        pg.locator("[name=new]").focus()
        shot(pg, "10_change_password")
        pg.goto(f"http://127.0.0.1:{a.port}/admin?edit=%2B")
        shot(pg, "11_add_operator")
        pg.locator("[name=name]").fill("现场员工")
        pg.locator("[name=password]").fill("review-123456")
        pg.locator("button.go").click()
        pg.wait_for_selector(".dlg")
        shot(pg, "12_confirm_admin_password")
        pg.goto(
            f"http://127.0.0.1:{a.port}/admin?edit="
            + __import__("urllib.parse", fromlist=["quote"]).quote("操作员")
            + "&del=1"
        )
        shot(pg, "13_delete_account_confirmation")
        pg.goto(f"http://127.0.0.1:{a.port}/db")
        pg.locator("[name=mode][value=本机]").check()
        shot(pg, "14_database_local")
        pg.locator("[name=mode][value=远端]").check()
        pg.locator("[name=host]").focus()
        shot(pg, "15_database_remote")
        pg.goto(f"http://127.0.0.1:{a.port}/pictures")
        shot(pg, "16_picture_settings")
        pg.goto(f"http://127.0.0.1:{a.port}/")
        pg.wait_for_selector("#gobtn")
        pg.locator("#qs .q").hover()
        pg.locator("#qs .q .x").click()
        pg.wait_for_selector(".snack.on")
        shot(pg, "17_report_notification")
        pg.goto(f"http://127.0.0.1:{a.port}/logout")
        a.login(pg, user="操作员", pw="review-123456")
        shot(pg, "18_operator_report")
        if a.errors:
            raise RuntimeError(a.errors)
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2)
    )
    print(f"Captured {len(manifest)} real web screens: {OUT}", flush=True)


if __name__ == "__main__":
    main()
