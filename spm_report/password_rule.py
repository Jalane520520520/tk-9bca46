"""The classic password rule, checked wherever a new password is chosen (issue #41).

RULES is the one list: the program refuses by it, and the page's checklist is built
from it. Each rule carries the same test twice, once for Python and once for the page's
script, because the two regex dialects differ (Unicode letter classes, how a character
is counted); tests/test_password_checklist.py types the same passwords into both. A
password set before the rule still logs in; logging in does not check it."""

from __future__ import annotations

import re
from typing import NamedTuple

MIN_LENGTH = 8


class Rule(NamedTuple):
    label: str  # a line of the checklist under the box
    short: str  # its words in a refusal
    pattern: str  # Python, searched with re.S
    page_pattern: str  # the page's script, flags "su"


RULES = (
    Rule(
        f"至少 {MIN_LENGTH} 位",
        f"至少 {MIN_LENGTH} 位",
        rf"^.{{{MIN_LENGTH},}}$",
        rf"^.{{{MIN_LENGTH},}}$",
    ),
    Rule("一个大写字母", "大写字母", r"[A-Z]", r"[A-Z]"),
    Rule("一个小写字母", "小写字母", r"[a-z]", r"[a-z]"),
    Rule("一个数字", "数字", r"[0-9]", r"[0-9]"),
    # A symbol is neither a letter of any language, nor a digit, nor a space: ! ? - _
    # and the full-width ！？ count, 中 and é do not.
    Rule(
        "一个符号，如 ? 或 !",
        "符号（如 ? 或 !）",
        r"[^\w\s]|_",
        r"[^\p{L}\p{N}\s]",
    ),
)


class WeakPassword(ValueError):
    """A new password misses a rule; the message names what it misses."""


def missing(password: str) -> list[str]:
    """The refusal words of every rule the password does not meet yet."""
    return [
        r.short for r in RULES if not re.search(r.pattern, password, re.DOTALL)
    ]


def check(password: str) -> None:
    """Raises WeakPassword, naming what is missing, unless all rules are met."""
    gaps = missing(password)
    if not gaps:
        return
    length = [g for g in gaps if g == RULES[0].short]
    kinds = [g for g in gaps if g != RULES[0].short]
    parts = length + ([f"含{'、'.join(kinds)}"] if kinds else [])
    raise WeakPassword(f"密码不符合要求：{'，'.join(parts)}")
