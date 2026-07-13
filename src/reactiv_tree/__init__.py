"""reactiv-tree — Reactive model trees with automatic patches and snapshots.

Inspired by MobX State Tree (MST).  Depends on ``reaktiv`` for its
reactivity engine.

Typical usage::

    from reactiv_tree import Model
    from reactiv_tree import fields as field

    class Todo(Model):
        uuid = field.identifier()
        title = field.String()
        done = field.Bool(default=False)

    todo = Todo(uuid="1", title="Write docs")
    todo.done = True   # → JSON Patch emitted automatically
    print(todo.snapshot())  # → {"uuid": "1", "title": "Write docs", "done": True}
"""

from reactiv_tree.model import Model, RootStore, get_root
from reactiv_tree import fields
from reactiv_tree.patch import (
    Patch,
    PatchSerializer,
    JsonPatchSerializer,
    JsonMergePatchSerializer,
    set_default_serializer,
    emit_add_child,
    emit_remove_child,
)
from reactiv_tree.action import action, UndoManager
from reactiv_tree.middleware import suppress_field, suppress_kind

__all__ = [
    "Model",
    "RootStore",
    "get_root",
    "fields",
    "Patch",
    "PatchSerializer",
    "JsonPatchSerializer",
    "JsonMergePatchSerializer",
    "set_default_serializer",
    "action",
    "UndoManager",
    "suppress_field",
    "suppress_kind",
    "emit_add_child",
    "emit_remove_child",
]
