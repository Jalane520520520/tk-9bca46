from __future__ import annotations

import sys


def say(text: str) -> None:
    _write(sys.stdout, text)


def say_error(text: str) -> None:
    _write(sys.stderr, text)


def _write(stream, text: str) -> None:
    if stream is None:
        return
    stream.write(text + "\n")
    stream.flush()
