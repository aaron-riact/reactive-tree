"""A write reaches the handlers of the ancestors it has *now*.

The models a write notifies are cached per model; these are the changes
that must throw that cache away.
"""

import pytest

from reactiv_tree import Model
from reactiv_tree import fields as field
from reactiv_tree.identity import IdentityMap
from reactiv_tree.middleware import suppress_field


@pytest.fixture(autouse=True)
def fresh_identity_map():
    # The tests reuse uuids; a node left registered by one would answer
    # for its namesake in the next.
    IdentityMap.reset()


class Node(Model):
    uuid = field.identifier()
    name = field.String()
    parent = field.Parent()
    children = field.Children(lambda: Node)


def test_a_moved_node_notifies_its_new_parent():
    old, new, leaf = Node(uuid="old"), Node(uuid="new"), Node(uuid="leaf")
    old.children = [leaf]
    seen_old, seen_new = [], []
    old.on_patch(seen_old.extend)
    new.on_patch(seen_new.extend)
    leaf.name = "a"

    old.children = []
    new.children = [leaf]
    seen_old.clear()
    leaf.name = "b"

    assert seen_old == []
    assert [p.new_value for p in seen_new if p.field == "name"] == ["b"]


def test_a_handler_added_after_a_write_hears_the_next_one():
    root, leaf = Node(uuid="root"), Node(uuid="leaf")
    root.children = [leaf]
    leaf.name = "a"

    seen = []
    root.on_patch(seen.extend)
    leaf.name = "b"

    assert [p.new_value for p in seen] == ["b"]


def test_middleware_added_after_a_write_filters_the_next_one():
    root, mid, leaf = Node(uuid="root"), Node(uuid="mid"), Node(uuid="leaf")
    root.children = [mid]
    mid.children = [leaf]
    seen = []
    root.on_patch(seen.extend)
    leaf.name = "a"

    # On a node that notified nothing before, so it is not yet on the list.
    mid.add_middleware(suppress_field("name"))
    seen.clear()
    leaf.name = "b"

    assert seen == []


def test_a_detached_node_no_longer_notifies_its_old_parent():
    root, leaf = Node(uuid="root"), Node(uuid="leaf")
    root.children = [leaf]
    seen = []
    root.on_patch(seen.extend)
    leaf.name = "a"

    leaf.detach()
    seen.clear()
    leaf.name = "b"

    assert seen == []
