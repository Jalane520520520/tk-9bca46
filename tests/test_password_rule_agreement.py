import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from spm_report import password_rule, web_password_js

PAGE_VERDICTS = """
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const rules = input.patterns.map((p) => new RegExp(p, input.flags));
const unmet = input.passwords.map((pw) =>
  input.labels.filter((label, i) => !rules[i].test(pw)));
process.stdout.write(JSON.stringify(unmet));
"""

SAMPLES = (
    "",
    "abc",
    "abc123456",
    "Factory-2026",
    "Ab1!😀😀",
    "Abcdefg1中",
    "Abcdefg1é",
    "Abcdefg1！",
    "Abcdefg1？",
    "Abcdefg1，",
    "Abcdefg1 ",
    "Abcdefg1\t",
    "Abcdefg1\x1c",
    "Abcdefg1\x85",
    "Abcdefg1\ufeff",
    "Abcdefg1\u200d",
    "Abcdefg1e\u0301",
    "Abcdefg1‿",
    "Abcdefg1²",
    "Abc\n1234!",
    "Ab1!\n\n\n\n",
)
OUTSIDE_THE_SWEEP = (0x20000, 0x2FFFF, 0x30000, 0xE0001, 0xF0000, 0x10FFFF)


def every_character_after_a_strong_start():
    code_points = [*range(0x20000), *OUTSIDE_THE_SWEEP]
    return [
        "Abcdefg1" + chr(c) for c in code_points if not 0xD800 <= c < 0xE000
    ]


class _Checklist(HTMLParser):
    def __init__(self):
        super().__init__()
        self.patterns = []
        self.labels = []
        self.flags = None
        self._in_item = False

    def handle_starttag(self, tag, attrs):
        if tag == "ul":
            self.flags = dict(attrs)["data-flags"]
        if tag == "li":
            self.patterns.append(dict(attrs)["data-re"])
            self._in_item = True

    def handle_data(self, data):
        if self._in_item:
            self.labels.append(data)
            self._in_item = False


def page_unmet(passwords):
    page = _Checklist()
    page.feed(web_password_js.checklist("new"))
    node = shutil.which("node")
    if node is None:
        raise RuntimeError(
            "the page's rule runs in Node, and node is not on PATH"
        )
    sent = {
        "patterns": page.patterns,
        "labels": page.labels,
        "flags": page.flags,
        "passwords": passwords,
    }
    done = subprocess.run(
        [node, "-e", PAGE_VERDICTS],
        input=json.dumps(sent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=120,
    )
    return json.loads(done.stdout)


def server_unmet(password):
    label_of = {r.short: r.label for r in password_rule.RULES}
    return [label_of[short] for short in password_rule.missing(password)]


class ThePageAndTheServerAgree(unittest.TestCase):
    def assert_same_verdicts(self, passwords):
        page = page_unmet(passwords)
        self.assertEqual(len(page), len(passwords))
        disagree = [
            (pw, server, seen)
            for pw, seen in zip(passwords, page)
            if (server := server_unmet(pw)) != seen
        ]
        self.assertEqual(disagree[:10], [], f"{len(disagree)} disagree")

    def test_the_sample_passwords_get_the_same_verdict(self):
        self.assert_same_verdicts(list(SAMPLES))

    def test_every_character_gets_the_same_verdict(self):
        self.assert_same_verdicts(every_character_after_a_strong_start())


class WhatCountsAsASymbol(unittest.TestCase):
    def test_the_symbols_are_the_32_ascii_special_characters(self):
        self.assertEqual(
            password_rule.SYMBOLS, "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
        )

    def test_every_symbol_meets_the_rule(self):
        for symbol in password_rule.SYMBOLS:
            self.assertEqual(
                password_rule.missing("Abcdefg1" + symbol), [], symbol
            )

    def test_nothing_outside_the_list_meets_the_symbol_rule(self):
        symbol_rule = password_rule.RULES[-1].short
        for password in every_character_after_a_strong_start():
            if password[-1] not in password_rule.SYMBOLS:
                self.assertIn(
                    symbol_rule, password_rule.missing(password), password
                )


if __name__ == "__main__":
    unittest.main()
