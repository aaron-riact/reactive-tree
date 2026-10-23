"""Tests for action batching and undo/redo."""

from reactiv_tree import Model, action
from reactiv_tree import fields as field
from reactiv_tree.patch import Patch


def _make_item(uuid: str, value: int = 0):
    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)
    return Item(uuid=uuid, value=value)


# ── action() context manager ──────────────────────────────────────────────


def test_action_batches_patches():
    patches = []

    class Item(Model):
        uuid = field.identifier()
        x = field.Int(default=0)
        y = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))

    assert len(patches) == 0

    with action(obj, "set both"):
        obj.x = 1
        obj.y = 2

    # Handler should have received a single call with two patches
    assert len(patches) == 2
    fields = {p.field for p in patches}
    assert fields == {"x", "y"}


def test_action_no_mutation_emits_nothing():
    patches = []

    class Item(Model):
        uuid = field.identifier()
        x = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))

    with action(obj, "no-op"):
        pass

    assert len(patches) == 0


def test_action_collects_despite_exception():
    patches = []

    class Item(Model):
        uuid = field.identifier()
        x = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))

    try:
        with action(obj, "fail"):
            obj.x = 42
            raise ValueError("boom")
    except ValueError:
        pass

    # Patches should still be flushed (finally clause)
    assert len(patches) == 1
    assert patches[0].new_value == 42


# ── Undo / redo via model convenience methods ──────────────────────────────


def test_model_undo_restores_value():
    obj = _make_item("i1", 10)

    with action(obj, "change"):
        obj.value = 99

    assert obj.value == 99
    obj.undo()
    assert obj.value == 10


def test_model_redo_reapplies_value():
    obj = _make_item("i1", 10)

    with action(obj, "change"):
        obj.value = 99

    obj.undo()
    assert obj.value == 10

    obj.redo()
    assert obj.value == 99


def test_model_can_undo_and_can_redo():
    obj = _make_item("i1", 0)

    assert not obj.can_undo
    assert not obj.can_redo

    with action(obj, "change"):
        obj.value = 5

    assert obj.can_undo
    assert not obj.can_redo

    obj.undo()
    assert not obj.can_undo
    assert obj.can_redo


def test_model_undo_returns_patches():
    obj = _make_item("i1", 10)

    with action(obj, "change"):
        obj.value = 99

    result = obj.undo()
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0].old_value == 99  # inverse: old=99, new=10


def test_undo_twice():
    obj = _make_item("i1", 0)

    with action(obj, "first"):
        obj.value = 10
    with action(obj, "second"):
        obj.value = 20

    obj.undo()
    assert obj.value == 10
    obj.undo()
    assert obj.value == 0


def test_redo_twice():
    obj = _make_item("i1", 0)

    with action(obj, "first"):
        obj.value = 10
    with action(obj, "second"):
        obj.value = 20

    obj.undo()
    obj.undo()
    assert obj.value == 0

    obj.redo()
    assert obj.value == 10
    obj.redo()
    assert obj.value == 20


def test_undo_cuts_branch_on_new_action():
    obj = _make_item("i1", 0)

    with action(obj, "first"):
        obj.value = 10
    with action(obj, "second"):
        obj.value = 20

    obj.undo()  # back to 10
    assert obj.value == 10

    # New action after undo should cut the "second" branch
    with action(obj, "third"):
        obj.value = 30

    assert obj.value == 30

    # Redo should be unavailable (branch was cut)
    assert not obj.can_redo

    # Undo should go back to the value before "third": 10 (from "first")
    obj.undo()
    assert obj.value == 10

    # Undo again to go back to start
    obj.undo()
    assert obj.value == 0


def test_undo_empty_history_returns_empty():
    obj = _make_item("i1", 0)
    result = obj.undo()
    assert result == []


def test_redo_empty_history_returns_empty():
    obj = _make_item("i1", 0)
    result = obj.redo()
    assert result == []


def test_undo_and_redo_multiple_fields():
    class Item(Model):
        uuid = field.identifier()
        x = field.Int(default=0)
        y = field.Int(default=0)

    obj = Item(uuid="i1")
    with action(obj, "set both"):
        obj.x = 1
        obj.y = 2

    assert obj.x == 1 and obj.y == 2

    obj.undo()
    assert obj.x == 0 and obj.y == 0

    obj.redo()
    assert obj.x == 1 and obj.y == 2


# ── Nested actions ────────────────────────────────────────────────────────


def test_nested_actions_are_absorbed():
    """Inner actions should be absorbed into the outer action.

    Only the outermost action emits patches and records in UndoManager.
    """
    patches = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="i1")
    obj.on_patch(lambda p: patches.extend(p))

    with action(obj, "outer"):
        with action(obj, "inner"):
            obj.value = 2
        obj.value = 1
    # ── After both actions exit ────────────────────────────────────

    # Final value should be from the outer action (last write wins)
    assert obj.value == 1

    # Handler should have received exactly one batch with two patches
    assert len(patches) == 2
    values = [p.new_value for p in patches]
    assert 2 in values  # inner mutation
    assert 1 in values  # outer mutation

    # UndoManager should have one action: "outer"
    assert obj.can_undo
    obj.undo()
    assert obj.value == 0  # both mutations reversed
    assert not obj.can_undo


def test_action_records_a_deep_write_once():
    class Node(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: Node)

    root, mid, leaf = Node(uuid="r"), Node(uuid="m"), Node(uuid="l")
    root.children = [mid]
    mid.children = [leaf]
    batches = []
    root.on_patch(batches.append)

    with action(root, "rename"):
        leaf.name = "x"

    # One patch per write, however many ancestors it passes on its way up.
    assert [len(b) for b in batches] == [1]
    assert len(root._undo_manager._history[-1].patches) == 1
