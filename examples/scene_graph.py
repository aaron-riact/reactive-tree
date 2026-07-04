"""Scene graph example — demonstrates the full reactiv-tree API."""

from reactiv_tree import Model, action, suppress_field
from reactiv_tree import fields as field


# ── 1. Define model types ─────────────────────────────────────────────────

class SceneNode(Model):
    uuid = field.identifier()
    name = field.String()
    position = field.Tuple(default=(0.0, 0.0, 0.0))
    visible = field.Bool(default=True)
    parent = field.Parent()
    children = field.Children(lambda: SceneNode)

    # Computed: derived from position
    distance = field.computed(lambda self: (
        self.position[0] ** 2 +
        self.position[1] ** 2 +
        self.position[2] ** 2
    ) ** 0.5)


# ── 2. Build tree ─────────────────────────────────────────────────────────-

root = SceneNode(uuid="root", name="Root")
cam = SceneNode(uuid="cam", name="Camera")
light = SceneNode(uuid="light", name="Light")

root.children = ["cam", "light"]
cam.position = (1.0, 2.0, 3.0)

print(f"Root children: {root.children}")
print(f"Camera parent: {cam.parent}")       # auto-populated by Parent()
print(f"Camera distance: {cam.distance:.2f}")  # computed field

# ── 3. Patch subscription ─────────────────────────────────────────────────-

received: list[dict] = []

def on_patches(patches):
    for p in patches:
        received.append({
            "op": p.op,
            "uuid": p.uuid,
            "field": p.field,
            "old": p.old_value,
            "new": p.new_value,
        })

root.on_patch(on_patches)

cam.visible = False
print(f"\nPatches from mutation: {received}")
assert len(received) == 1
assert received[0]["field"] == "visible"

# ── 4. Middleware — suppress internal fields ──────────────────────────────-

class ExtendedNode(SceneNode):
    _internal = field.String(default="")

internal_node = ExtendedNode(uuid="internal-root", name="Internal")
internal_node.add_middleware(suppress_field("_internal"))

patches_before = len(received)
internal_node._internal = "secret"
# No patch emitted for _internal
assert len(received) == patches_before

# ── 5. Action batching + undo/redo ───────────────────────────────────────-

with action(root, "move camera"):
    cam.position = (10.0, 0.0, 0.0)
    cam.name = "Moved Camera"

print(f"\nAfter action — position: {cam.position}, name: {cam.name}")
assert cam.position == (10.0, 0.0, 0.0)
assert cam.name == "Moved Camera"

root.undo()
print(f"After undo — position: {cam.position}, name: {cam.name}")
assert cam.position == (1.0, 2.0, 3.0)  # restored
assert cam.name == "Camera"

root.redo()
print(f"After redo — position: {cam.position}, name: {cam.name}")
assert cam.position == (10.0, 0.0, 0.0)

# ── 6. Snapshot ───────────────────────────────────────────────────────────

snap = cam.snapshot()
print(f"\nSnapshot: {snap}")
assert snap["uuid"] == "cam"
assert snap["position"] == (10.0, 0.0, 0.0)
assert "distance" not in snap  # computed fields excluded from snapshots

# ── 7. Delete cascade ─────────────────────────────────────────────────────

child = SceneNode(uuid="gc", name="Grandchild")
root.children = ["cam", "light", "gc"]

# Deleting root cascades to all descendants
root.delete()

assert root.resolve("cam") is None
assert root.resolve("light") is None
assert root.resolve("gc") is None
assert root.resolve("root") is None

print("\nAll assertions passed.")
