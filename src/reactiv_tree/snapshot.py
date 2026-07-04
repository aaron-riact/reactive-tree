"""Snapshot / restore — plain-dict serialization with structural sharing.

``get_snapshot(node)`` recursively walks the tree and returns a plain
dict.  Nodes that appear multiple times in the tree (via identity) are
replaced with a ``{"$ref": "<uuid>"}`` stub on second encounter, giving
structural sharing for free.

``apply_snapshot(node, data)`` restores field values from a snapshot dict.
"""

from __future__ import annotations

import typing
from typing import Any


_FIELD_TYPES = frozenset({
    "string", "int", "float", "bool",
    "tuple", "enum", "identifier", "parent",
})


def get_snapshot(
    node: Any,
    *,
    seen: set[str] | None = None,
) -> dict[str, Any]:
    """Build a plain-dict snapshot of *node* and its subtree.

    Structural sharing: if a UUID is encountered a second time, it is
    replaced with ``{"$ref": "<uuid>"}`` in the parent's children list.
    The canonical node dict appears at the first occurrence.
    """
    if seen is None:
        seen = set()

    uid = _read_field(node, "uuid")
    result: dict[str, Any] = {}

    for name, field_desc in type(node)._fields.items():
        if field_desc.kind == "children":
            child_uuids: list[str] = _read_field(node, name)
            kids: list[dict[str, Any]] = []
            for cid in child_uuids:
                child = node.resolve(cid) if cid else None
                if child is None:
                    kids.append({"$ref": cid})  # dangling ref
                elif cid in seen:
                    kids.append({"$ref": cid})
                else:
                    seen.add(cid)
                    kids.append(get_snapshot(child, seen=seen))
            result[name] = kids
        elif field_desc.kind in _FIELD_TYPES:
            result[name] = _read_field(node, name)
        # computed fields are not serialized — they are derived

    if uid is not None:
        result["uuid"] = uid
    return result


def apply_snapshot(node: Any, data: dict[str, Any]) -> None:
    """Restore field values from a snapshot dict.

    Does NOT walk children — children are restored separately by the
    caller (or recreated from the IdentityMap).
    """
    for name, value in data.items():
        field_desc = type(node)._fields.get(name)
        if field_desc is None:
            continue
        if field_desc.kind == "children":
            continue  # children handled separately
        if field_desc.kind == "computed":
            continue
        if field_desc.kind == "parent":
            continue
        setattr(node, name, value)


def _read_field(model: Any, name: str) -> Any:
    sig = getattr(model, "_signals", {}).get(name)
    if sig is None:
        return None
    from reaktiv import untracked
    return untracked(lambda: sig.get())
