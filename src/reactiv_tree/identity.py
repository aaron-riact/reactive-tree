"""Identity map — flat UUID → node lookup.

Every ``Model`` registers itself on init and unregisters on delete.
The map is a module-level singleton tied to a root model tree.
"""

from __future__ import annotations

import typing
from typing import Any

from reactiv_tree import listeners


if typing.TYPE_CHECKING:
    pass


_instances: dict[int, IdentityMap] = {}


class IdentityMap:
    """Bidirectional map between UUID strings and model instances."""

    def __init__(self) -> None:
        self._by_uuid: dict[str, Any] = {}
        self._by_id: dict[int, str] = {}  # id(model) → uuid

    # ── Singleton access ──────────────────────────────────────────────

    _default: IdentityMap | None = None

    @classmethod
    def get_instance(cls) -> IdentityMap:
        if cls._default is None:
            cls._default = IdentityMap()
        return cls._default

    @classmethod
    def reset(cls) -> None:
        """Clear the default instance (for testing)."""
        cls._default = None
        listeners.changed()

    # ── API ───────────────────────────────────────────────────────────

    def register(self, uuid: str, model: Any) -> None:
        self._by_uuid[uuid] = model
        self._by_id[id(model)] = uuid
        listeners.changed()

    def unregister(self, uuid: str) -> None:
        model = self._by_uuid.pop(uuid, None)
        if model is not None:
            self._by_id.pop(id(model), None)
            listeners.changed()

    def resolve(self, uuid: str) -> Any | None:
        return self._by_uuid.get(uuid)

    def all(self) -> list[Any]:
        """Return all registered model instances."""
        return list(self._by_uuid.values())

    def snapshot(self) -> dict[str, str]:
        """Return a debug dict mapping UUID → model type name.

        Useful for inspecting the identity map during testing::

            >>> IdentityMap.get_instance().snapshot()
            {"abc123": "SceneNode", "def456": "Light"}
        """
        return {
            uid: type(model).__name__
            for uid, model in self._by_uuid.items()
        }
