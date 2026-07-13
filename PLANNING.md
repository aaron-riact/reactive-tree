# reactiv-tree — Planning Document

A reactive model tree library for Python, inspired by MobX State Tree (MST).
Provides mutable models with automatic JSON Patch emission, snapshots with
structural sharing, action-based undo/redo, and a pluggable diff serializer.

---

## Core Pattern

```
┌─────────────────────────────────────────────────────────────────────┐
│  User writes:     │  Framework provides:                            │
│  ─────────────    │  ─────────────────                               │
│  node.x = 2      │  → Patch emitted (JSON Patch by default)        │
│  node.x = 2      │  → Snapshot available (plain dict, structural    │
│                   │    sharing between snapshots)                    │
│  with action():  │  → One composite patch, recorded for undo       │
│  node.a = 1      │                                                   │
│  node.b = 2      │  model.undo() / model.redo()                     │
│                   │                                                   │
│  scene.resolve() │  → O(1) node lookup via identity map             │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```
reactiv-tree/
├── pyproject.toml          # uv-managed, depends on reaktiv
├── README.md
├── PLANNING.md             # this file
├── src/
│   └── reactiv_tree/
│       ├── __init__.py     # public API exports
│       ├── py.typed        # PEP 561 marker
│       ├── model.py        # Model base class, metaclass
│       ├── fields.py       # Field descriptors (String, Int, Children, identifier …)
│       ├── identity.py     # IdentityMap — flat UUID → node lookup
│       ├── patch.py        # JSON Patch generation + pluggable diff serializers
│       ├── snapshot.py     # get_snapshot / apply_snapshot
│       ├── action.py       # action() context manager, undo/redo
│       └── middleware.py   # Patch interception pipeline (future)
├── tests/
│   ├── test_model.py
│   ├── test_fields.py
│   ├── test_patch.py
│   ├── test_snapshot.py
│   ├── test_action.py
│   └── test_identity.py
└── examples/
    └── scene_graph.py
```

---

## Module-by-module API

### `reactiv_tree.model`

```python
from reactiv_tree import Model, field

class SceneNode(Model):
    uuid = field.identifier()
    name = field.String()
    children = field.Children(lambda: SceneNode)
```
- `Model.__init_subclass__()` collects `field` descriptors
- `__init__` creates reaktiv `Signal` for each field, registers with IdentityMap
- `__setattr__` → signal `set()` + patch emission
- `__getattr__` → signal `get()`
- `on_patch(handler: Callable)` — subscribe to patches for this node and its descendants
- `snapshot() → dict` — delegates to snapshot module
- `delete()` — cascade delete, removed from IdentityMap

### `reactiv_tree.fields`

```python
# Scalar fields — backed by reaktiv Signal
String(default=""), Int(default=0), Float(default=0.0),
Bool(default=True), Tuple(default=()),
Enum(choices=["a","b"])

# Special fields
identifier()          # primary key — readable, immutable after init
Children(factory)     # list of child UUIDs, resolved lazily through IdentityMap
Parent()              # auto-populated by Children — holds parent UUID
computed(fn)          # derived value — backed by reaktiv Computed
```

### `reactiv_tree.identity`

```python
class IdentityMap:
    def register(node: Model) -> None
    def resolve(uuid: str) -> Model | None
    def unregister(uuid: str) -> None
    def all() -> Iterator[Model]
    def snapshot() -> dict    # serialize entire map (for debugging)
```
- Single IdentityMap per root model
- Passed down to children during `__init__`
- `Children` field uses it to resolve UUID → node on access

### `reactiv_tree.patch`

```python
# Patch emission — called by Model.__setattr__:
def emit_set_field(model, field_name, old_value, new_value) -> Patch
def emit_add_child(model, child_uuid, index) -> Patch
def emit_remove_child(model, child_uuid) -> Patch
def emit_delete(model) -> Patch

# Pluggable serializers:
class PatchSerializer(Protocol):
    def serialize(patches: list[Patch]) -> Any: ...

class JsonPatchSerializer:
    """RFC 6902 JSON Patch — the default."""
    def serialize(patches) -> list[dict]: ...

class JsonMergePatchSerializer:
    """RFC 7396 JSON Merge Patch."""
    def serialize(patches) -> dict: ...
```

### `reactiv_tree.snapshot`

```python
def get_snapshot(node: Model, *, seen: set | None = None) -> dict:
    """Recursively build a plain-dict snapshot.

    Structural sharing: if a node appears in the tree twice (via identity),
    the second occurrence is a reference stub.
    Returns: {fields..., children: [{fields..., children: [...]}]}
    """

def apply_snapshot(node: Model, data: dict) -> None:
    """Restore a node's fields from a snapshot dict."""
```

### `reactiv_tree.action`

```python
@contextmanager
def action(model, label: str = ""):
    """Group multiple mutations into one atomic patch.

    Inside action():
    - Patches are collected, not emitted
    - On exit: one composite patch is emitted
    - The action and its inverse patches are recorded for undo/redo
    """

class UndoManager:
    def __init__(self, model):
        self._history: list[ActionRecord] = []
        self._cursor: int = -1

    def record(self, patches: list[Patch], inverse_patches: list[Patch], label: str):
    def undo(self) -> list[Patch]:
    def redo(self) -> list[Patch]:
```

---

## Children Model — Options Explained (Point 5)

This is the most consequential design decision. Three approaches:

### Option A: UUID references in flat IdentityMap (MST-like — RECOMMENDED)

```python
# Storage:
scene._nodes: dict[str, Model] = {"abc": <Model>, "def": <Model>}
root.children  # → ["abc", "def"]  (list of UUID strings)

# Access:
root.children  # → ["abc", "def"]
root.resolve("abc")  # → <Model>  via IdentityMap

# Mutation:
child = SceneNode(uuid="xyz")
root.children.append(child.uuid)   # add reference
# Patch: {"op": "add", "path": "/uuid/root/children/2", "value": "xyz"}
```
**Pros:**
- O(1) random access to any node via `scene.resolve(uuid)`
- No duplication — node lives in one place regardless of tree position
- Snapshots are trivial — walk the tree via children references
- Patch paths are stable — node identity is independent of tree structure
- Circular parent references stored as UUID strings, not object cycles

**Cons:**
- Two-step add: create node, then add to parent's children list
- Cannot naively serialize `children` as inline dicts — must walk references
- Tree traversal requires following UUID references through IdentityMap (mild indirection)

### Option B: Nested inline children (current NamedTuple approach)

```python
# Storage:
root.children: tuple[Model] = (child1, child2)

# Access:
root.children[0].name  # direct
```
**Pros:**
- Simple — children are just a list of model instances
- Serialization is one recursive call
- No IdentityMap needed for basic usage

**Cons:**
- No O(1) node lookup — must traverse tree (or maintain separate index)
- Duplicated nodes must be copied, cannot share identity
- Patch paths depend on array index, which shifts on insertion/removal
- Parent references create circular data structures (must break on serialization)

### Option C: Hybrid — UUID refs with inline cache

```python
# Storage:
root._child_uuids: list[str] = ["abc", "def"]
root._child_cache: dict[str, Model] = {"abc": <Model>, "def": <Model>}
# IdentityMap is the authoritative store, cache is a lazy bridge
```
**Pros:**
- Fast node lookup (IdentityMap) + fast children access (cache)
- No duplication — cache is a view over the IdentityMap
- Stable patch paths

**Cons:**
- Cache invalidation complexity — must sync when node is removed from IdentityMap
- Two sources of truth for child references
- Marginal performance gain over Option A for minimal complexity cost

**Recommendation: Option A (UUID refs + IdentityMap).** It's MST's proven approach, avoids the serialization pitfalls of inline children, and the indirection of UUID resolution is negligible in practice. The IdentityMap is a single dict lookup — comparable to a Python attribute access.

---

## Pluggable Diff Serializers

The default is JSON Patch (RFC 6902). Users can override:

```python
# At model level:
SceneNode._patch_serializer = JsonMergePatchSerializer()

# Per subscriber:
node.on_patch(handler, serializer=MyCustomSerializer())

# Global default:
reactiv_tree.patch.default_serializer = JsonPatchSerializer
```

When integrating with Tupleo, the existing frontend expects:
```json
{"type": "diff", "diff": {"added": {...}, "removed": [...], "modified": {...}}}
```

This is implemented as a custom serializer in the Tupleo project:

```python
# In tupleo/editor/backend_adapter.py:
from reactiv_tree.patch import PatchSerializer

class TupleoDiffSerializer(PatchSerializer):
    def serialize(self, patches):
        return to_tupleo_diff(patches)  # maps patch ops to added/removed/modified
```

The frontend continues receiving the same format unchanged — only the backend storage layer changes.

---

## Relationship with reaktiv

This library **depends on** reaktiv for its reactivity engine:

| reaktiv feature | Used by reactiv-tree for |
|---|---|
| `Signal[T](value)` | Backing each model field |
| `Signal.set()` / `Signal.get()` | Field read/write |
| `Computed(fn)` | `computed` field descriptor |
| `Effect(fn)` | Patch emission subscriber (future: auto-sync effects) |
| `batch()` | `action()` context manager — coalesce notifications |
| `untracked()` | Snapshot serialization — read values without creating dependencies |

We do **not** expose reaktiv signals to the user — the user works with model
instances and attribute access. Signal management is an implementation detail.

---

## Integration with Tupleo

The existing `tupleo/editor/scene_state.py` follows this pattern ~15 times:

```python
# Today:
node = find_node(self.scene, uuid)
updated = node._replace(position=v)
new_scene = update_node(self.scene, uuid, updated)
diff = serialize_diff(self.scene, new_scene)
self.scene = new_scene
return diff

# With reactiv-tree:
node = self.scene.resolve(uuid)
node.position = v
# → patch auto-emitted, WS handler receives it
# → history auto-recorded
# → no diff to return
```

Key integration points:
1. `SceneState.scene` becomes a `Model` instance instead of a `Scene` NamedTuple
2. The IdentityMap replaces `find_node()` — O(1) instead of O(n)
3. `serialize_diff()` is replaced by the pluggable serializer + patch subscription
4. `history.py` tracks patches instead of full YAML snapshots
5. The YAML pipeline needs an adapter: `scene_to_yaml(snapshot_to_dict(scene.snapshot()))`

---

## Milestones

| Milestone | What | Est. time |
|---|---|---|
| **M1** | Fields, Model base, IdentityMap — basic CRUD | 2 days |
| **M2** | Patch generation + JSON Patch serializer | 1 day |
| **M3** | action(), UndoManager — undo/redo | 1 day |
| **M4** | Snapshot/restore with structural sharing | 1 day |
| **M5** | computed fields | 1 day |
| **M6** | Tests for all of the above | 1 day |
| **M7** | Tupleo backend adapter + migration | 3–5 days |

**Total: ~10–12 days to a usable v0.1 with Tupleo integration.**

---

## Key Constraints

1. **No breaking reaktiv** — we use it, don't wrap it. User can still access
   `model._signals[field]` if they need to.
2. **Patches are stable under reorder** — UUID-based paths, not array indices.
3. **Snapshots must not create dependency edges** — use `untracked()` when
   reading field values during serialization.
4. **`identifier()` fields are immutable after `__init__`** — setting raises error.
5. **All `Children()` references go through IdentityMap** — no dangling refs.

---

## mobx-keystone Ideas to Adopt

Features from [mobx-keystone](https://mobx-keystone.js.org) worth adopting in
reactiv-tree, roughly ordered by impact.

### High Priority

#### 1. Detach / Re-attach

`node.detach()` removes a node from its parent and the IdentityMap without
destroying it. `parent.children.append(node)` re-attaches a detached node.

**Why:** Tupleo needs to reparent scene nodes. Currently only `delete()` exists
— destructive.

**Files:**
- `model.py` — add `detach()` method
- `patch.py` — maybe `emit_detach` / `emit_attach` patches
- `fields.py` — `Children.__set__` must accept detached nodes
- `identity.py` — unregister on detach, re-register on attach
- Tests in `test_basic.py`

**Key consideration:** detached node's subtree is frozen (no parent to forward
patches to). On re-attach, it resumes.

---

#### 2. Root Store + Lifecycle Hooks

```python
class RootStore(Model):
    pass

# Models can optionally define:
def on_attach(self, root: RootStore): ...
def on_detach(self): ...
```

Fires when a node enters/exits a RootStore tree. `get_root(node) → RootStore`
for O(1) root lookup.

**Why:** Currently models just exist in the IdentityMap with no lifecycle.
Tupleo's scene needs to start/stop WebSocket subscriptions when nodes are
added/removed.

**Files:**
- `model.py` — add `_root_store` ref, `on_attach`/`on_detach` hooks,
  `get_root()`
- `root_store.py` — new file (or keep it in model.py)
- `__init__.py` — export `RootStore`, `get_root`
- `action.py` — ensure attach/detach hooks fire correctly inside actions
- Tests in `test_basic.py`

**Key consideration:** recursive — on attach, fire `on_attach` for every
descendant. Same for detach.

---

#### 3. Snapshot Pre/Post Processors

```python
class MyModel(Model):
    class Meta:
        from_snapshot_processor = staticmethod(transform_in)
        to_snapshot_processor = staticmethod(transform_out)
```

Or per-field:
```python
version = Int().with_snapshot_processor(
    from_snapshot=lambda v: int(v.split(".")[0]),
    to_snapshot=lambda v: f"v{v}",
)
```

**Why:** Data migration. When Tupleo changes a model's schema, old YAML
snapshots need transforming on load without breaking existing data.

**Files:**
- `snapshot.py` — add processor hooks in `get_snapshot`/`apply_snapshot`
- `fields.py` — add `with_snapshot_processor()` modifier
- `model.py` — add Meta-class processor support
- Tests in `test_snapshot.py`

---

#### 4. Cross-Tree References (`Ref`)

```python
material = Ref(lambda: Material)  # stores UUID, resolves to Material instance
```

`ref.uuid` — raw UUID. `ref.node` — resolved model (`None` if dead ref).
Auto-nullifies when target is deleted.

**Why:** Tupleo's nodes reference materials, textures, animations that aren't
direct children. Currently users write `self.scene.resolve(uuid)` manually. A
declarative `Ref` makes this type-safe and self-healing.

**Files:**
- `fields.py` — add `Ref()` descriptor
- `model.py` — `delete()` must nullify refs pointing to deleted node
- `identity.py` — optional ref-tracking for O(1) reverse lookup
- Tests in `test_basic.py`

**Key consideration:** refs create a second graph alongside the parent/child
tree. Must handle cycles in snapshot (use `seen` set).

---

### Medium Priority

#### 5. Value-Type Models

```python
class Color(Model, value_type=True):
    r = Float()
    g = Float()
    b = Float()
```

Models that auto-clone when assigned to multiple parents instead of erroring.

**Why:** `Transform(position, rotation, scale)` in Tupleo are naturally
shared-by-value. Without this, users must `copy.deepcopy` before reuse.

**Files:**
- `model.py` — add `value_type: bool` to metaclass or `__init_subclass__`
- `fields.py` — `__set__` and `Children.__set__` check `value_type` and clone
- `snapshot.py` — value-type nodes are always serialized inline (no `$ref`)
- `identity.py` — skip registration for value-type models? Or register but
  allow clones? Needs design.

---

#### 6. Runtime Type Checking

```python
title = String(runtime_check=True)    # raises on non-str
count = Int(min=0, max=100)           # range check
```

Or a separate `tProp`-style API:
```python
from reactiv_tree import tProp, types as t
title = tProp(t.string)
```

**Why:** Catches corrupt snapshots and programmer errors early. Python type
hints aren't enforced at runtime.

**Files:**
- `fields.py` — add `validate(value)` method per field, `runtime_check` kwarg
- `model.py` — call `field.validate()` in `__setattr__` if runtime_check
- `snapshot.py` — validate during `apply_snapshot`
- Tests in `test_basic.py`

**Key consideration:** must be opt-in per field (don't break existing code).
Keep it simple — no need for a full type system like zod or `tProp`.

---

#### 7. Sandboxes

```python
with sandbox(root) as preview:
    preview.some_node.name = "test"
    send_preview(preview.snapshot())
```

Context manager that clones the tree for isolated experiments.

**Why:** Tupleo's "preview mode" — user edits in a scratch space, sees result,
commits or discards.

**Files:**
- `sandbox.py` — new file
- `model.py` — hook for deep-clone support
- `snapshot.py` — clone via snapshot + apply
- `__init__.py` — export `sandbox`
- Tests in `test_action.py`

---

### Lower Priority (Future)

| Idea | Why Not Now |
|------|------------|
| **Action serialization/replay** | Patches already capture changes; action serialization adds complexity without immediate need. Revisit if collaborative editing is needed. |
| **Mixins** | Python multiple inheritance already works. mobx-keystone needs mixins because TS has single inheritance. |
| **Drafts** | `snapshot()` + `apply_snapshot()` covers the same use case. |
| **Computed trees** | Niche. `computed` fields on individual models suffice. |
| **Frozen data** | User can store plain dicts. No observable leaf needed. |
| **Async flows** | Python has native `async/await`; JS generators are the limitation mobx-keystone solves. Not a problem here. |
| **Contexts (DI)** | Overengineering for now. Pass dependencies through `__init__`. |

---

### Suggested Implementation Order

These don't depend on each other, so order is driven by Tupleo's needs:

1. **Detach** — smallest change, immediately useful for reparenting
2. **Root store + lifecycle** — unlocks `on_attach`/`on_detach` for WS
3. **Snapshot processors** — needed before migration touches existing data
4. **References** — replaces ad-hoc `resolve()` calls in app code
5. **Value types** + **Runtime checking** — quality-of-life, add when needed
6. **Sandboxes** — nice-to-have for preview mode
