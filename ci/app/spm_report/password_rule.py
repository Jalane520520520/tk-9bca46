"""The classic password rule, checked wherever a new password is chosen (issue #41).

RULES is the one list: the program refuses by it, and the page's checklist runs the
same patterns. A password set before the rule still logs in; logging in does not
check it."""

from __future__ import annotations

import re
import string
from typing import List, NamedTuple

MIN_LENGTH = 8
SYMBOLS = string.punctuation


def _character_class(characters: str) -> str:
    """A regex class of exactly `characters`, read the same by Python and by a
    browser's RegExp with the 'u' flag."""
    escaped = "".join("\\" + c if c in "\\]^-" else c for c in characters)
    return f"[{escaped}]"


class Rule(NamedTuple):
    label: str
    short: str
    pattern: str


RULES = (
    Rule(
        f"至少 {MIN_LENGTH} 位",
        f"至少 {MIN_LENGTH} 位",
        rf"^.{{{MIN_LENGTH},}}$",
    ),
    Rule("一个大写字母", "大写字母", r"[A-Z]"),
    Rule("一个小写字母", "小写字母", r"[a-z]"),
    Rule("一个数字", "数字", r"[0-9]"),
    Rule("一个符号，如 ? 或 !", "符号（如 ? 或 !）", _character_class(SYMBOLS)),
)


class WeakPassword(ValueError):
    """A new password misses a rule; the message names what it misses."""


def missing(password: str) -> List[str]:
    """The refusal words of every rule the password does not meet yet."""
    return [r.short for r in RULES if not re.search(r.pattern, password, re.S)]


def check(password: str) -> None:
    """Raises WeakPassword, naming what is missing, unless all rules are met."""
    gaps = missing(password)
    if not gaps:
        return
    length = [g for g in gaps if g == RULES[0].short]
    kinds = [g for g in gaps if g != RULES[0].short]
    parts = length + ([f"含{'、'.join(kinds)}"] if kinds else [])
    raise WeakPassword(f"密码不符合要求：{'，'.join(parts)}")
