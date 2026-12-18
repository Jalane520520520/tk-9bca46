import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
OUT = ROOT / "out/feedback_1109"


def main():
    iso = Path(tempfile.mkdtemp(prefix="spm_fb1109_"))
    for k in (
        "SPM_STATE_DIR",
        "ProgramData",
        "LOCALAPPDATA",
        "SPM_LAUNCHER_DIR",
    ):
        os.environ[k] = str(iso / k)
    from app_shot import app

    from spm_report.model import Reading
    from spm_report.sources import csvdump

    OUT.mkdir(parents=True, exist_ok=True)
    long_name = (
        "主齿轮箱输入轴远电机端轴承座水平方向（MP：A1）补充说明测点名称很长"
    )
    real = csvdump.CsvSource.readings

    def longer(self, db, m):
        rs = real(self, db, m)
        first = rs[0].point_no if rs else None
        return [
            Reading(
                r.point_no,
                long_name if r.point_no == first else r.point_name,
                r.technique,
                r.value,
                r.unit,
                r.measured_at,
            )
            if hasattr(r, "point_no")
            else r
            for r in rs
        ]

    csvdump.CsvSource.readings = longer
    with app(limit=120) as a:
        pg = a.page()
        a.login(pg)
        a.shot(pg, OUT / "01_主窗口_时间间隔_测量值_输出.png")
        pg.locator("details").filter(
            has=pg.locator("summary b", has_text="高级选项")
        ).locator("summary").click()
        pg.locator("#title").fill("")
        pg.locator("#title").dispatch_event("input")
        pg.locator("#titlewarn").scroll_into_view_if_needed()
        pg.wait_for_function(
            "!document.querySelector('#preview .ttl') || !document.querySelector('#preview .ttl').textContent.trim()",
            timeout=15000,
        )
        a.shot(pg, OUT / "02_表头空白_红字提醒_小数两个选项.png")
        pg.locator("#outdir").scroll_into_view_if_needed()
        a.shot(pg, OUT / "03_输出_格式_文件名_保存到_打印机.png")
        pg.locator("#preview").evaluate("e => e.scrollTop = 0")
        a.shot(pg, OUT / "04_预览_数据来源Ruby_长测点名称折行.png")
        if a.errors:
            raise RuntimeError(a.errors)
    print("截图在", OUT)


if __name__ == "__main__":
    main()
