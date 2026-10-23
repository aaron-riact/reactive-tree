"""Patch generation and pluggable diff serializers.

Every field mutation on a ``Model`` produces one or more ``Patch``
objects.  Patches are collected, serialized to the user's chosen format
(e.g. JSON Patch / JSON Merge Patch / Tupleo custom diff), and emitted
to subscribers.

Default serialiser: JSON Patch (RFC 6902).
"""

from __future__ import annotations

import typing
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from reactiv_tree.signals import peek


# ── Internal patch representation ───────────────────────────────────────────

@dataclass
class Patch:
    """A single atomic change to a model field.

    This is the internal representation — serialised to the subscriber's
    chosen format before emission.
    """
    op: str           # "replace" | "add" | "remove" | "delete"
    uuid: str         # node UUID
    field: str        # field name
    old_value: Any = None  # read before change
    new_value: Any = None  # value after change


# ── Pluggable serialiser protocol ───────────────────────────────────────────

class PatchSerializer(Protocol):
    """Serialises a list of ``Patch`` objects to the subscriber's format."""

    def serialize(self, patches: list[Patch]) -> Any: ...


# ── Built-in serialisers ────────────────────────────────────────────────────

class JsonPatchSerializer:
    """RFC 6902 JSON Patch format.

    Each patch becomes::

        {"op": "replace", "path": "/uuid/<id>/<field>", "value": <new_value>}
    """

    def serialize(self, patches: list[Patch]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for p in patches:
            if p.op == "replace":
                result.append({
                    "op": "replace",
                    "path": f"/uuid/{p.uuid}/{p.field}",
                    "value": p.new_value,
                })
            elif p.op in ("add", "remove"):
                result.append({
                    "op": p.op,
                    "path": f"/uuid/{p.uuid}/{p.field}",
                })
        return result


class JsonMergePatchSerializer:
    """RFC 7396 JSON Merge Patch — emits a partial dict.

    All changes are folded into a single dict keyed by ``field``.
    Note: this does NOT produce a tree-structured merge patch (yet).
    """

    def serialize(self, patches: list[Patch]) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        for p in patches:
            if p.op == "replace":
                merged[p.field] = p.new_value
        return merged


# ── Default serializer (module-level) ───────────────────────────────────────

_default_serializer: PatchSerializer = JsonPatchSerializer()


def set_default_serializer(serializer: PatchSerializer) -> None:
    """Override the default serialiser globally."""
    global _default_serializer
    _default_serializer = serializer


# ── Patch construction helpers ──────────────────────────────────────────────

def emit_set_field(
    model: Any,
    field_name: str,
    old_value: Any,
    new_value: Any,
) -> list[Patch]:
    """Build a patch for a field change."""
    uid = _model_uuid(model)
    if uid is None:
        return []
    return [Patch(op="replace", uuid=uid, field=field_name,
                  old_value=old_value, new_value=new_value)]


def emit_delete(model: Any) -> list[Patch]:
    """Build a patch for node deletion."""
    uid = _model_uuid(model)
    if uid is None:
        return []
    return [Patch(op="delete", uuid=uid, field="")]


def emit_add_child(model: Any, field_name: str, child_uuid: str) -> list[Patch]:
    """Build a patch for adding a child to a Children list.

    ``child_uuid`` is the UUID of the child being added.
    """
    uid = _model_uuid(model)
    if uid is None:
        return []
    return [Patch(op="add", uuid=uid, field=field_name, new_value=child_uuid)]


def emit_remove_child(model: Any, field_name: str, child_uuid: str) -> list[Patch]:
    """Build a patch for removing a child from a Children list.

    ``child_uuid`` is the UUID of the child being removed.
    """
    uid = _model_uuid(model)
    if uid is None:
        return []
    return [Patch(op="remove", uuid=uid, field=field_name, old_value=child_uuid)]


def _model_uuid(model: Any) -> str | None:
    sig = getattr(model, "_signals", {}).get("uuid")
    if sig is not None:
        return peek(sig)
    # Submodel: use parent's UUID
    parent = getattr(model, '_submodel_parent', None)
    if parent is not None:
        return parent._my_uuid()
    return None
