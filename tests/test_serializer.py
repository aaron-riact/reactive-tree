"""Tests for per-subscriber patch serializers."""

from reactiv_tree import Model, JsonPatchSerializer, JsonMergePatchSerializer
from reactiv_tree import fields as field


def test_default_handler_receives_raw_patches():
    """Without a serializer, the handler receives Patch objects."""
    patches = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="s1")
    obj.on_patch(lambda p: patches.extend(p))

    obj.value = 42

    assert len(patches) == 1
    assert patches[0].op == "replace"
    assert patches[0].uuid == "s1"
    assert patches[0].new_value == 42


def test_json_patch_serializer():
    """Handler with JsonPatchSerializer receives RFC 6902 format."""
    received = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="s2")
    obj.on_patch(lambda p: received.extend(p), serializer=JsonPatchSerializer())

    obj.value = 99

    assert len(received) == 1
    entry = received[0]
    assert entry["op"] == "replace"
    assert entry["path"] == "/uuid/s2/value"
    assert entry["value"] == 99


def test_json_merge_patch_serializer():
    """Handler with JsonMergePatchSerializer receives a single dict."""
    received = []

    class Item(Model):
        uuid = field.identifier()
        x = field.Int(default=0)
        y = field.Int(default=0)

    obj = Item(uuid="s3")
    obj.on_patch(lambda p: received.append(p), serializer=JsonMergePatchSerializer())

    obj.x = 10
    obj.y = 20

    # Merge patch folds all changes into one dict after batching?
    # Actually each mutation is separate — merge patch per call.
    assert len(received) == 2
    assert received[0] == {"x": 10}
    assert received[1] == {"y": 20}


def test_mixed_serializers():
    """Different subscribers can use different serializers."""
    raw = []
    json_patch = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="s4")
    obj.on_patch(lambda p: raw.extend(p))
    obj.on_patch(lambda p: json_patch.extend(p), serializer=JsonPatchSerializer())

    obj.value = 7

    assert len(raw) == 1
    assert raw[0].new_value == 7

    assert len(json_patch) == 1
    assert json_patch[0]["value"] == 7


def test_serializer_with_action():
    """Patches inside an action are still serialised per-subscriber."""
    raw = []
    json_patch = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)

    obj = Item(uuid="s5")
    obj.on_patch(lambda p: raw.extend(p))
    obj.on_patch(lambda p: json_patch.extend(p), serializer=JsonPatchSerializer())

    from reactiv_tree import action

    with action(obj, "test"):
        obj.value = 100

    assert len(raw) == 1
    assert raw[0].new_value == 100

    assert len(json_patch) == 1
    assert json_patch[0]["value"] == 100
