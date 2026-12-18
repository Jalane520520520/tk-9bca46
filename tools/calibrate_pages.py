import dataclasses
import datetime
import subprocess
import sys
from pathlib import Path

from spm_report.config import load_report
from spm_report.model import Machine
from spm_report.render_report import _device_page, _end_block, new_document  # noqa: PLC2701

WORD_DIR = Path.home() / "Library/Containers/com.microsoft.Word/Data/spm_calib"
CM = 2.54 / 72


def make(name, n_rows, n_limits, picture_dir, devices=1):  # noqa: PLR0913
    cfg = dataclasses.replace(
        load_report(),
        picture_dir=Path(picture_dir),
        limits=["速度 RMS（mm/sec）：正常 2.8　预警 4.5　停机 7.2"] * n_limits,
    )
    now = datetime.datetime(2026, 10, 10, 10, 0)
    doc = new_document(now)
    for d in range(devices):
        rows = [
            [
                f"R{d}{i:04d}",
                "测点名称",
                "HDm",
                "HDn",
                "-18.70",
                "2026-08-11 14:35",
            ]
            for i in range(n_rows)
        ]
        _device_page(
            doc,
            Machine("PIC", "PIC", "校准设备"),
            rows,
            cfg,
            now,
            first=(d == 0),
        )
    _end_block(doc)
    doc.save(str(WORD_DIR / f"{name}.docx"))


def to_pdf(names):
    lst = ", ".join(f'"{n}"' for n in names)
    script = f'''with timeout of 600 seconds
tell application id "com.microsoft.Word"
  repeat with nm in {{{lst}}}
    open POSIX file ("{WORD_DIR}/" & nm & ".docx")
    set d to active document
    save as d file name ("{WORD_DIR}/" & nm & ".pdf") file format format PDF
    close d saving no
  end repeat
end tell
end timeout'''
    subprocess.run(["osascript", "-e", script], check=True)


def measure(name, n_rows):
    import pymupdf

    d = pymupdf.open(str(WORD_DIR / f"{name}.pdf"))
    out = {"pages": d.page_count, "first": [], "last": [], "count": []}
    for pg in d:
        ys = sorted(
            (b[1] + b[3]) / 2 * CM
            for b in pg.get_text("words")
            if b[4].startswith("R0")
        )
        if ys:
            out["first"].append(round(ys[0], 3))
            out["last"].append(round(ys[-1], 3))
            out["count"].append(len(ys))
        sig = pg.search_for("当班值长")
        if sig:
            out["sign_page"] = pg.number + 1
            out["sign_bottom"] = round(sig[0].y1 * CM, 3)
    return out


def main(cases):
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    for name, n, lim, pics in cases:
        make(name, n, lim, pics)
    to_pdf([c[0] for c in cases])
    for name, n, lim, pics in cases:
        print(name, n, lim, measure(name, n))


if __name__ == "__main__":
    pics = sys.argv[1] if len(sys.argv) > 1 else "/nonexistent"
    main(
        [
            ("n150_l0", 150, 0, "/nonexistent"),
            ("n150_l2", 150, 2, "/nonexistent"),
            ("n30_l1", 30, 1, "/nonexistent"),
            ("n30_l1_pic", 30, 1, pics),
            ("n24_l0", 24, 0, "/nonexistent"),
            ("n42_l1", 42, 1, "/nonexistent"),
            ("n48_l1", 48, 1, "/nonexistent"),
            ("n10_l1", 10, 1, "/nonexistent"),
        ]
    )
