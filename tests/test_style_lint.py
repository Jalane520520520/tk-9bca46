import ast
import os
import pathlib
import re
import warnings

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGE = pathlib.Path(os.environ.get("APP_DIR", ROOT / "spm_report"))


def parse_quietly(text: str) -> ast.AST:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(text)


def page_text() -> str:
    out = []
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(parse_quietly(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                out.append(node.value)
    return "\n".join(out)


TEXT = page_text()


def n(rx: str, flags: int = re.IGNORECASE) -> int:
    return len(re.findall(rx, TEXT, flags))


def img_without_alt() -> int:
    return len(
        [
            t
            for t in re.findall(r"<img\b[^>]*>", TEXT, re.IGNORECASE)
            if "alt" not in t.lower()
        ]
    )


def inputs_without_a_label() -> int:
    visible = [
        t
        for t in re.findall(r"<input\b[^>]*>", TEXT, re.IGNORECASE)
        if "hidden" not in t.lower()
    ]
    return max(len(visible) - n(r"<label\b") - n(r"aria-label"), 0)


def blank_target_without_rel() -> int:
    tags = re.findall(
        r"<a\b[^>]*target\s*=\s*['\"]?_blank[^>]*>", TEXT, re.IGNORECASE
    )
    return len([t for t in tags if "noopener" not in t])


CHECKS = {
    "img without alt": (img_without_alt, 1),
    "visible inputs without a label": (inputs_without_a_label, 8),
    "clickable div or span": (lambda: n(r"<(div|span)\b[^>]*onclick"), 0),
    "positive tabindex": (lambda: n(r"tabindex\s*=\s*['\"]?[1-9]"), 0),
    "target=_blank without rel": (blank_target_without_rel, 0),
    "outline removed": (lambda: n(r"outline\s*:\s*(none|0)\b"), 2),
    "inline style attribute": (lambda: n(r"\bstyle\s*="), 25),
    "select *": (lambda: n(r"select\s+\*"), 0),
    "console.log": (lambda: n(r"console\.log"), 0),
    "colour literals outside one palette": (
        lambda: len(re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", TEXT)),
        145,
    ),
}


@pytest.mark.parametrize("name", CHECKS)
def test_page_rule(name):
    count, baseline = CHECKS[name]
    assert count() <= baseline, f"{name}: {count()} found, baseline {baseline}"
