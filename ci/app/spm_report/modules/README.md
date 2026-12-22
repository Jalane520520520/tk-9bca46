# Modules

Each folder in `spm_report/modules/` is a **deep module**: a lot of behaviour behind a small interface.

```
spm_report/modules/
  <name>/
    __init__.py     ← empty: it only makes the folder importable.
    report.py       ← an entry point (public). Import this from outside.
    settings.py     ← another entry point. A module may expose several.
    _lib/           ← implementation: private, free to import each other.
tests/modules/
  <name>/           ← its tests + fixtures, through the entry points.
```

To start a module, copy this shape:

```python
# spm_report/modules/greeting/_lib/words.py
def polite(name):
    return f"{name.strip()}，您好"


# spm_report/modules/greeting/greet.py
from spm_report.modules.greeting._lib.words import polite


def greet(name):
    """The greeting for one person."""
    return polite(name)


# tests/modules/greeting/test_greet.py
from spm_report.modules.greeting.greet import greet


def test_a_name_with_spaces_is_greeted_cleanly():
    assert greet(" 客户 ") == "客户，您好"
```

**Import only through a module's entry points (its root files).** Anything in a folder or file whose name starts with `_` is private. Put implementation in `_lib/`: the underscore is what the check looks for.

**Don't write barrel files.** Expose several small entry points instead of re-exporting everything through one `__init__.py`.

## The rules

Enforced by import-linter (`.importlinter`), in the pre-commit hook and in CI. Run `lint-imports` from the repo root.

1. **Entry-point boundary.** Code outside a module (web routes, renderers, other modules) imports only that module's root files, never anything in `_lib/`.
2. **Intra-module freedom.** A module's own files import each other freely.
3. **Tests through the entry points.** Files in `tests/` import a module's entry points, never its `_lib/`. Tests stay out of `spm_report/` because the build ships every Python file in it to the client.
4. **No cycles.** Modules do not import each other in a circle.

Modules are flat: one level of folders under `spm_report/modules/`. A module may not contain another module.

After a change here, run `bash scripts/sync-build-copy.sh`: `ci/app` holds a copy and a test compares the two.
