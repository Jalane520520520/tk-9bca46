"""The classic password rule, checked wherever a new password is chosen (issue #41).

RULES is the one list: the server refuses by it, and the page's checklist is built
from it, so the two cannot disagree. A password set before the rule still logs in;
logging in does not check it."""

from __future__ import annotations

import re
from typing import List, Tuple

# (the words the checklist shows, the words in a refusal, the pattern that meets it)
RULES: Tuple[Tuple[str, str, str], ...] = (
    ("至少 8 位", "至少 8 位", r"^.{8,}$"),
    ("一个大写字母", "大写字母", r"[A-Z]"),
    ("一个小写字母", "小写字母", r"[a-z]"),
    ("一个数字", "数字", r"[0-9]"),
    ("一个符号，如 ? 或 !", "符号（如 ? 或 !）", r"[^A-Za-z0-9\s]"),
)


def missing(password: str) -> List[str]:
    """The refusal words of every rule the password does not meet yet."""
    return [
        short
        for _, short, pattern in RULES
        if not re.search(pattern, password, re.S)
    ]


def refusal(password: str) -> str:
    """What the page says when the password misses a rule; "" when it meets all."""
    gaps = missing(password)
    return f"密码还缺：{'、'.join(gaps)}" if gaps else ""
