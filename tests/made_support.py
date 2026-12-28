from pathlib import Path
from unittest import mock

from spm_report import web_state
from spm_report.made_files import register_made


def made_by_the_app(case, *paths):
    """Register `paths` as files the app made, for the length of one test."""
    patcher = mock.patch.dict(web_state.STATE)
    patcher.start()
    case.addCleanup(patcher.stop)
    for path in paths:
        register_made(Path(path), "admin")
