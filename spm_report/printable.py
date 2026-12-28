from __future__ import annotations

import dataclasses
import re
from typing import Optional

from spm_report.config import ReportConfig

_NOT_ALLOWED_IN_XML = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)


def printable(text: str) -> str:
    """python-docx refuses the characters XML 1.0 forbids with a ValueError."""
    return _NOT_ALLOWED_IN_XML.sub("", text)


def printed_config(
    cfg: ReportConfig, title_override: Optional[str]
) -> ReportConfig:
    return dataclasses.replace(
        cfg,
        title=printable(
            cfg.title if title_override is None else title_override
        ),
        limits=[printable(line) for line in cfg.limits],
    )
