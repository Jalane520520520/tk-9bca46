"""Block commits that stage a text file over MAX_TOKENS.

Tokens are estimated as bytes / BYTES_PER_TOKEN. The message is written for a
coding agent: for each file it says where the weight is and how to split it.
"""

import argparse
import ast
import json
import posixpath
import re
import sys
from collections import defaultdict

import staged

MAX_TOKENS = 5000
BYTES_PER_TOKEN = 4
MAX_BYTES = MAX_TOKENS * BYTES_PER_TOKEN
LOCK_NAMES = {
    "uv.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "composer.lock",
}
# The course repo's rule (cohort-005-course, scripts/check-file-tokens.js): the
# only files exempt are those a tool writes that nobody edits by hand, and files
# that cannot be split. Paths are relative to the project folder; every entry
# needs a reason. Keep this list tiny: split everything else when you touch it.
GENERATED = {
    "requirements.txt": "written by `uv export` (hash lines; never edited)",
    "ci/app/requirements.txt": "build copy of requirements.txt",
}
GUIDED_FILES = 8
TOP_ITEMS = 8
TARGET_BYTES = MAX_BYTES * 3 // 4


def tokens(n_bytes):
    return -(-n_bytes // BYTES_PER_TOKEN)


def size_text(n_bytes):
    return f"{n_bytes:,} bytes (~{tokens(n_bytes):,} tokens)"


def is_lock_file(path):
    name = posixpath.basename(path)
    return name in LOCK_NAMES or name.endswith(".lock")


def is_exempt(path, prefix=""):
    """Lock files, and the few generated files named in GENERATED."""
    rel = path[len(prefix) + 1 :] if prefix else path
    return is_lock_file(path) or rel in GENERATED


def find_oversized(files, prefix=""):
    """Every staged text file over the limit, except the exempt ones."""
    sizes = staged.blob_sizes(
        [f.sha for f in files if not is_exempt(f.path, prefix)]
    )
    big = [f for f in files if sizes.get(f.sha, 0) > MAX_BYTES]
    blobs = staged.read_blobs([f.sha for f in big])
    return [
        (f.path, blobs[f.sha])
        for f in big
        if not staged.is_binary(blobs[f.sha])
    ]


def line_slices(text):
    lines = text.splitlines(keepends=True)

    def span(start, end):
        return sum(
            len(line.encode("utf-8", "replace"))
            for line in lines[start - 1 : end]
        )

    return lines, span


def item_line(label, start, end, n_bytes):  # noqa: PLR0913
    return f"- {label}: lines {start}-{end}, {size_text(n_bytes)}"


def python_items(text):
    lines, span = line_slices(text)
    tree = ast.parse(text)
    items = []
    for i, node in enumerate(tree.body):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if (
            i == 0
            and isinstance(node, ast.Expr)
            and isinstance(getattr(node, "value", None), ast.Constant)
        ):
            continue
        start = min(
            [node.lineno]
            + [d.lineno for d in getattr(node, "decorator_list", [])]
        )
        items.append(
            (
                describe(node),
                start,
                node.end_lineno,
                span(start, node.end_lineno),
                node,
            )
        )
    return items


def describe(node):
    if isinstance(node, ast.ClassDef):
        return f"class {node.name}"
    if isinstance(node, ast.AsyncFunctionDef):
        return f"async def {node.name}"
    if isinstance(node, ast.FunctionDef):
        return f"def {node.name}"
    targets = []
    if isinstance(node, ast.Assign):
        targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
    elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        targets = [node.target.id]
    if targets:
        return f"{', '.join(targets)} = ..."
    return f"top-level {type(node).__name__.lower()} block"


def class_method_lines(text, node):
    _lines, span = line_slices(text)
    methods = []
    for b in node.body:
        if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([b.lineno] + [d.lineno for d in b.decorator_list])
            methods.append(
                (b.name, start, b.end_lineno, span(start, b.end_lineno))
            )
    methods.sort(key=lambda m: -m[3])
    return [
        f"  {item_line(f'def {n}', s, e, b)}"
        for n, s, e, b in methods[:TOP_ITEMS]
    ]


def python_fallback_items(text):
    lines, span = line_slices(text)
    pattern = re.compile(r"^(class|def|async def)\s+(\w+)")
    starts = [
        (i + 1, f"{m.group(1)} {m.group(2)}")
        for i, line in enumerate(lines)
        if (m := pattern.match(line))
    ]
    items = []
    for k, (start, label) in enumerate(starts):
        end = starts[k + 1][0] - 1 if k + 1 < len(starts) else len(lines)
        items.append((label, start, end, span(start, end), None))
    return items


def name_groups(items):
    groups = defaultdict(list)
    for label, _s, _e, n_bytes, _node in items:
        name = label.split()[-1].lstrip("_")
        if label.startswith(("def ", "async def ", "class ")) and "_" in name:
            groups[name.split("_")[0].lower()].append(n_bytes)
    return {k: v for k, v in groups.items() if len(v) >= 3}


def is_test_path(path):
    parts = path.split("/")
    name = parts[-1]
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or "tests" in parts[:-1]
    )


def advise_python(path, data):
    text = data.decode("utf-8", errors="replace")
    out = []
    try:
        items = python_items(text)
    except SyntaxError as e:
        out.append(
            f"Python cannot parse this file (syntax error at line {e.lineno}: {e.msg}); "
            "the outline below is approximate. Fix the error as well."
        )
        items = python_fallback_items(text)
    biggest = sorted(items, key=lambda it: -it[3])[:TOP_ITEMS]
    out.append("Largest top-level items (move these first):")
    for label, start, end, n_bytes, node in biggest:
        extra = ""
        if is_test_path(path) and isinstance(node, ast.ClassDef):
            n_tests = sum(
                isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))
                and b.name.startswith("test")
                for b in node.body
            )
            extra = f", {n_tests} tests"
        out.append(item_line(label, start, end, n_bytes) + extra)
    for label, _start, _end, n_bytes, node in items:
        if n_bytes <= MAX_BYTES:
            continue
        out.append(
            f"{label} is over the limit alone, so moving it whole is not enough: "
            "split inside it (a class into smaller classes or mixins in separate modules; "
            "a long HTML, CSS or JS string into its own data file read at import)."
        )
        if isinstance(node, ast.ClassDef):
            out.append(f"Largest methods of {label}:")
            out += class_method_lines(text, node)
    groups = name_groups(items)
    if groups:
        listing = ", ".join(
            f"{k}_* ({len(v)} items, {sum(v):,} bytes)"
            for k, v in sorted(groups.items())
        )
        out.append(f"Name prefixes that suggest one module each: {listing}.")
    stem = posixpath.splitext(posixpath.basename(path))[0]
    n_parts = max(2, -(-sum(it[3] for it in items) // TARGET_BYTES))
    if is_test_path(path):
        out.append(
            f"Split by behaviour: roughly {n_parts} modules named {stem}_<behaviour>.py, "
            "one per TestCase class or per group of tests that exercise the same behaviour. "
            "Move shared fixtures and helpers into one helpers module (or conftest.py) "
            "that the new modules import."
        )
    else:
        out.append(
            f"Group the items into roughly {n_parts} new modules by responsibility "
            "(for example parsing, rendering, request handling, storage), each under the limit."
        )
        out.append(
            "Keep this module as a thin file that re-exports every public name "
            "(`from .new_module import name`, plus `__all__`) so existing imports keep working. "
            "Search for mock.patch(...) and string import targets that name this module; "
            "patching a moved name must now target the new module."
        )
    return out


def markdown_sections(text):
    lines = text.splitlines()
    fence = None
    heads = []
    for i, line in enumerate(lines, 1):
        marker = re.match(r"^\s*(```|~~~)", line)
        if marker:
            fence = (
                None if fence == marker.group(1) else (fence or marker.group(1))
            )
            continue
        if fence is None and (m := re.match(r"^(#{1,6})\s+(.*\S)", line)):
            heads.append((len(m.group(1)), line.strip(), i))
    return lines, heads


def advise_markdown(path, data):
    text = data.decode("utf-8", errors="replace")
    lines, heads = markdown_sections(text)
    levels = [h[0] for h in heads]
    level = next((lv for lv in (2, 1, 3, 4) if levels.count(lv) >= 2), None)
    out = []
    if level is None:
        out.append(
            "No repeated headings to split on; add headings first, then split by section."
        )
        return out
    cuts = [h for h in heads if h[0] == level]
    _lines, span = line_slices(text)
    sections = []
    for k, (_lv, title, start) in enumerate(cuts):
        end = cuts[k + 1][2] - 1 if k + 1 < len(cuts) else len(lines)
        sections.append((f'"{title}"', start, end, span(start, end), None))
    if cuts[0][2] > 1:
        sections.append(
            (
                "text before the first section",
                1,
                cuts[0][2] - 1,
                span(1, cuts[0][2] - 1),
                None,
            )
        )
    out.append(f"Largest sections (headings at level {level}):")
    for label, start, end, n_bytes, _ in sorted(sections, key=lambda s: -s[3])[
        :TOP_ITEMS
    ]:
        out.append(item_line(label, start, end, n_bytes))
    for label, _s, _e, n_bytes, _ in sections:
        if n_bytes > MAX_BYTES:
            out.append(
                f"{label} is over the limit alone: split it at the next heading level."
            )
    stem = posixpath.splitext(posixpath.basename(path))[0]
    out.append(
        f"Move each large section into its own file in a folder named {stem}/ and keep this "
        "file as a short index: one link and one summary line per section. "
        "Fix links that pointed at anchors in this file."
    )
    return out


def json_extent(value):
    return len(json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def advise_json(path, data):
    stem = posixpath.splitext(posixpath.basename(path))[0]
    try:
        value = json.loads(data.decode("utf-8"))
    except ValueError as e:
        return [
            f"This is not valid JSON ({e}); fix that first, then split by top-level key or by items."
        ]
    if isinstance(value, dict):
        sizes = sorted(
            ((k, json_extent(v)) for k, v in value.items()),
            key=lambda kv: -kv[1],
        )
        out = [f"{len(value)} top-level key(s); largest:"]
        out += [f"- {k}: {size_text(n)}" for k, n in sizes[:TOP_ITEMS]]
        out.append(
            f"Split into several JSON files by key group, for example {stem}/<key>.json for each "
            "large key, and make the code that loads this file read and merge them. "
            "Keep each file under the limit."
        )
        return out
    if isinstance(value, list) and value:
        total = json_extent(value)
        per_chunk = max(1, len(value) * TARGET_BYTES // max(total, 1))
        chunks = -(-len(value) // per_chunk)
        return [
            f"A list of {len(value)} items (~{total // len(value):,} bytes each).",
            f"Split into about {chunks} files of up to {per_chunk} items ({stem}_001.json, "
            f"{stem}_002.json, ...) and make the loader read them in order. "
            "If the items are generated or captured output, keep samples here and the rest elsewhere.",
        ]
    return [
        "Split the content into several smaller JSON files and load them together."
    ]


def advise_html(path, data):
    text = data.decode("utf-8", errors="replace")
    _lines, span = line_slices(text)
    blocks = []
    for m in re.finditer(
        r"<(script|style)\b[^>]*>(.*?)</\1\s*>", text, re.S | re.I
    ):
        start = text.count("\n", 0, m.start()) + 1
        end = text.count("\n", 0, m.end()) + 1
        blocks.append(
            (f"<{m.group(1).lower()}>", start, end, span(start, end), None)
        )
    stem = posixpath.splitext(posixpath.basename(path))[0]
    out = []
    if blocks:
        out.append("Inline blocks, largest first:")
        for label, start, end, n_bytes, _ in sorted(
            blocks, key=lambda b: -b[3]
        )[:TOP_ITEMS]:
            out.append(item_line(label, start, end, n_bytes))
    out.append(
        f"Move inline <style> blocks to {stem}.css and inline <script> blocks to {stem}.js "
        "(linked from the page), and cut repeated or separate page regions into partial "
        "templates or one HTML file per region. Check that every new file is under the limit."
    )
    return out


def top_level_blocks(text, pattern):
    lines, span = line_slices(text)
    starts = [
        (i + 1, m.group(1))
        for i, line in enumerate(lines)
        if (m := pattern.match(line))
    ]
    return [
        (
            name,
            start,
            (starts[k + 1][0] - 1 if k + 1 < len(starts) else len(lines)),
            span(
                start,
                starts[k + 1][0] - 1 if k + 1 < len(starts) else len(lines),
            ),
            None,
        )
        for k, (start, name) in enumerate(starts)
    ]


def advise_css(path, data):
    text = data.decode("utf-8", errors="replace")
    blocks = top_level_blocks(text, re.compile(r"^/\*+\s*(.*?)\s*\*+/\s*$"))
    out = []
    if blocks:
        out.append("Comment-headed sections, largest first:")
        for label, start, end, n_bytes, _ in sorted(
            blocks, key=lambda b: -b[3]
        )[:TOP_ITEMS]:
            out.append(item_line(label, start, end, n_bytes))
    out.append(
        "Split into one stylesheet per section or component (layout, forms, tables, ...) and "
        "pull them together with @import or several <link> tags; keep shared variables in one small file."
    )
    return out


def advise_script(path, data):
    text = data.decode("utf-8", errors="replace")
    pattern = re.compile(
        r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var)\s+(\w+)"
    )
    blocks = top_level_blocks(text, pattern)
    out = []
    if blocks:
        out.append("Top-level declarations, largest first:")
        for label, start, end, n_bytes, _ in sorted(
            blocks, key=lambda b: -b[3]
        )[:TOP_ITEMS]:
            out.append(item_line(label, start, end, n_bytes))
    out.append(
        "Move related functions into modules by responsibility, and keep this file as a thin one "
        "that re-exports them (`export * from './part.js'`) so importers do not change."
    )
    return out


def advise_other(path, data):
    return [
        "Split it by logical section (for SQL, per statement or per query group; for data, per "
        "record group) into several files in a folder, and keep this path as an index or loader "
        "if other code opens it."
    ]


ADVISERS = {
    ".py": advise_python,
    ".md": advise_markdown,
    ".json": advise_json,
    ".html": advise_html,
    ".htm": advise_html,
    ".css": advise_css,
    ".js": advise_script,
    ".mjs": advise_script,
    ".cjs": advise_script,
    ".ts": advise_script,
}

FOOTER = [
    "Split the file so every piece is under the limit. Do not get under it by deleting comments, "
    "minifying, joining lines or squeezing whitespace, and do not use `git commit --no-verify`.",
    "If a file is vendored (copied third-party code) or generated, do not edit or split it by "
    "hand: name it to the owner, who decides.",
    "The check reads the staged copy, so `git add` the new and changed files, then commit again.",
]


RULES = [
    "How to split, in plain words:",
    "- Split by what the code does, not by size. Give each piece a name that "
    "says its job.",
    "- Code that changes together stays together; code that shares little "
    "with the rest moves out.",
    "- Do not delete code, strip comments or squeeze lines to get under the "
    "limit.",
    "- Keep the public names importable from the old file, so callers and "
    "tests do not change.",
    "- Tests: split by the behaviour under test; shared helpers go into one "
    "support file.",
    "- Data, notes and generated pages: split them by topic into smaller files.",
    "Each file below shows its largest parts with line numbers.",
]


def report(offenders):
    offenders = sorted(offenders, key=lambda o: -len(o[1]))
    n = len(offenders)
    staged.say(
        f"pre-commit blocked: {n} file{'s' if n != 1 else ''} over the size limit of "
        f"{MAX_TOKENS:,} tokens ({MAX_BYTES:,} bytes; tokens are estimated as bytes / {BYTES_PER_TOKEN})."
    )
    staged.say("")
    for line in RULES:
        staged.say(line)
    for i, (path, data) in enumerate(offenders, 1):
        staged.say("")
        staged.say(f"{i}. {path}")
        staged.say(
            f"   Size: about {tokens(len(data)):,} tokens ({len(data):,} bytes). "
            f"Limit: {MAX_TOKENS:,} tokens ({MAX_BYTES:,} bytes)."
        )
        if i > GUIDED_FILES:
            continue
        adviser = ADVISERS.get(
            posixpath.splitext(path)[1].lower(), advise_other
        )
        staged.say("   How to split it:")
        for line in adviser(path, data):
            staged.say("   " + line)
    if n > GUIDED_FILES:
        staged.say("")
        staged.say(
            f"Splitting guidance is shown for the {GUIDED_FILES} largest of the {n} files; "
            "apply the same approach to the rest."
        )
    staged.say("")
    for line in FOOTER:
        staged.say(line)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--tracked",
        action="store_true",
        help="audit every tracked file instead of the staged ones",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="with --tracked: print only name and size",
    )
    args = parser.parse_args(argv)
    top = staged.repo_top()
    prefix = staged.project_prefix(top)
    files = staged.staged_files(top, prefix, tracked=args.tracked)
    offenders = find_oversized(files, prefix)
    if not offenders:
        return 0
    if args.list:
        for path, data in sorted(offenders):
            print(f"{len(data)}\t{path}")
        return 1
    report(offenders)
    return 1


if __name__ == "__main__":
    sys.exit(main())
