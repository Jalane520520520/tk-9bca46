"""Property tests (Hypothesis): inputs nobody wrote by hand.

The profile is chosen with HYPOTHESIS_PROFILE: "dev" (default, 50 examples) or
"ci" (500 examples). A failing example is saved under .hypothesis/ (git-ignored)
and replayed first on the next run.
"""

import datetime
import math
import os

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from spm_report import decode
from spm_report.quick import parse_day
from spm_report.web_form import show_day
from tests.records import record

settings.register_profile(
    "ci",
    max_examples=500,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("dev", max_examples=50, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))

SAMPLE_VALUES = {"RPM": 1500.0, "HDm": 12.5, "HDc": 3.25}
SAMPLE_BYTES = record(decode.SHOCK, "HD", SAMPLE_VALUES)


@given(st.dates(min_value=datetime.date(1900, 1, 1)))
def test_date_round_trip(d):
    assert parse_day(show_day(d.isoformat())) == d
    assert parse_day(d.strftime("%Y%m%d")) == d


@given(st.text(max_size=40))
def test_date_parser_never_raises(text):
    parse_day(text)


@given(st.binary(max_size=400))
def test_decoder_never_raises_and_returns_finite_numbers(data):
    out = decode.decode_symcache(data)
    assert isinstance(out, dict)
    assert all(math.isfinite(v) for v in out.values())


@given(st.integers(0, len(SAMPLE_BYTES) - 1), st.integers(0, 255))
def test_one_flipped_byte_never_breaks_the_decoder(position, value):
    damaged = (
        SAMPLE_BYTES[:position] + bytes([value]) + SAMPLE_BYTES[position + 1 :]
    )
    out = decode.decode_symcache(damaged)
    assert all(math.isfinite(v) for v in out.values())


def test_sample_decodes():
    assert decode.decode_symcache(SAMPLE_BYTES) == SAMPLE_VALUES
