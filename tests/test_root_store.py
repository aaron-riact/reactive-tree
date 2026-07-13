"""Tests for RootStore and lifecycle hooks (on_attach / on_detach)."""

from reactiv_tree import Model, RootStore, get_root
from reactiv_tree import fields as field


def test_root_store_basic():
    class App(RootStore):
        uuid = field.identifier()
        name = field.String()

    root = App(uuid="root", name="test")
    assert root._root_store is root
    assert get_root(root) is root


def test_get_root_returns_none_for_orphan():
    class Node(Model):
        uuid = field.identifier()

    n = Node(uuid="n1")
    assert get_root(n) is None


def test_on_attach_fires_when_added_to_root_store():
    attached = []

    class Item(Model):
        uuid = field.identifier()
        value = field.Int(default=0)
        parent = field.Parent()

        def on_attach(self, root):
            attached.append((self.uuid, root))

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    assert attached == []

    root.children = ["c1"]

    assert len(attached) == 1
    assert attached[0] == ("c1", root)


def test_on_attach_fires_recursively():
    attached = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()
        children = field.Children(lambda: Item)

        def on_attach(self, root):
            attached.append(self.uuid)

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    parent = Item(uuid="parent")
    child = Item(uuid="child")
    parent.children = ["child"]

    root.children = ["parent"]

    assert "parent" in attached
    assert "child" in attached
    assert attached.index("parent") < attached.index("child")


def test_on_detach_fires_when_removed_from_root_store():
    detached = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()
        children = field.Children(lambda: Item)

        def on_detach(self):
            detached.append(self.uuid)

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]
    assert detached == []

    root.children = []
    assert detached == ["c1"]


def test_on_detach_fires_on_detach_method_call():
    detached = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()
        children = field.Children(lambda: Item)

        def on_detach(self):
            detached.append(self.uuid)

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    grandchild = Item(uuid="gc1")
    root.children = ["c1"]
    child.children = ["gc1"]
    assert detached == []

    child.detach()
    assert "c1" in detached
    assert "gc1" in detached


def test_on_detach_fires_recursively():
    detached = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()
        children = field.Children(lambda: Item)

        def on_detach(self):
            detached.append(self.uuid)

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    parent = Item(uuid="parent")
    child = Item(uuid="child")
    parent.children = ["child"]
    root.children = ["parent"]

    root.children = []
    assert "parent" in detached
    assert "child" in detached


def test_on_attach_fires_on_re_attach_after_detach():
    lifecycle = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()

        def on_attach(self, root):
            lifecycle.append(("attach", self.uuid))

        def on_detach(self):
            lifecycle.append(("detach", self.uuid))

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]
    child.detach()
    root.children = [child]

    assert lifecycle == [
        ("attach", "c1"),
        ("detach", "c1"),
        ("attach", "c1"),
    ]


def test_get_root_returns_root_store():
    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]

    assert get_root(root) is root
    assert get_root(child) is root


def test_get_root_returns_none_after_detach():
    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]

    child.detach()
    assert get_root(child) is None


def test_model_without_on_attach_or_on_detach():
    """Models that don't define hooks should work fine."""

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]  # should not raise
    child.detach()           # should not raise


def test_on_attach_receives_root_instance():
    received = []

    class Item(Model):
        uuid = field.identifier()
        parent = field.Parent()

        def on_attach(self, root):
            received.append(root)

    class App(RootStore):
        uuid = field.identifier()
        children = field.Children(lambda: Item)

    root = App(uuid="root")
    child = Item(uuid="c1")
    root.children = ["c1"]

    assert len(received) == 1
    assert received[0] is root


def test_root_store_is_not_required():
    """Models can be used without any RootStore at all."""
    class Node(Model):
        uuid = field.identifier()
        name = field.String()
        parent = field.Parent()
        children = field.Children(lambda: Node)

    root = Node(uuid="root", name="root")
    child = Node(uuid="c1", name="child")
    root.children = ["c1"]

    assert root.children == [child]
    assert child.parent == "root"
    assert get_root(child) is None
