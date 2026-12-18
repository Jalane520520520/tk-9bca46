import subprocess
from pathlib import Path

from spm_report.demo import build_demo

OUT = Path(__file__).resolve().parent / "evidence"
NAME = "演示报告_测试文字行"


def main():
    OUT.mkdir(exist_ok=True)
    docx = build_demo(OUT / f"{NAME}.docx")
    word_dir = (
        Path.home() / "Library/Containers/com.microsoft.Word/Data/spm_preview"
    )
    word_dir.mkdir(parents=True, exist_ok=True)
    (word_dir / "demo.docx").write_bytes(docx.read_bytes())
    script = f'''with timeout of 180 seconds
tell application id "com.microsoft.Word"
  open POSIX file "{word_dir}/demo.docx"
  set d to active document
  save as d file name "{word_dir}/demo.pdf" file format format PDF
  close d saving no
end tell
end timeout'''
    subprocess.run(["osascript", "-e", script], check=True)
    pdf = OUT / f"{NAME}.pdf"
    pdf.write_bytes((word_dir / "demo.pdf").read_bytes())
    import pymupdf

    d = pymupdf.open(str(pdf))
    for i, pg in enumerate(d, 1):
        pg.get_pixmap(dpi=110).save(str(OUT / f"{NAME}_第{i}页.png"))
    print("页数", d.page_count)


if __name__ == "__main__":
    main()
