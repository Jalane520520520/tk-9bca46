from typing import Any

from spm_report.faultlog import logger
from spm_report.host import is_windows

HORZRES, VERTRES = 8, 10


def print_pdf(path, printer="", output_file=None):
    if not is_windows():
        return False, "请在 Windows 上打印"
    import pypdfium2 as pdfium
    import win32print
    import win32ui
    from PIL import ImageWin

    dc: Any = None
    started = False
    try:
        dc = win32ui.CreateDC()
        dc.CreatePrinterDC(printer or win32print.GetDefaultPrinter())
        width, height = dc.GetDeviceCaps(HORZRES), dc.GetDeviceCaps(VERTRES)
        dc.StartDoc("振动测量报告", str(output_file) if output_file else None)
        started = True
        with pdfium.PdfDocument(str(path)) as pdf:
            for page in pdf:
                bitmap = page.render(scale=3)  # 216 dpi
                try:
                    image = bitmap.to_pil().convert("RGB")
                    try:
                        w, h = image.size
                        scale = min(width / w, height / h)
                        pw, ph = round(w * scale), round(h * scale)
                        x, y = (width - pw) // 2, (height - ph) // 2
                        dc.StartPage()
                        ImageWin.Dib(image).draw(
                            dc.GetHandleOutput(), (x, y, x + pw, y + ph)
                        )
                        dc.EndPage()
                    finally:
                        image.close()
                finally:
                    bitmap.close()
                    page.close()
        dc.EndDoc()
        started = False
        return True, ""
    except Exception:  # win32 printing and PDFium can fail any way
        logger.exception("print_failed")
        if dc and started:
            try:
                dc.AbortDoc()
            except Exception:  # the half-made job may be gone already
                logger.exception("print_abort_failed")
        return False, "打印未完成，请检查打印机"
    finally:
        if dc:
            dc.DeleteDC()
