"""Model base class.

Every model instance has a reaktiv ``Signal`` per field, registered
in a shared ``IdentityMap``.  Field access (``node.x`` / ``node.x = v``)
is proxied through the ``Field`` descriptor.

Patches are emitted to subscribers on every field mutation.
"""

from __future__ import annotations

import typing
from typing import Any, Callable, ClassVar

from reactiv_tree import listeners
from reactiv_tree.fields import Field
from reactiv_tree.identity import IdentityMap
from reactiv_tree.patch import Patch, PatchSerializer
from reactiv_tree.signals import peek


class Model:
    """Base class for all reactive model types.

    Subclasses declare fields as class-level descriptors::

        class SceneNode(Model):
            uuid = field.identifier()
            name = field.String()
            children = field.Children(lambda: SceneNode)
    """

    # Collected by __init_subclass__
    _fields: ClassVar[dict[str, Field]] = {}
    _parent_field: ClassVar[str | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        fields: dict[str, Field] = {}
        for name in dir(cls):
            descriptor = getattr(cls, name, None)
            if isinstance(descriptor, Field):
                fields[name] = descriptor
        cls._fields = fields
        cls._parent_field = next(
            (name for name, f in fields.items() if f.kind == "parent"), None
        )

    def __init__(self, **kwargs: Any) -> None:
        from reaktiv import Signal
        from reaktiv import computed as reaktiv_computed
        from reactiv_tree.action import UndoManager

        self._signals: dict[str, Signal] = {}
        self._patch_handlers: list[tuple[
            Callable[[Any], None], PatchSerializer | None
        ]] = []
        self._middleware: list[Callable[..., Any]] = []
        self._identity: IdentityMap | None = None
        self._undo_manager: UndoManager = UndoManager(self)
        self._root_store: Model | None = None  # set by RootStore or propagation
        # (listeners.version(), the models a write here notifies, nearest first)
        self._notified: tuple[int, tuple[Model, ...]] = (-1, ())

        has_computed = any(
            fd.kind == "computed" for fd in self._fields.values()
        )

        for name, field_descriptor in self._fields.items():
            if field_descriptor.kind == "computed":
                fn = field_descriptor.compute_fn
                assert fn is not None
                _fn: Callable[[Any], Any] = fn
                self._signals[name] = reaktiv_computed(
                    lambda: _fn(self)
                )
            elif field_descriptor.kind == "submodel":
                factory = field_descriptor.factory
                assert factory is not None
                sub_cls = factory()
                sub = sub_cls()
                sub._submodel_parent = self
                sub._submodel_field = name
                self._signals[name] = Signal(sub)
            elif not has_computed and field_descriptor.kind in (
                "string", "int", "float", "bool", "tuple", "enum",
            ):
                # Lazy scalar: store value directly in __dict__,
                # bypassing the Field descriptor (which would create a Signal).
                value = kwargs.pop(name, field_descriptor.default)
                self.__dict__[name] = value
            else:
                value = kwargs.pop(name, field_descriptor.default)
                if field_descriptor.is_identifier:
                    _check_identifier(value, name)
                self._signals[name] = Signal(value, equal=field_descriptor.equal)

        if kwargs:
            raise TypeError(
                f"Unexpected arguments: {', '.join(kwargs)}"
            )

        uuid_field = self._fields.get("uuid")
        if uuid_field is not None:
            uid: str = self._signals["uuid"].get()
            identity = IdentityMap.get_instance()
            identity.register(uid, self)
            self._identity = identity

    def _emit_patches(self, patches: list[Patch]) -> None:
        if not patches:
            return

        # Submodel: scope field paths and forward to parent
        _parent = getattr(self, '_submodel_parent', None)
        _field = getattr(self, '_submodel_field', None)
        if _parent is not None and _field is not None:
            uid = _parent._my_uuid() or ""
            scoped: list[Patch] = []
            for p in patches:
                scoped.append(Patch(
                    op=p.op,
                    uuid=uid,
                    field=f"{_field}/{p.field}",
                    old_value=p.old_value,
                    new_value=p.new_value,
                ))
            _parent._emit_patches(scoped)
            return

        # Each listening model, nearest first, runs its middleware and,
        # outside an action, its handlers. Inside an action the patches are
        # collected once, after the walk: collecting at every level recorded
        # a write once per ancestor.
        from reactiv_tree.action import _get_collector
        collector = _get_collector()
        for node in self._listening_ancestors():
            if node._middleware:
                filtered: list[Patch] = []
                for p in patches:
                    for mw in node._middleware:
                        p = mw(p, model=node)
                        if p is None:
                            break
                    if p is not None:
                        filtered.append(p)
                if not filtered:
                    return
                patches = filtered
            if collector is None:
                for handler, serializer in node._patch_handlers:
                    if serializer is not None:
                        handler(serializer.serialize(patches))
                    else:
                        handler(patches)
        if collector is not None:
            collector.extend(patches)

    def _listening_ancestors(self) -> tuple[Model, ...]:
        """This model and its ancestors that have handlers or middleware.

        Walking every ancestor on every write cost a parent lookup per
        level; the list is kept until a parent link, the identity map or a
        handler changes (see ``listeners``).
        """
        version, nodes = self._notified
        if version == listeners.version():
            return nodes
        found: list[Model] = []
        node: Model | None = self
        while node is not None:
            if node._patch_handlers or node._middleware:
                found.append(node)
            node = node._resolve_parent()
        self._notified = (listeners.version(), tuple(found))
        return self._notified[1]

    def _resolve_parent(self) -> Model | None:
        # Runs once per ancestor on every write, so the parent field is found
        # once per class and its signal is peeked: a tracked read here would
        # also make an effect that writes a field depend on its parent link.
        name = self._parent_field
        if name is None or self._identity is None:
            return None
        sig = self._signals.get(name)
        if sig is None:
            return None
        pid = peek(sig)
        if pid is None:
            return None
        return self._identity.resolve(pid)

    def on_patch(
        self,
        handler: Callable[[Any], None],
        *,
        serializer: PatchSerializer | None = None,
    ) -> None:
        """Subscribe to patches from this node and its subtree.

        ``handler`` receives a list of ``Patch`` objects by default.
        If *serializer* is provided, patches are serialised before
        delivery (e.g. ``JsonPatchSerializer()`` for RFC 6902 format).
        """
        self._patch_handlers.append((handler, serializer))
        listeners.changed()

    def add_middleware(
        self,
        fn: Callable[..., Any],
    ) -> None:
        """Register a middleware function.

        ``fn`` receives ``(patch, *, model=self)`` and must return
        the (possibly modified) ``Patch`` or ``None`` to suppress it.
        """
        self._middleware.append(fn)
        listeners.changed()

    def snapshot(self) -> dict[str, Any]:
        """Return a plain-dict snapshot of this node and its subtree."""
        from reactiv_tree.snapshot import get_snapshot
        return get_snapshot(self)

    def detach(self) -> None:
        """Remove this node from its parent and the identity map without
        destroying it or its descendants.

        Unlike ``delete()``, the node's subtree is preserved in the
        identity map — the node can be re-attached to a new parent later.

        After detach, the node has no parent and is not findable via
        ``resolve()`` until re-attached.
        """
        from reactiv_tree.fields import _clear_root_store_node

        # 0. Clear root store from self and descendants (fires on_detach).
        if self._root_store is not None:
            _clear_root_store_node(self)

        # 1. Remove from parent (this emits a patch for the children list
        #    change and clears the Parent() field via _sync_parent_refs).
        parent = self._resolve_parent()
        if parent is not None:
            _remove_child_by_uuid(parent, self._my_uuid())

        # 2. Unregister from identity map.
        if self._identity is not None:
            uid = self._signals.get("uuid")
            if uid is not None:
                self._identity.unregister(uid.get())

    def delete(self) -> None:
        """Remove this node and its subtree from the tree.

        1. Removes this node from its parent's children list.
        2. Recursively deletes all descendant nodes.
        3. Emits a ``delete`` patch.
        4. Unregisters from the identity map.
        """
        from reactiv_tree.patch import emit_delete

        # 1. Remove from parent
        parent = self._resolve_parent()
        if parent is not None:
            _remove_child_by_uuid(parent, self._my_uuid())

        # 2. Cascade delete to children
        for name, f in type(self)._fields.items():
            if f.kind == "children":
                child_uuids: list[str] = self._signals[name].get()
                for cid in list(child_uuids):
                    child = self.resolve(cid)
                    if child is not None:
                        child.delete()

        # 3. Emit delete patch
        patches = emit_delete(self)
        if patches:
            self._emit_patches(patches)

        # 4. Unregister from identity map
        if self._identity is not None:
            uid = self._signals.get("uuid")
            if uid is not None:
                self._identity.unregister(uid.get())

    def _my_uuid(self) -> str | None:
        sig = self._signals.get("uuid")
        if sig is None:
            return None
        return sig.get()

    def resolve(self, uuid: str) -> Any | None:
        """Look up a node by UUID anywhere in this tree (O(1))."""
        if self._identity is not None:
            return self._identity.resolve(uuid)
        return None

    # ── Undo / redo (delegates to UndoManager) ─────────────────────

    def undo(self) -> list[Patch]:
        """Undo the last action."""
        return self._undo_manager.undo()

    def redo(self) -> list[Patch]:
        """Redo the last undone action."""
        return self._undo_manager.redo()

    @property
    def can_undo(self) -> bool:
        return self._undo_manager.can_undo

    @property
    def can_redo(self) -> bool:
        return self._undo_manager.can_redo


def _remove_child_by_uuid(parent: Any, child_uuid: str | None) -> None:
    """Remove *child_uuid* from *parent*'s children list, if present."""
    if child_uuid is None:
        return
    for name, f in type(parent)._fields.items():
        if f.kind == "children":
            sig = parent._signals.get(name)
            if sig is None:
                return
            current: list[str] = sig.get()
            if child_uuid not in current:
                return
            updated = [c for c in current if c != child_uuid]
            setattr(parent, name, updated)
            return


# ── Root Store ────────────────────────────────────────────────────────────────


class RootStore(Model):
    """Root of a model tree.

    Models in a ``RootStore``'s subtree receive lifecycle hooks
    (``on_attach`` / ``on_detach``) and can be located via ``get_root()``.

    Subclass and add fields like any other ``Model``::

        class AppRoot(RootStore):
            uuid = field.identifier()
            children = field.Children(lambda: SceneNode)
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._root_store = self


def get_root(node: Model) -> RootStore | None:
    """Return the nearest ``RootStore`` ancestor of *node*, or ``None``.

    If *node* is itself a ``RootStore``, returns *node*.
    """
    root = getattr(node, '_root_store', None)
    return root if isinstance(root, RootStore) else None


# ── Internal helpers ──────────────────────────────────────────────────────────


def _check_identifier(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise TypeError(f"Field {name!r} (identifier) must be a non-empty string")
