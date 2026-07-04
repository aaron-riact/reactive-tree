# reactiv-tree

Reactive model trees with automatic JSON Patch emission, structural-sharing snapshots, and action-based undo/redo. Inspired by [MobX State Tree](https://github.com/mobxjs/mobx-state-tree).

```python
from reactiv_tree import Model
from reactiv_tree import fields as field

class Todo(Model):
    uuid = field.identifier()
    title = field.String()
    done = field.Bool(default=False)

todo = Todo(uuid="1", title="Write docs")
todo.done = True       # → JSON Patch emitted automatically
print(todo.snapshot())
# → {"uuid": "1", "title": "Write docs", "done": True}
```

## Features

- **Mutable API** — direct attribute assignment (`node.x = 2`), no `.set()` calls
- **Automatic patches** — every mutation emits a JSON Patch (RFC 6902) to subscribers
- **Pluggable serializers** — swap in JSON Merge Patch or a custom diff format
- **Snapshots** — plain-dict tree with structural sharing between snapshots
- **Identity map** — O(1) node lookup by UUID anywhere in the tree
- **Action batching** — `with action():` groups mutations into one atomic patch
- **Undo/redo** — action-based, via inverse patch replay
- **Computed fields** — lazy derived values backed by reaktiv `Computed`

## Usage

### Model definition

```python
from reactiv_tree import Model, fields as field

class SceneNode(Model):
    uuid = field.identifier()
    name = field.String()
    position = field.Tuple(default=(0.0, 0.0, 0.0))
    visible = field.Bool(default=True)
    children = field.Children(lambda: SceneNode)
```

### Reading and writing

```python
root = SceneNode(uuid="root", name="My Scene")
child = SceneNode(uuid="n1", name="Camera")

# Append child (children are UUID references)
root.children = ["n1"]

# Read / write fields
child.name = "Main Camera"
child.position = (1.0, 2.0, 0.0)
```

### Subscribing to patches

```python
patches = []
root.on_patch(lambda p: patches.extend(p))

child.position = (5.0, 0.0, 0.0)
# patches → [Patch(op="replace", uuid="n1", field="position", ...)]
```

### Actions

```python
from reactiv_tree import action

with action(root, "reposition"):
    child.position = (1.0, 0.0, 0.0)
    child.name = "Moved"
# → single composite patch emitted
```

### Snapshots

```python
snap = root.snapshot()
# → {"uuid": "root", "name": "My Scene", "children": [{"uuid": "n1", ...}], ...}
```

### Undo/redo

```python
um = UndoManager(root)

with action(root, "move"):
    child.position = (5.0, 0.0, 0.0)

um.undo()  # restores position to previous value
um.redo()  # reapplies
```

## How it works

`reactiv-tree` wraps every model field in a [reaktiv](https://github.com/buiapp/reaktiv) `Signal`. Attribute access (`node.x`) reads the signal; attribute assignment (`node.x = v`) writes the signal and emits a `Patch`. Patches are collected into the subscriber's format via a pluggable `PatchSerializer`.

The identity map provides O(1) node resolution by UUID, independent of tree structure. Children are stored as UUID references, not inline objects — this enables stable patch paths and avoids circular serialization issues.

## Development

```bash
uv sync
make check    # type-check + test
# or step by step:
make typecheck
make test
```

## License

MIT
