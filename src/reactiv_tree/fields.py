"""Field descriptors for ``Model`` subclasses.

All field types::

    field.String(default="")
    field.Int(default=0)
    field.Float(default=0.0)
    field.Bool(default=True)
    field.Tuple(default=())
    field.Enum(choices=["a", "b"])
    field.identifier()               # primary key — immutable after init
    field.Children(factory)          # list of child UUIDs
    field.computed(fn)               # derived value — reaktiv Computed
    field.SubModel(factory)          # embedded sub-model instance
"""

from __future__ import annotations

import typing
from typing import Any, Callable

from reaktiv import Signal

from reactiv_tree import listeners
from reactiv_tree.patch import emit_set_field
from reactiv_tree.signals import peek


if typing.TYPE_CHECKING:
    pass


class Field:
    """Descriptor for a single model field backed by a reaktiv Signal."""

    def __init__(
        self,
        default: Any = None,
        *,
        kind: str = "scalar",
        is_identifier: bool = False,
        equal: Callable[[Any, Any], bool] | None = None,
        factory: Callable[[], type] | None = None,
        compute_fn: Callable[[Any], Any] | None = None,
        choices: list[str] | None = None,
        from_snapshot: Callable[[Any], Any] | None = None,
        to_snapshot: Callable[[Any], Any] | None = None,
    ) -> None:
        self.default = default
        self.kind = kind
        self.is_identifier = is_identifier
        self.equal = equal
        self.factory = factory
        self.compute_fn = compute_fn
        self.choices = choices
        self.from_snapshot = from_snapshot
        self.to_snapshot = to_snapshot

    def with_snapshot_processor(
        self,
        *,
        from_snapshot: Callable[[Any], Any] | None = None,
        to_snapshot: Callable[[Any], Any] | None = None,
    ) -> Field:
        """Return a copy of this field with snapshot processors attached.

        ``from_snapshot`` transforms values when loading from a snapshot.
        ``to_snapshot`` transforms values when dumping to a snapshot.
        """
        new = Field(
            default=self.default,
            kind=self.kind,
            is_identifier=self.is_identifier,
            equal=self.equal,
            factory=self.factory,
            compute_fn=self.compute_fn,
            choices=self.choices,
            from_snapshot=from_snapshot or self.from_snapshot,
            to_snapshot=to_snapshot or self.to_snapshot,
        )
        return new

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        if obj is None:
            return self
        sig = obj._signals.get(self.name)
        if sig is not None:
            val = sig.get()
            if self.kind == "children":
                return [obj.resolve(uid) for uid in val if obj.resolve(uid) is not None]
            return val
        # Lazy scalar: check instance __dict__ (set via object.__setattr__)
        if self.name in obj.__dict__:
            return obj.__dict__[self.name]
        return self.default

    def __set__(self, obj: Any, value: Any) -> None:
        if self.is_identifier:
            msg = f"Field {self.name!r} is an identifier and cannot be changed"
            raise AttributeError(msg)
        if self.kind == "computed":
            msg = f"Field {self.name!r} is computed and cannot be set directly"
            raise AttributeError(msg)
        if self.kind == "parent":
            msg = f"Field {self.name!r} is auto-populated and cannot be set directly"
            raise AttributeError(msg)
        if self.kind == "submodel":
            current = self.__get__(obj)
            if current is not None:
                _copy_fields(current, value)
            return
        if self.kind == "enum" and self.choices is not None and value not in self.choices:
            msg = f"Value {value!r} not in choices {self.choices}"
            raise ValueError(msg)
        sig = obj._signals.get(self.name)
        if sig is None:
            if self.kind in ("string", "int", "float", "bool", "tuple", "enum"):
                # Lazy init: create signal from stored value
                old = obj.__dict__.get(self.name, self.default)
                sig = Signal(old, equal=self.equal)
                obj._signals[self.name] = sig
                if self.name in obj.__dict__:
                    del obj.__dict__[self.name]
            else:
                object.__setattr__(obj, self.name, value)
                return
        if self.kind == "children":
            value = _to_uuid_list(value)
        # Peeked: a write inside an effect must not make the effect depend
        # on the field it writes.
        old = peek(sig)
        if old is value:
            return
        sig.set(value)
        patches = emit_set_field(obj, self.name, old, value)
        if patches:
            obj._emit_patches(patches)
        # Sync parent back-references when children list changes
        if self.kind == "children":
            _sync_parent_refs(obj, old, value)


# ── Scalar fields ────────────────────────────────────────────────────────────


def String(default: str = "") -> Field:
    return Field(default, kind="string")


def Int(default: int = 0) -> Field:
    return Field(default, kind="int")


def Float(default: float = 0.0) -> Field:
    return Field(default, kind="float")


def Bool(default: bool = True) -> Field:
    return Field(default, kind="bool")


def Tuple(default: tuple = ()) -> Field:
    return Field(default, kind="tuple")


def Enum(choices: list[str], default: str | None = None) -> Field:
    if default is None:
        default = choices[0]
    if default not in choices:
        msg = f"Default {default!r} not in choices {choices}"
        raise ValueError(msg)
    return Field(default, kind="enum", choices=choices)


# ── Special fields ───────────────────────────────────────────────────────────


def identifier() -> Field:
    """Primary key — must be a non-empty string, immutable after init."""
    return Field("", kind="identifier", is_identifier=True)


def Children(factory: Callable[[], type]) -> Field:
    """List of child model objects, resolved automatically.

    ``.children`` returns model instances (resolved through IdentityMap),
    matching the MobX State Tree convention.  Internally, UUID strings
    are stored in the signal value — the resolution is transparent.

    ``factory`` is a zero-arg callable returning the child model class
    (uses a lambda to break circular imports: ``lambda: SceneNode``).

    Assignment accepts a mix of model objects and UUID strings.

    If the child model declares a ``Parent()`` field, it is automatically
    populated when the child is added and cleared on removal.
    """
    return Field([], kind="children", factory=factory)


def Parent() -> Field:
    """Auto-populated back-reference to the parent UUID.

    Set automatically when a node is added to a parent's ``Children``
    list.  Read-only after init::
    """
    return Field(None, kind="parent")


def SubModel(factory: Callable[[], type]) -> Field:
    """Embedded sub-model instance.

    The submodel is a full ``Model`` that lives within its parent.
    Changes to submodel fields emit scoped patches (prefixed with
    the field name) through the parent's patch pipeline.

    Submodels are NOT registered in the identity map (they are data
    containers, not tree nodes).

    The factory must be a zero-arg callable that returns the model
    *class* (not an instance), following the same convention as
    ``Children``::

        class Vec3(Model):
            x = field.Float(default=0.0)
            y = field.Float(default=0.0)
            z = field.Float(default=0.0)

        class SceneNode(Model):
            uuid = field.identifier()
            position = field.SubModel(lambda: Vec3)  # returns class, not instance
    """
    return Field(None, kind="submodel", factory=factory)


def computed(fn: Callable[[Any], Any]) -> Field:
    """Derived value backed by a reaktiv ``Computed``.

    The function receives the model instance as its argument.
    Dependencies (fields read inside *fn*) are auto-tracked.
    """
    return Field(None, kind="computed", compute_fn=fn)


# ── Internal helpers ──────────────────────────────────────────────────────


# ── Root store propagation ─────────────────────────────────────────────────────


def _propagate_root_store(child_uuid: str, parent: Any) -> None:
    """Propagate *parent*'s root store to *child_uuid* and its descendants.

    Sets ``_root_store`` and fires ``on_attach`` on the child subtree.
    """
    parent_root = getattr(parent, '_root_store', None)
    if parent_root is None:
        return
    child = _resolve_child(child_uuid)
    if child is None:
        return
    _recursive_attach(child, parent_root)


def _recursive_attach(node: Any, root_store: Any) -> None:
    """Walk subtree setting ``_root_store`` and calling ``on_attach``."""
    node._root_store = root_store
    if callable(getattr(node, 'on_attach', None)):
        node.on_attach(root_store)
    for name, fd in type(node)._fields.items():
        if fd.kind == "children":
            child_uuids = getattr(node, '_signals', {}).get(name)
            if child_uuids is not None:
                for cid in child_uuids.get():
                    child = _resolve_child(cid)
                    if child is not None:
                        _recursive_attach(child, root_store)


def _clear_root_store(child_uuid: str, parent: Any) -> None:
    """Clear root store from *child_uuid* and its descendants.

    Fires ``on_detach`` and sets ``_root_store`` to ``None``.
    """
    child = _resolve_child(child_uuid)
    if child is None:
        return
    _recursive_detach(child)


def _clear_root_store_node(node: Any) -> None:
    """Clear root store from *node* and its descendants (fires on_detach)."""
    _recursive_detach(node)


def _recursive_detach(node: Any) -> None:
    """Walk subtree clearing ``_root_store`` and calling ``on_detach``."""
    prev = getattr(node, '_root_store', None)
    node._root_store = None
    if prev is not None and callable(getattr(node, 'on_detach', None)):
        node.on_detach()
    for name, fd in type(node)._fields.items():
        if fd.kind == "children":
            child_uuids = getattr(node, '_signals', {}).get(name)
            if child_uuids is not None:
                for cid in child_uuids.get():
                    child = _resolve_child(cid)
                    if child is not None:
                        _recursive_detach(child)


def _resolve_child(uuid: str) -> Any | None:
    from reactiv_tree.identity import IdentityMap as _IM
    return _IM.get_instance().resolve(uuid)


def _sync_parent_refs(
    parent: Any,
    old_children: list[str],
    new_children: list[str],
) -> None:
    """Update Parent() fields when a Children list changes."""
    old_set = set(old_children)
    new_set = set(new_children)

    added = new_set - old_set
    removed = old_set - new_set

    parent_uid: str | None = getattr(parent, "uuid", None)

    for cid in added:
        if not cid:
            continue
        _set_parent_field(cid, parent_uid)
        _propagate_root_store(cid, parent)
    for cid in removed:
        if not cid:
            continue
        _set_parent_field(cid, None)
        _clear_root_store(cid, parent)


def _set_parent_field(child_uuid: str, parent_uuid: str | None) -> None:
    """Directly set a child's Parent() field signal (no patch emission)."""
    from reactiv_tree.identity import IdentityMap as _IM
    identity = _IM.get_instance()
    child = identity.resolve(child_uuid)
    if child is None:
        return
    for name, f in type(child)._fields.items():
        if f.kind == "parent":
            sig = child._signals.get(name)
            if sig is not None:
                sig.set(parent_uuid)
                listeners.changed()


def _to_uuid_list(items: list[Any]) -> list[str]:
    """Convert a list of mixed model objects / UUID strings to pure UUIDs.

    Model objects are unwrapped via ``_my_uuid()`` (reactive models)
    or ``.uuid`` (NamedTuples); raw strings pass through unchanged.

    If a model object is not currently registered in the identity map
    (e.g. it was detached), it is automatically re-registered — this
    enables transparent re-attachment.
    """
    from reactiv_tree.identity import IdentityMap as _IM

    result: list[str] = []
    for item in items:
        if isinstance(item, str):
            result.append(item)
        else:
            uid = getattr(item, "_my_uuid", lambda: None)()
            if uid is None and hasattr(item, "uuid"):
                uid = item.uuid
            if uid:
                uid_str = str(uid)
                # Re-register detached nodes transparently
                identity = _IM.get_instance()
                if identity.resolve(uid_str) is None:
                    identity.register(uid_str, item)
                result.append(uid_str)
    return result


def _copy_fields(target: Any, source: Any) -> None:
    """Copy field values from *source* into *target* (a reactive Model).

    The source may be another Model, a NamedTuple, or any object whose
    attributes match the target's field names.  Sub-model fields are
    recursed into instead of replaced.  Identifier, computed, parent,
    and children fields are skipped.
    """
    for name, fd in type(target)._fields.items():
        if fd.kind in ("identifier", "computed", "parent", "children"):
            continue
        val = getattr(source, name, None)
        if val is None:
            continue
        if fd.kind == "submodel":
            sub = getattr(target, name, None)
            if sub is not None:
                _copy_fields(sub, val)
            continue
        try:
            setattr(target, name, val)
        except AttributeError:
            pass
            return
