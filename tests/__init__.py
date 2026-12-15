import tempfile as _tf
from pathlib import Path as _P

from spm_report import quick as _quick
from spm_report import ui_settings as _ui

_QDIR = _P(_tf.mkdtemp(prefix="spm_quick_"))
_quick.PATH = _QDIR / "quick_reports.json"
_quick.LAST_PATH = _QDIR / "last_selection.json"
_ui.REPORT_DB_PATH = _QDIR / "report_db.json"


def _fresh_serve(real):
    def serve(*a, **k):
        for p in (_quick.PATH, _quick.LAST_PATH, _ui.REPORT_DB_PATH):
            p.unlink(missing_ok=True)
        return real(*a, **k)

    serve.real = real  # a restart in a test must not wipe the saved choice
    return serve


from spm_report import web as _web  # noqa: E402

_web.serve = _fresh_serve(_web.serve)
