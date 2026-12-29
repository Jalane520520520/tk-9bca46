"""Print a report for real on Windows and check what the printer produced.

Usage (Windows only; .github/workflows/verify-print.yml runs it):
  python print_check.py EVIDENCE_DIR PRINTER PRINTED_PDF

PRINTER must be a Windows printer whose port is the file PRINTED_PDF, for
example one made with the "Microsoft Print To PDF" driver:
  Add-PrinterPort -Name C:\\spm\\printed.pdf
  Add-Printer -Name "SPM Verify PDF" -DriverName "Microsoft Print To PDF" -PortName C:\\spm\\printed.pdf

It starts serve.py with --print, signs in as admin in Edge, picks PRINTER in
打印机, clicks 打印, waits for #printstatus, then checks that PRINTED_PDF was
written by the printer and has as many pages as the app said it printed.
Exit 0 only when both hold. Leaves screenshots and the PDF in EVIDENCE_DIR.
"""

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pypdfium2 as pdfium
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def wait_for(path: Path, seconds: float) -> bool:
    end, last = time.monotonic() + seconds, -1
    while time.monotonic() < end:
        if path.exists():
            size = path.stat().st_size
            if size > 0 and size == last:
                return True
            last = size
        time.sleep(1)
    return False


def main():
    evidence, printer, printed = (
        Path(sys.argv[1]),
        sys.argv[2],
        Path(sys.argv[3]),
    )
    evidence.mkdir(parents=True, exist_ok=True)
    printed.unlink(missing_ok=True)
    with open(evidence / "server.log", "w") as log:
        app = subprocess.Popen(
            [sys.executable, str(HERE / "serve.py"), str(evidence), "--print"],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    try:
        for _ in range(90):
            if (evidence / "state.json").exists() or app.poll() is not None:
                break
            time.sleep(1)
        if not (evidence / "state.json").exists():
            sys.stdout.write(
                (evidence / "server.log").read_text(errors="replace")
            )
            raise SystemExit("FAIL: the app did not start; its log is above")
        state = json.loads((evidence / "state.json").read_text())
        with sync_playwright() as pw:
            page = pw.chromium.launch(channel="msedge").new_page()
            page.goto(state["url"] + "/")
            page.fill("input[name=user]", "admin")
            page.fill("input[name=password]", state["password"])
            page.press("input[name=password]", "Enter")
            page.wait_for_selector("#s_m")
            options = page.eval_on_selector_all(
                "#printer option", "os => os.map(o => o.textContent.trim())"
            )
            sys.stdout.write(f"printers on the page: {options}\n")
            page.select_option("#printer", label=printer)
            page.click("#prbtn")
            page.wait_for_function(
                "() => { const t = document.querySelector('#printstatus').textContent;"
                " return t && !t.startsWith('正在'); }",
                timeout=180_000,
            )
            status = page.text_content("#printstatus").strip()
            page.screenshot(
                path=str(evidence / "print-status.png"), full_page=True
            )
        sys.stdout.write(f"#printstatus: {status}\n")
        said = re.match(r"已打印 (\d+) 页", status)
        if not said:
            raise SystemExit(f"FAIL: the app did not say it printed: {status}")
        if not wait_for(printed, 120):
            raise SystemExit(f"FAIL: the printer wrote no file at {printed}")
        shutil.copy(printed, evidence / "printed.pdf")
        pages = len(pdfium.PdfDocument(str(printed)))
        sys.stdout.write(
            f"printer output: {printed} {printed.stat().st_size} bytes, {pages} pages\n"
        )
        if pages != int(said.group(1)):
            raise SystemExit(
                f"FAIL: app said {said.group(1)} pages, printer wrote {pages}"
            )
        sys.stdout.write(
            "PASS: printed through the Windows printer, page count matches\n"
        )
    finally:
        app.terminate()
        app.wait(30)


if __name__ == "__main__":
    main()
