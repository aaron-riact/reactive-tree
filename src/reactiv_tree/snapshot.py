"""Snapshot / restore — plain-dict serialization with structural sharing.

``get_snapshot(node)`` recursively walks the tree and returns a plain
dict.  Nodes that appear multiple times in the tree (via identity) are
replaced with a ``{"$ref": "<uuid>"}`` stub on second encounter, giving
structural sharing for free.

``apply_snapshot(node, data, *, model_registry=None)`` restores field
values from a snapshot dict.  Children are recursively walked and, if
not found in the identity map, constructed using the ``Children`` field's
``factory`` (or the provided ``model_registry``).
"""

from __future__ import annotations

import typing
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from reactiv_tree.model import Model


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
                    child_snap = get_snapshot(child, seen=seen)
                    # Include $type when child class differs from
                    # the factory's return type (heterogeneous tree).
                    factory = getattr(field_desc, "factory", None)
                    if factory is not None:
                        factory_cls = factory()
                        if type(child) is not factory_cls:
                            child_snap["$type"] = type(child).__name__
                    kids.append(child_snap)
            result[name] = kids
        elif field_desc.kind in _FIELD_TYPES:
            value = _read_field(node, name)
            if field_desc.to_snapshot is not None:
                value = field_desc.to_snapshot(value)
            result[name] = value
        elif field_desc.kind == "submodel":
            sub = _read_field(node, name)
            if sub is not None:
                result[name] = get_snapshot(sub)
        # computed fields are not serialized — they are derived

    if uid is not None:
        result["uuid"] = uid

    # Per-model to_snapshot processor
    meta = getattr(type(node), 'Meta', None)
    if meta is not None:
        to_snapshot = getattr(meta, 'to_snapshot_processor', None)
        if to_snapshot is not None:
            result = to_snapshot(result, node)

    return result


def apply_snapshot(
    node: Any,
    data: dict[str, Any],
    *,
    model_registry: dict[str, type] | None = None,
) -> None:
    """Restore field values from a snapshot dict.

    Children are recursively walked.  If a child is not found in the
    identity map, it is constructed using the ``Children`` field's
    ``factory``, or the ``model_registry`` if provided (maps field name
    to model class).
    """
    # Per-model from_snapshot processor
    meta = getattr(type(node), 'Meta', None)
    if meta is not None:
        from_snapshot = getattr(meta, 'from_snapshot_processor', None)
        if from_snapshot is not None:
            data = from_snapshot(data)

    # First pass: set scalar fields and resolve/create child nodes.
    # Defer children-list assignment until all child subtrees exist.
    pending_children: dict[str, list[str]] = {}

    for name, value in data.items():
        field_desc = type(node)._fields.get(name)
        if field_desc is None:
            continue
        if field_desc.is_identifier or field_desc.kind in ("computed", "parent"):
            continue
        if field_desc.kind == "children":
            child_uuids = _apply_child_list(node, name, field_desc, value, model_registry)
            pending_children[name] = child_uuids
        elif field_desc.kind == "submodel":
            sub = _read_field(node, name)
            if sub is not None and isinstance(value, dict):
                apply_snapshot(sub, value, model_registry=model_registry)
        else:
            # Per-field from_snapshot processor
            if field_desc.from_snapshot is not None:
                value = field_desc.from_snapshot(value)
            setattr(node, name, value)

    # Second pass: assign children lists so all subtrees are in the
    # identity map before parent references are wired.
    for name, uuids in pending_children.items():
        setattr(node, name, uuids)


def _apply_child_list(
    parent: Any,
    field_name: str,
    field_desc: Any,
    child_data_list: list[dict[str, Any]],
    model_registry: dict[str, type] | None,
) -> list[str]:
    """Walk a list of child dicts, create/resolve each, return UUID list."""
    child_uuids: list[str] = []

    for child_data in child_data_list:
        # Handle structural sharing stub
        if "$ref" in child_data:
            uid = child_data["$ref"]
            child_uuids.append(uid)
            continue

        uid: str = child_data.get("uuid", "")
        if not uid:
            continue

        child = parent.resolve(uid)
        if child is None:
            # Need to construct a new node
            model_cls: type | None = None
            type_hint = child_data.get("$type")
            if type_hint is not None and model_registry is not None:
                model_cls = model_registry.get(type_hint)
            if model_cls is None:
                factory = getattr(field_desc, "factory", None)
                if factory is not None:
                    model_cls = factory()
            if model_cls is None:
                continue  # skip unresolvable children

            # Pass scalar fields to constructor, skip special fields
            _model_fields = getattr(model_cls, "_fields", {})
            scalar_kwargs = {
                k: v for k, v in child_data.items()
                if k != "uuid" and k in _model_fields
                and _model_fields[k].kind not in ("children", "computed", "parent")
            }
            child = model_cls(uuid=uid, **scalar_kwargs)

        child_uuids.append(uid)
        # Recurse into child's children (scalar fields already set via
        # constructor, but apply_snapshot handles the rest)
        apply_snapshot(child, child_data, model_registry=model_registry)

    return child_uuids


def _read_field(model: Any, name: str) -> Any:
    sig = getattr(model, "_signals", {}).get(name)
    if sig is not None:
        from reaktiv import untracked
        return untracked(lambda: sig.get())
    # Lazy scalar: check instance __dict__, then field default
    if name in model.__dict__:
        return model.__dict__[name]
    field_desc = type(model)._fields.get(name)
    if field_desc is not None:
        return field_desc.default
    return None
