from __future__ import annotations

import re
from typing import List, NamedTuple

MIN_LENGTH = 8


class Rule(NamedTuple):
    label: str
    short: str
    pattern: str
    page_pattern: str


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
    Rule(
        "一个符号，如 ? 或 !",
        "符号（如 ? 或 !）",
        r"[^\w\s]|_",
        r"[^\p{L}\p{N}\s]",
    ),
)


class WeakPassword(ValueError):
    pass


def missing(password: str) -> List[str]:
    return [r.short for r in RULES if not re.search(r.pattern, password, re.S)]


def check(password: str) -> None:
    gaps = missing(password)
    if not gaps:
        return
    length = [g for g in gaps if g == RULES[0].short]
    kinds = [g for g in gaps if g != RULES[0].short]
    parts = length + ([f"含{'、'.join(kinds)}"] if kinds else [])
    raise WeakPassword(f"密码不符合要求：{'，'.join(parts)}")
