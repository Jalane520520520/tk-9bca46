import tempfile as _tf
from pathlib import Path as _P
from spm_report import quick as _quick
_QDIR = _P(_tf.mkdtemp(prefix="spm_quick_"))
_quick.PATH = _QDIR / "quick_reports.json"
_quick.LAST_PATH = _QDIR / "last_selection.json"


def _fresh_serve(real):
    def serve(*a, **k):
        for p in (_quick.PATH, _quick.LAST_PATH):
            p.unlink(missing_ok=True)
        return real(*a, **k)
    return serve


from spm_report import web as _web  # noqa: E402
_web.serve = _fresh_serve(_web.serve)
