"""When the set of models a write must notify may have changed.

A write notifies the ancestors that have patch handlers or middleware.
Each model caches that list against ``version()``; anything that can
change it -- a parent link, the identity map, a new handler or
middleware -- calls ``changed()``.
"""

from __future__ import annotations

_version = 0


def changed() -> None:
    global _version
    _version += 1


def version() -> int:
    return _version
