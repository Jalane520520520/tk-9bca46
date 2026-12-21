"""Lines for the console window: the command-line tools and the server's start-up notes.

The windowed program has no console (sys.stdout and sys.stderr are None), so a line
there is dropped instead of failing."""

from __future__ import annotations

import sys


def say(text: str) -> None:
    """A line on standard output, flushed at once so it shows before a slow step."""
    _write(sys.stdout, text)


def say_error(text: str) -> None:
    """A line on standard error."""
    _write(sys.stderr, text)


def _write(stream, text: str) -> None:
    if stream is None:
        return
    stream.write(text + "\n")
    stream.flush()
