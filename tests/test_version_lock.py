import re
from pathlib import Path

from spm_report._version import __version__

DEAL = Path(__file__).resolve().parents[1]


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_ci_copy_matches():
    for name in ("spm_report/_version.py", "requirements.txt"):
        assert (DEAL / name).read_bytes() == (
            DEAL / "ci" / "app" / name
        ).read_bytes(), name


def test_every_requirement_is_pinned_with_hash():
    text = (DEAL / "requirements.txt").read_text("ascii").replace("\\\n", " ")
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines and all(
        "==" in line and "--hash=sha256:" in line for line in lines
    )
