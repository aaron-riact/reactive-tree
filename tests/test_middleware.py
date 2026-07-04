"""Tests for patch interception middleware."""

from reactiv_tree import Model, suppress_field, suppress_kind
from reactiv_tree import fields as field


def test_middleware_pass_through():
    """Default middleware that does nothing passes patches through."""
    patches = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))

    # Add a no-op middleware
    obj.add_middleware(lambda p, *, model: p)

    obj.value = 42
    assert len(patches) == 1
    assert patches[0].new_value == 42


def test_middleware_suppress_by_field():
    """suppress_field prevents patches for the named field."""
    patches = []

    class Item(Model):
        uuid = field.identifier()
        visible = field.String()
        _cache = field.String()

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))
    obj.add_middleware(suppress_field("_cache"))

    obj.visible = "yes"
    assert len(patches) == 1
    assert patches[0].field == "visible"

    obj._cache = "secret"
    # _cache change should not produce a patch
    assert len(patches) == 1


def test_middleware_suppress_by_kind():
    """suppress_kind prevents patches of a given operation type."""
    patches = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))
    obj.add_middleware(suppress_kind("delete"))

    obj.value = 5
    assert len(patches) == 1

    obj.delete()
    # delete patch should be suppressed
    assert len(patches) == 1


def test_middleware_can_transform_patch():
    """Middleware can modify patch values."""

    patches = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    def clamp(p, *, model):
        if p.field == "value" and isinstance(p.new_value, int):
            p.new_value = max(0, min(100, p.new_value))
        return p

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))
    obj.add_middleware(clamp)

    obj.value = 200
    assert patches[0].new_value == 100

    obj.value = -5
    assert patches[-1].new_value == 0


def test_middleware_runs_in_order():
    """Multiple middleware run in registration order."""

    order: list[str] = []

    def first(p, *, model):
        order.append("first")
        return p

    def second(p, *, model):
        order.append("second")
        return p

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.add_middleware(first)
    obj.add_middleware(second)

    obj.value = 1
    assert order == ["first", "second"]


def test_middleware_early_suppress_stops_chain():
    """If a middleware returns None, later middleware are skipped."""

    def blocker(p, *, model):
        if p.field == "value":
            return None
        return p

    seen: list[str] = []

    def tracker(p, *, model):
        seen.append(p.field)
        return p

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)
        name = field.String()

    obj = Item(uuid="i1")
    obj.add_middleware(blocker)
    obj.add_middleware(tracker)

    obj.value = 42
    assert len(seen) == 0  # tracker never called

    obj.name = "hello"
    assert seen == ["name"]  # tracker called for non-blocked field


def test_middleware_sees_correct_model():
    """The model parameter passed to middleware is the originator."""
    models_seen: list[str] = []

    class SceneNode(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: SceneNode)

    def tracker(p, *, model):
        models_seen.append(model.uuid)
        return p

    root = SceneNode(uuid="root")
    child = SceneNode(uuid="child")

    root.add_middleware(tracker)
    child.add_middleware(tracker)

    root.name = "renamed"
    child.name = "child-renamed"

    # root's middleware should see root's patches; child's middleware child's
    assert models_seen == ["root", "child"]


def test_middleware_does_not_affect_action_undo():
    """Suppressed patches should not affect undo history."""

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)
        _internal = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.add_middleware(suppress_field("_internal"))

    from reactiv_tree import action

    with action(obj, "change value and internal"):
        obj.value = 10
        obj._internal = 99

    assert obj.value == 10
    assert obj._internal == 99

    obj.undo()
    # value should be restored; _internal is suppressed from patches but
    # still mutated — undo applies inverse patches for value only
    assert obj.value == 0
    # _internal was changed (signal.set() was called) but since its
    # patches are suppressed, undo doesn't restore it
    assert obj._internal == 99
