"""Basic smoke tests for reactiv-tree."""

from reactiv_tree import Model
from reactiv_tree import fields as field
from reactiv_tree.snapshot import apply_snapshot


def test_scalar_field():
    class Todo(Model):
        uuid = field.identifier()
        title = field.String()
        done = field.Bool(default=False)

    todo = Todo(uuid="1", title="Write docs")
    assert todo.title == "Write docs"
    assert todo.done is False

    todo.title = "Edited"
    assert todo.title == "Edited"


def test_default_values():
    class Cfg(Model):
        uuid = field.identifier()
        count = field.Int(default=42)
        ratio = field.Float(default=1.5)
        tags = field.Tuple(default=("a", "b"))

    c = Cfg(uuid="cfg-1")
    assert c.count == 42
    assert c.ratio == 1.5
    assert c.tags == ("a", "b")


def test_identifier_immutable():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

    item = Item(uuid="abc")
    try:
        item.uuid = "xyz"
        assert False, "should raise"
    except AttributeError:
        pass


def test_patch_emission():
    patches = []

    class Sensor(Model):
        uuid = field.identifier()
        value = field.Float()

    s = Sensor(uuid="s1", value=0.0)
    s.on_patch(lambda p: patches.extend(p))

    s.value = 42.0
    assert len(patches) == 1
    assert patches[0].op == "replace"
    assert patches[0].uuid == "s1"
    assert patches[0].field == "value"
    assert patches[0].new_value == 42.0
    assert patches[0].old_value == 0.0


def test_identity_map_resolve():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()

    root = Node(uuid="root", name="root")
    child = Node(uuid="child-1", name="child-1")

    resolved = root.resolve("child-1")
    assert resolved is not None
    assert resolved is child
    assert resolved.name == "child-1"


def test_snapshot():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()
        value = field.Int(default=0)

    n = Node(uuid="n1", name="test", value=7)
    snap = n.snapshot()
    assert snap["uuid"] == "n1"
    assert snap["name"] == "test"
    assert snap["value"] == 7


def test_children_basic():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="parent", name="parent")
    child_a = SceneNode(uuid="a", name="A")
    child_b = SceneNode(uuid="b", name="B")

    parent.children = ["a", "b"]

    children = parent.children
    assert len(children) == 2
    assert children[0] is child_a
    assert children[1] is child_b
    assert parent.resolve("a") is child_a
    assert parent.resolve("b") is child_b


def test_children_assignment_with_model_objects():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="parent", name="parent")
    child_a = SceneNode(uuid="a", name="A")
    child_b = SceneNode(uuid="b", name="B")

    # Assign model objects directly (like MST)
    parent.children = [child_a, child_b]
    children = parent.children
    assert len(children) == 2
    assert children[0] is child_a
    assert children[1] is child_b


def test_children_mixed_assignment():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="parent", name="parent")
    child_a = SceneNode(uuid="a", name="A")
    child_b = SceneNode(uuid="b", name="B")

    # Mixed list: UUID string + model object (backward compat)
    parent.children = ["a", child_b]
    children = parent.children
    assert len(children) == 2
    assert children[0] is child_a
    assert children[1] is child_b


def test_computed_field():
    class Rect(Model):
        uuid = field.identifier()
        width = field.Float(default=1.0)
        height = field.Float(default=1.0)
        area = field.computed(lambda self: self.width * self.height)

    r = Rect(uuid="r1", width=3.0, height=4.0)
    assert r.area == 12.0

    r.width = 5.0
    assert r.area == 20.0


def test_computed_field_immutable():
    class Rect(Model):
        uuid = field.identifier()
        width = field.Float()
        area = field.computed(lambda self: self.width * 2)

    r = Rect(uuid="r1", width=3.0)
    try:
        r.area = 99.0
        assert False, "should raise"
    except AttributeError:
        pass


def test_parent_field_auto_populated():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="p1", name="parent")
    child = SceneNode(uuid="c1", name="child")

    assert child.parent is None

    parent.children = ["c1"]
    assert child.parent == "p1"

    parent.children = []
    assert child.parent is None


def test_parent_field_immutable():
    class Node(Model):
        uuid = field.identifier()
        parent = field.Parent()

    n = Node(uuid="n1")
    try:
        n.parent = "should-fail"
        assert False, "should raise"
    except AttributeError:
        pass


def test_parent_field_in_snapshot():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="p1", name="parent")
    child = SceneNode(uuid="c1", name="child")
    parent.children = ["c1"]

    snap = child.snapshot()
    assert snap["parent"] == "p1"


def test_detach_leaf_node():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: Node)

    parent = Node(uuid="parent", name="parent")
    child = Node(uuid="c1", name="child")
    parent.children = ["c1"]

    assert parent.children == [child]

    child.detach()

    # Removed from parent
    assert parent.children == []
    # Removed from identity map
    assert child.resolve("c1") is None
    # Child object still alive
    assert child.name == "child"


def test_detach_with_children():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="root", name="root")
    group = SceneNode(uuid="group", name="group")
    child_a = SceneNode(uuid="a", name="A")
    child_b = SceneNode(uuid="b", name="B")
    root.children = ["group"]
    group.children = ["a", "b"]

    group.detach()

    # Group removed from parent
    assert root.children == []
    # Group gone from identity map
    assert root.resolve("group") is None
    # Children still in identity map (not cascade-deleted)
    assert root.resolve("a") is child_a
    assert root.resolve("b") is child_b
    # Children still findable through the group
    assert group.children == [child_a, child_b]


def test_detach_and_re_attach():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="root", name="root")
    child = SceneNode(uuid="c1", name="child")
    root.children = ["c1"]

    assert child.parent == "root"

    child.detach()

    assert child.parent is None
    assert root.children == []

    # Re-attach to the same parent
    root.children = [child]
    assert root.children == [child]
    assert child.parent == "root"
    assert root.resolve("c1") is child


def test_detach_and_re_attach_to_different_parent():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    old_parent = SceneNode(uuid="old", name="old")
    new_parent = SceneNode(uuid="new", name="new")
    child = SceneNode(uuid="c1", name="child")
    old_parent.children = ["c1"]

    child.detach()
    new_parent.children = [child]

    assert old_parent.children == []
    assert new_parent.children == [child]
    assert child.parent == "new"


def test_detach_no_parent():
    """Detaching a root node (no parent) just unregisters it."""
    class Node(Model):
        uuid = field.identifier()
        name = field.String()

    n = Node(uuid="n1", name="orphan")
    assert n.resolve("n1") is n

    n.detach()
    assert n.resolve("n1") is None
    assert n.name == "orphan"  # Still alive


def test_detach_twice_is_safe():
    class Node(Model):
        uuid = field.identifier()

    n = Node(uuid="n1")
    n.detach()
    n.detach()  # Should not raise


def test_detach_after_delete_is_safe():
    class Node(Model):
        uuid = field.identifier()

    n = Node(uuid="n1")
    n.delete()
    n.detach()  # Should not raise


def test_delete_leaf_node():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()

    n = Node(uuid="n1", name="leaf")
    uid = n._my_uuid()
    n.delete()

    # Node should be gone from identity map
    assert n.resolve("n1") is None


def test_delete_removes_from_parent():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    parent = SceneNode(uuid="p1", name="parent")
    child = SceneNode(uuid="c1", name="child")
    parent.children = ["c1"]

    child.delete()
    assert parent.children == []
    assert child.resolve("c1") is None


def test_delete_removes_from_parent_no_parent_field():
    """When child has no Parent field, delete still works but can't
    find the parent to remove itself from."""
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="p1", name="parent")
    child = SceneNode(uuid="c1", name="child")
    root.children = ["c1"]

    # Without a Parent field, child can't find its parent to
    # remove itself.  The UUID remains in the signal but
    # resolving returns None, so children appears empty.
    child.delete()
    assert len(root.children) == 0
    # But child is gone from identity map
    assert child.resolve("c1") is None


def test_delete_cascades_to_children():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="root", name="root")
    child = SceneNode(uuid="c1", name="child")
    grandchild = SceneNode(uuid="gc1", name="grandchild")
    root.children = ["c1"]
    child.children = ["gc1"]

    root.delete()

    # All nodes should be gone from identity map
    assert root.resolve("root") is None
    assert root.resolve("c1") is None
    assert root.resolve("gc1") is None


def test_delete_emits_patch():
    patches = []

    class Node(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    n = Node(uuid="n1")
    n.on_patch(lambda p: patches.extend(p))

    n.delete()

    assert len(patches) == 1
    assert patches[0].op == "delete"
    assert patches[0].uuid == "n1"


def test_delete_of_unregistered_node_is_safe():
    class Node(Model):
        uuid = field.identifier()

    n = Node(uuid="n1")
    n.delete()  # first delete
    n.delete()  # second delete — should not raise


def test_apply_snapshot_round_trip():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        value = field.Int(default=0)
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="root", name="root", value=1)
    child = SceneNode(uuid="c1", name="child", value=2)
    grandchild = SceneNode(uuid="gc1", name="gc", value=3)
    root.children = ["c1"]
    child.children = ["gc1"]

    # Snapshot, modify a value, apply, verify
    snap = root.snapshot()
    snap["value"] = 99
    snap["children"][0]["value"] = 88
    snap["children"][0]["children"][0]["value"] = 77

    apply_snapshot(root, snap)

    assert root.value == 99
    c1 = root.resolve("c1")
    gc1 = root.resolve("gc1")
    assert c1 is not None and gc1 is not None
    assert c1.value == 88
    assert gc1.value == 77
    # Structural sharing — same nodes, not new copies
    assert c1 is child
    assert gc1 is grandchild


def test_apply_snapshot_creates_missing_nodes():
    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    root = SceneNode(uuid="root", name="root")

    # Snapshot includes a child that doesn't exist yet
    snap = root.snapshot()
    snap["children"] = [
        {"uuid": "new-child", "name": "auto-created", "children": []},
    ]

    apply_snapshot(root, snap)

    child = root.resolve("new-child")
    assert child is not None
    assert child.name == "auto-created"
    assert child.parent == "root"
    assert len(root.children) == 1
    assert root.children[0] is child


def test_snapshot_includes_type_for_subclass():
    class Base(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: Base)

    class Extended(Base):
        extra = field.String(default="")

    root = Base(uuid="root-typed", name="root")
    child = Extended(uuid="ext-typed", name="extended", extra="value")
    root.children = ["ext-typed"]

    snap = root.snapshot()
    child_snap = snap["children"][0]
    assert child_snap["$type"] == "Extended"
    assert child_snap["extra"] == "value"


def test_snapshot_no_type_for_same_class():
    class Base(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: Base)

    root = Base(uuid="root-no-type", name="root")
    child = Base(uuid="child-no-type", name="child")
    root.children = ["child-no-type"]

    snap = root.snapshot()
    child_snap = snap["children"][0]
    assert "$type" not in child_snap


def test_apply_snapshot_with_registry():
    class Base(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: Base)

    class Extended(Base):
        extra = field.String(default="")

    root = Base(uuid="root2", name="root")
    snap = root.snapshot()
    snap["children"] = [
        {"uuid": "ext-child", "name": "typed-child", "extra": "wow",
         "$type": "Extended", "children": []},
    ]

    apply_snapshot(root, snap, model_registry={"Extended": Extended})

    child = root.resolve("ext-child")
    assert child is not None
    assert child.name == "typed-child"
    assert isinstance(child, Extended)
    assert child.extra == "wow"


def test_apply_snapshot_registry_fallback_to_factory():
    """When no $type is provided, registry lookup is skipped and
    factory is used as a fallback."""
    class Base(Model):
        uuid = field.identifier()
        name = field.String()
        children = field.Children(lambda: Base)

    root = Base(uuid="root3", name="root")
    snap = root.snapshot()
    snap["children"] = [
        {"uuid": "no-type-child", "name": "no-type", "children": []},
    ]

    apply_snapshot(root, snap, model_registry={"Extended": type(None)})

    child = root.resolve("no-type-child")
    assert child is not None
    assert isinstance(child, Base)
    assert child.name == "no-type"


def test_identity_map_snapshot():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()

    _ = Node(uuid="id-snap-a", name="A")
    _ = Node(uuid="id-snap-b", name="B")

    from reactiv_tree.identity import IdentityMap
    snap = IdentityMap.get_instance().snapshot()
    assert snap["id-snap-a"] == "Node"
    assert snap["id-snap-b"] == "Node"


def test_identity_map_all():
    class Node(Model):
        uuid = field.identifier()

    n1 = Node(uuid="all-a")
    n2 = Node(uuid="all-b")

    from reactiv_tree.identity import IdentityMap
    all_models = IdentityMap.get_instance().all()
    assert n1 in all_models
    assert n2 in all_models


def test_enum_field_validates_on_init():
    class Item(Model):
        uuid = field.identifier()
        color = field.Enum(["red", "green", "blue"])

    item = Item(uuid="e1", color="red")
    assert item.color == "red"


def test_enum_field_raises_on_invalid_value():
    class Item(Model):
        uuid = field.identifier()
        color = field.Enum(["red", "green", "blue"])

    item = Item(uuid="e2", color="red")
    try:
        item.color = "yellow"
        assert False, "should raise"
    except ValueError:
        pass


def test_enum_field_accepts_valid_value():
    class Item(Model):
        uuid = field.identifier()
        color = field.Enum(["red", "green", "blue"])

    item = Item(uuid="e3", color="red")
    item.color = "green"
    assert item.color == "green"


def test_emit_add_child():
    class Node(Model):
        uuid = field.identifier()
        children = field.Children(lambda: Node)

    parent = Node(uuid="p-child")
    patches = []
    parent.on_patch(lambda p: patches.extend(p))

    from reactiv_tree import emit_add_child
    result = emit_add_child(parent, "children", "child-uuid")
    assert len(result) == 1
    p = result[0]
    assert p.op == "add"
    assert p.uuid == "p-child"
    assert p.field == "children"
    assert p.new_value == "child-uuid"


def test_emit_remove_child():
    class Node(Model):
        uuid = field.identifier()
        children = field.Children(lambda: Node)

    parent = Node(uuid="p-remove-child")
    patches = []
    parent.on_patch(lambda p: patches.extend(p))

    from reactiv_tree import emit_remove_child
    result = emit_remove_child(parent, "children", "child-uuid")
    assert len(result) == 1
    p = result[0]
    assert p.op == "remove"
    assert p.uuid == "p-remove-child"
    assert p.field == "children"
    assert p.old_value == "child-uuid"


def test_emit_add_child_no_uuid_returns_empty():
    from reactiv_tree import emit_add_child

    class NoUUID(Model):
        name = field.String()

    obj = NoUUID(name="nope")
    result = emit_add_child(obj, "children", "x")
    assert result == []


def test_computed_field_skipped_in_snapshot():
    class Rect(Model):
        uuid = field.identifier()
        width = field.Float(default=1.0)
        height = field.Float(default=1.0)
        area = field.computed(lambda self: self.width * self.height)

    r = Rect(uuid="r1", width=3.0, height=4.0)
    snap = r.snapshot()
    assert snap["uuid"] == "r1"
    assert snap["width"] == 3.0
    assert snap["height"] == 4.0
    assert "area" not in snap


# ── SubModel ──────────────────────────────────────────────────────────────────


def test_submodel_create_and_read():
    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)
        z = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String(default="")
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="n1", name="test")
    assert isinstance(node.position, Vec3)
    assert node.position.x == 0.0
    assert node.position.y == 0.0
    assert node.position.z == 0.0


def test_submodel_write_subfield():
    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)
        z = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="n1")
    node.position.x = 5.0
    node.position.y = 3.0
    assert node.position.x == 5.0
    assert node.position.y == 3.0
    assert node.position.z == 0.0


def test_submodel_replace_whole():
    class Vec3(Model):
        x = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="n1")
    node.position.x = 5.0
    node.position = Vec3(x=99.0)
    assert node.position.x == 99.0


def test_submodel_replace_from_namedtuple():
    from collections import namedtuple
    Vec3Data = namedtuple("Vec3Data", ["x", "y", "z"])

    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)
        z = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="n2")
    node.position.x = 1.0
    node.position = Vec3Data(7.0, 8.0, 9.0)
    assert node.position.x == 7.0
    assert node.position.y == 8.0
    assert node.position.z == 9.0


def test_submodel_emits_scoped_patch():
    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String(default="")
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="scope-1")
    patches: list = []
    node.on_patch(lambda p: patches.extend(p))

    node.position.x = 42.0

    assert len(patches) == 1
    p = patches[0]
    assert p.op == "replace"
    assert p.uuid == "scope-1"
    assert p.field == "position/x"
    assert p.new_value == 42.0
    assert p.old_value == 0.0


def test_submodel_snapshot_nested():
    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)
        z = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String(default="")
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="snap-1", name="cube")
    node.position.x = 1.0
    node.position.y = 2.0
    node.position.z = 3.0

    snap = node.snapshot()
    assert snap["uuid"] == "snap-1"
    assert snap["name"] == "cube"
    assert snap["position"] == {"x": 1.0, "y": 2.0, "z": 3.0}


def test_submodel_in_snapshot_is_not_stub():
    class Vec3(Model):
        x = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        pos = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="a")
    snap = node.snapshot()
    # Submodel is embedded, not a $ref stub
    assert "$ref" not in str(snap)
    assert snap["pos"] == {"x": 0.0}


def test_submodel_not_in_identity_map():
    class Vec3(Model):
        x = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        pos = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="id-test")
    from reactiv_tree.identity import IdentityMap
    im = IdentityMap.get_instance()
    # node itself is registered
    assert im.resolve("id-test") is node
    # Vec3 has no uuid → not in identity map
    # Even Vec3s with uuid should not be registered since
    # SubModel skips identity registration
    all_items = im.all()
    for item in all_items:
        assert not isinstance(item, Vec3), "SubModel should not be in identity map"


def test_apply_snapshot_restores_submodel():
    class Vec3(Model):
        x = field.Float(default=0.0)
        y = field.Float(default=0.0)

    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String(default="")
        position = field.SubModel(lambda: Vec3)

    node = SceneNode(uuid="restore-1", name="before")
    node.position.x = 10.0

    snap = node.snapshot()
    snap["position"]["x"] = 99.0
    snap["name"] = "after"

    apply_snapshot(node, snap)

    assert node.name == "after"
    assert node.position.x == 99.0
    assert node.position.y == 0.0


def test_an_effect_does_not_depend_on_the_field_it_writes():
    from reaktiv import Effect

    class Pair(Model):
        uuid = field.identifier()
        source = field.Int(default=1)
        doubled = field.Int(default=0)
        twice = field.computed(lambda s: s.source * 2)  # keeps fields as signals

    pair = Pair(uuid="p")
    runs = []

    def copy():
        runs.append(1)
        pair.doubled = pair.source * 2

    effect = Effect(copy)
    pair.doubled = 99   # written from outside: the effect read only `source`

    assert len(runs) == 1
    pair.source = 5
    assert len(runs) == 2 and pair.doubled == 10
    effect.dispose()
