"""Patch interception middleware pipeline.

Middleware runs before patches reach subscribers, the action collector,
or the undo recorder.  Each middleware can inspect, transform, or
suppress individual patches.

Typical use::

    from reactiv_tree.middleware import suppress_field

    model.add_middleware(suppress_field("_internal"))
"""

from __future__ import annotations

import typing
from typing import Any, Protocol

from reactiv_tree.patch import Patch


if typing.TYPE_CHECKING:
    from reactiv_tree.model import Model


class MiddlewareFn(Protocol):
    """A function that intercepts a single patch.

    ``model`` is the model instance that generated the patch.

    Return the (possibly modified) ``Patch`` to let it through, or
    ``None`` to suppress it entirely.
    """

    def __call__(self, patch: Patch, *, model: Model) -> Patch | None: ...


# ── Built-in middleware factories ─────────────────────────────────────────


def suppress_field(field_name: str) -> MiddlewareFn:
    """Suppress patches for a specific field name.

    Useful for internal or derived fields that should not trigger
    side effects in subscribers::

        model.add_middleware(suppress_field("_internal_counter"))
    """
    def middleware(patch: Patch, *, model: Model) -> Patch | None:
        if patch.field == field_name:
            return None
        return patch
    return middleware


def suppress_kind(kind: str) -> MiddlewareFn:
    """Suppress patches with a specific operation kind.

    ``kind`` matches ``Patch.op`` (e.g. ``"replace"``, ``"delete"``)::

        model.add_middleware(suppress_kind("delete"))
    """
    def middleware(patch: Patch, *, model: Model) -> Patch | None:
        if patch.op == kind:
            return None
        return patch
    return middleware
