import subprocess
from pathlib import Path

from spm_report.config import load_report
from spm_report.render_report import build_report
from spm_report.sources.csvdump import CsvSource

DEVICES = ["YM-7001", "YM-7001A", "PG-7006"]
OUT = Path("out/demo")
WORD_DIR = (
    Path.home() / "Library/Containers/com.microsoft.Word/Data/spm_preview"
)


def main():
    cfg = load_report()
    src = CsvSource()
    machines = {m.no: m for m in src.list_machines("BONM")}
    OUT.mkdir(parents=True, exist_ok=True)
    WORD_DIR.mkdir(parents=True, exist_ok=True)
    for no in DEVICES:
        m = machines[no]
        docx = build_report(
            [(m, src.readings("BONM", m))], cfg, OUT / f"报告_{no}.docx"
        )
        (WORD_DIR / f"{no}.docx").write_bytes(docx.read_bytes())
    names = ", ".join(f'"{n}"' for n in DEVICES)
    script = f'''with timeout of 180 seconds
tell application id "com.microsoft.Word"
  repeat with nm in {{{names}}}
    open POSIX file ("{WORD_DIR}/" & nm & ".docx")
    set d to active document
    save as d file name ("{WORD_DIR}/" & nm & ".pdf") file format format PDF
    close d saving no
  end repeat
end tell
end timeout'''
    subprocess.run(["osascript", "-e", script], check=True)
    import pymupdf

    for no in DEVICES:
        pdf = OUT / f"报告_{no}.pdf"
        pdf.write_bytes((WORD_DIR / f"{no}.pdf").read_bytes())
        d = pymupdf.open(str(pdf))
        d[0].get_pixmap(dpi=110).save(str(OUT / f"报告_{no}_p1.png"))
        print(pdf.name, "页数", d.page_count)


if __name__ == "__main__":
    main()
