"""Reading a reaktiv signal off the dependency graph."""

from __future__ import annotations

from typing import Any


def peek(sig: Any) -> Any:
    """A signal's value, read without registering a dependency.

    reaktiv's ``untracked()`` costs about 850 ns against 500 ns for a
    tracked ``get()``; the write path reads a few signals per write, so it
    reads the value reaktiv keeps instead.
    """
    return sig._value
