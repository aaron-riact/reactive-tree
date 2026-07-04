"""Action batching and undo/redo.

An *action* groups multiple field mutations into one logical unit::

    with action(scene, "move robot"):
        node.position = (1, 2, 0)
        node.rotation = (0, 0, 45)
    # → single composite patch emitted
    # → action recorded in UndoManager

``UndoManager`` maintains a linear history of actions with their
forward and inverse patches.  Undo applies inverse patches in reverse
order; redo reapplies forward patches.
"""

from __future__ import annotations

import typing
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from reactiv_tree.patch import Patch, _default_serializer


# ── Action collector (thread-local) ──────────────────────────────────────────

import threading

_collector_local = threading.local()


def _get_collector() -> list[Patch] | None:
    return getattr(_collector_local, "buffer", None)


def _set_collector(buf: list[Patch] | None) -> None:
    _collector_local.buffer = buf


@contextmanager
def action(model: Any, label: str = "") -> Iterator[None]:
    """Group mutations into one atomic patch.

    Inside ``with action(...):``, patches are collected in a temporary
    buffer.  On exit, they are serialised and emitted as one batch.
    """
    outer = _get_collector()
    buf: list[Patch] = []
    _set_collector(buf)
    try:
        yield
    finally:
        _set_collector(outer)
        if buf:
            _flush_action(model, buf, label)


def collect_patch(p: Patch) -> None:
    """Called by Model._emit_patches when an action is active."""
    buf = _get_collector()
    if buf is not None:
        buf.append(p)


def _flush_action(model: Any, patches: list[Patch], label: str) -> None:
    """Emit a single composite patch and record in UndoManager.

    If a parent action is active, patches are forwarded upward instead
    of being emitted or recorded — only the outermost action produces
    output.
    """
    outer = _get_collector()
    if outer is not None:
        outer.extend(patches)
        return

    for handler, serializer in model._patch_handlers:
        if serializer is not None:
            handler(serializer.serialize(patches))
        else:
            handler(patches)

    inverse = [_invert(p) for p in reversed(patches)]
    um = _get_undo_manager(model)
    if um is not None:
        um.record(patches, inverse, label)


def _invert(p: Patch) -> Patch:
    return Patch(
        op="replace",
        uuid=p.uuid,
        field=p.field,
        old_value=p.new_value,
        new_value=p.old_value,
    )


# ── UndoManager ──────────────────────────────────────────────────────────────


@dataclass
class ActionRecord:
    patches: list[Patch]
    inverse_patches: list[Patch]
    label: str = ""


class UndoManager:
    """Linear undo/redo history.

    Stored as a list of ``ActionRecord`` with a cursor pointing at the
    current position.  Undo applies inverse patches; redo reapplies
    forward patches.
    """

    def __init__(self, model: Any) -> None:
        self._model = model
        self._history: list[ActionRecord] = []
        self._cursor: int = -1

    def record(
        self,
        patches: list[Patch],
        inverse_patches: list[Patch],
        label: str = "",
    ) -> None:
        self._history = self._history[: self._cursor + 1]
        self._history.append(ActionRecord(patches, inverse_patches, label))
        self._cursor = len(self._history) - 1

    def undo(self) -> list[Patch]:
        if self._cursor < 0:
            return []
        record = self._history[self._cursor]
        self._cursor -= 1
        _apply_patches(self._model, record.inverse_patches)
        return record.inverse_patches

    def redo(self) -> list[Patch]:
        if self._cursor + 1 >= len(self._history):
            return []
        record = self._history[self._cursor + 1]
        self._cursor += 1
        _apply_patches(self._model, record.patches)
        return record.patches

    @property
    def can_undo(self) -> bool:
        return self._cursor >= 0

    @property
    def can_redo(self) -> bool:
        return self._cursor + 1 < len(self._history)


def _apply_patches(model: Any, patches: list[Patch]) -> None:
    for p in patches:
        node = model.resolve(p.uuid)
        if node is None:
            continue
        sig = node._signals.get(p.field)
        if sig is not None:
            sig.set(p.new_value)


def _get_undo_manager(model: Any) -> UndoManager | None:
    return getattr(model, "_undo_manager", None)
