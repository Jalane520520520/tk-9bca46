from __future__ import annotations

import dataclasses
import re
from typing import Optional

from spm_report.config import ReportConfig

_NOT_ALLOWED_IN_XML = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)


def printable(text: str) -> str:
    """`text` without the characters XML 1.0 forbids: python-docx refuses them
    with a ValueError, so a control character in a name from the database
    would stop the whole Report."""
    return _NOT_ALLOWED_IN_XML.sub("", text)


def printable_config(cfg: ReportConfig, title: Optional[str]) -> ReportConfig:
    """`cfg` with the Report's title (`title` when given) and limit lines made
    printable."""
    return dataclasses.replace(
        cfg,
        title=printable(cfg.title if title is None else title),
        limits=[printable(line) for line in cfg.limits],
    )
