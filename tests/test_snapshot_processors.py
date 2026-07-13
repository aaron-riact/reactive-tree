"""Tests for snapshot pre/post processors (per-field and per-model)."""

from reactiv_tree import Model
from reactiv_tree import fields as field
from reactiv_tree.snapshot import get_snapshot, apply_snapshot


# ── Per-field processors ──────────────────────────────────────────────────


def test_per_field_to_snapshot():
    class Item(Model):
        uuid = field.identifier()
        version = field.Int(default=1).with_snapshot_processor(
            to_snapshot=lambda v: f"v{v}",
        )

    item = Item(uuid="i1", version=3)
    snap = item.snapshot()
    assert snap["version"] == "v3"


def test_per_field_from_snapshot():
    class Item(Model):
        uuid = field.identifier()
        version = field.Int(default=1).with_snapshot_processor(
            from_snapshot=lambda v: int(str(v).lstrip("v")),
        )

    item = Item(uuid="i1", version=1)
    apply_snapshot(item, {"version": "v5"})
    assert item.version == 5


def test_per_field_round_trip():
    class Item(Model):
        uuid = field.identifier()
        version = field.Int(default=1).with_snapshot_processor(
            from_snapshot=lambda v: int(str(v).lstrip("v")),
            to_snapshot=lambda v: f"v{v}",
        )

    item = Item(uuid="i1", version=3)
    snap = item.snapshot()
    assert snap["version"] == "v3"

    apply_snapshot(item, {"version": "v7"})
    assert item.version == 7


def test_per_field_processor_not_called_on_children():
    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()
        children = field.Children(lambda: Item)
        name = field.String().with_snapshot_processor(
            to_snapshot=lambda v: v.upper(),
        )

    root = Item(uuid="root", name="root")
    child = Item(uuid="c1", name="child")
    root.children = ["c1"]

    snap = root.snapshot()
    assert snap["name"] == "ROOT"
    assert snap["children"][0]["name"] == "CHILD"


def test_per_field_preserves_default_when_not_set():
    """Fields without processors should work as before."""

    class Item(Model):
        uuid = field.identifier()
        name = field.String(default="hello")

    item = Item(uuid="i1")
    snap = item.snapshot()
    assert snap["name"] == "hello"

    apply_snapshot(item, {"name": "world"})
    assert item.name == "world"


# ── Per-model processors ──────────────────────────────────────────────────


def test_per_model_to_snapshot_processor():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

        class Meta:
            @staticmethod
            def to_snapshot_processor(snap, model):
                snap["meta_name"] = snap.pop("name")
                return snap

    item = Item(uuid="i1", name="test")
    snap = item.snapshot()
    assert "name" not in snap
    assert snap["meta_name"] == "test"


def test_per_model_from_snapshot_processor():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

        class Meta:
            @staticmethod
            def from_snapshot_processor(data):
                if "meta_name" in data:
                    data["name"] = data.pop("meta_name")
                return data

    item = Item(uuid="i1", name="old")
    apply_snapshot(item, {"meta_name": "new"})
    assert item.name == "new"


def test_per_model_round_trip():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

        class Meta:
            @staticmethod
            def to_snapshot_processor(snap, model):
                snap["meta_name"] = snap.pop("name")
                return snap

            @staticmethod
            def from_snapshot_processor(data):
                if "meta_name" in data:
                    data["name"] = data.pop("meta_name")
                return data

    item = Item(uuid="i1", name="hello")
    snap = item.snapshot()
    assert snap["meta_name"] == "hello"
    assert "name" not in snap

    apply_snapshot(item, snap)
    assert item.name == "hello"


def test_per_model_processor_receives_model_instance():
    received = []

    class Item(Model):
        uuid = field.identifier()
        name = field.String()

        class Meta:
            @staticmethod
            def to_snapshot_processor(snap, model):
                received.append(model.uuid)
                return snap

    item = Item(uuid="i1", name="test")
    item.snapshot()
    assert received == ["i1"]


def test_model_without_meta_works():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

    item = Item(uuid="i1", name="test")
    snap = item.snapshot()
    assert snap == {"uuid": "i1", "name": "test"}

    apply_snapshot(item, {"name": "updated"})
    assert item.name == "updated"


def test_model_with_empty_meta_works():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()

        class Meta:
            pass

    item = Item(uuid="i1", name="test")
    snap = item.snapshot()
    assert snap == {"uuid": "i1", "name": "test"}


def test_per_model_processor_with_children():
    class Item(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: Item)

        class Meta:
            @staticmethod
            def to_snapshot_processor(snap, model):
                snap["_type"] = type(model).__name__
                return snap

    root = Item(uuid="root", name="root")
    child = Item(uuid="c1", name="child")
    root.children = ["c1"]

    snap = root.snapshot()
    assert snap["_type"] == "Item"
    assert snap["children"][0]["_type"] == "Item"


# ── Versioning example ────────────────────────────────────────────────────


def test_version_migration():
    """Simulate a model that changed a field name between versions."""

    class Item(Model):
        uuid = field.identifier()
        first_name = field.String(default="")
        last_name = field.String(default="")

        class Meta:
            @staticmethod
            def from_snapshot_processor(data):
                # Migrate v1: fullName -> firstName + lastName
                if "fullName" in data and "first_name" not in data:
                    parts = data.pop("fullName").split(" ", 1)
                    data["first_name"] = parts[0]
                    data["last_name"] = parts[1] if len(parts) > 1 else ""
                return data

    item = Item(uuid="i1", first_name="", last_name="")
    apply_snapshot(item, {"fullName": "John Doe"})
    assert item.first_name == "John"
    assert item.last_name == "Doe"
