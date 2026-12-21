import random
import pytest
from guild.core import map_layout
from guild.core.navigation_graph import NavigationGraph, domain_of
from guild.i18n import tr

def make(*specs):
    graph = NavigationGraph()
    nodes = []
    for parent_index in specs:
        parent_id = None if parent_index is None else nodes[parent_index].id
        nodes.append(graph.create(parent_id=parent_id))
    return graph, nodes

def check_invariants(graph: NavigationGraph) -> None:
    ids = {n.id for n in graph.nodes()}
    assert len(graph) == len(ids)
    if ids:
        assert graph.active_id in ids
    assert sorted(graph.recent_ids) == sorted(ids)
    for node in graph.nodes():
        if node.parent_id is not None:
            assert node.parent_id in ids
        seen, current = set(), node
        while current.parent_id is not None:
            assert current.id not in seen
            seen.add(current.id)
            current = graph.get(current.parent_id)

def test_first_page_is_active_root():
    graph = NavigationGraph()
    first = graph.create()
    assert first.parent_id is None
    assert graph.active_id == first.id
    assert graph.roots() == [first]

def test_create_child_links_to_parent_and_becomes_active():
    graph, (root, child) = make(None, 0)
    assert child.parent_id == root.id
    assert graph.active_id == child.id
    assert graph.children(root.id) == [child]
    assert graph.parent(child.id) is root
    assert graph.parent(root.id) is None

def test_ids_are_unique_and_never_reused():
    graph, nodes = make(None, 0, 0)
    graph.close(nodes[1].id)
    fresh = graph.create(parent_id=nodes[0].id)
    assert fresh.id not in {n.id for n in nodes}

def test_unknown_parent_or_node_raises():
    graph, _ = make(None)
    with pytest.raises(KeyError):
        graph.create(parent_id=999)
    with pytest.raises(KeyError):
        graph.get(999)
    with pytest.raises(KeyError):
        graph.activate(999)
    with pytest.raises(KeyError):
        graph.close(999)

def test_roots_and_children_follow_creation_order():
    graph, (a, b, c, d) = make(None, None, 0, 0)
    assert [n.id for n in graph.roots()] == [a.id, b.id]
    assert [n.id for n in graph.children(a.id)] == [c.id, d.id]

def test_new_nodes_get_layout_positions():
    graph, (root, first, second) = make(None, 0, 0)
    assert (root.x, root.y) == (0.0, 0.0)
    assert (first.x, first.y) == (map_layout.H, 0.0)
    assert (second.x, second.y) == (map_layout.H, map_layout.V)
    other_root = graph.create()
    assert other_root.x == map_layout.ROOT_X and other_root.y == second.y + map_layout.V

def test_explicit_position_is_respected_and_moves_are_not_reorganized():
    graph, (root,) = make(None)
    graph.move(root.id, 500.0, 300.0)
    graph.create(parent_id=root.id)
    graph.create()
    assert (root.x, root.y) == (500.0, 300.0)
    placed = graph.create(position=(7.0, 9.0))
    assert (placed.x, placed.y) == (7.0, 9.0)

@pytest.mark.parametrize("url, expected", [
    ("https://www.exemplo.com/caminho?q=1", "exemplo.com"),
    ("http://Sub.Exemplo.com:8080/", "sub.exemplo.com"),
    ("https://exemplo.com", "exemplo.com"),
    ("about:blank", ""),
    ("file:///home/a/b.html", ""),
    ("", ""),
    ("http://[::1", ""),
])
def test_domain_of(url, expected):
    assert domain_of(url) == expected

def test_display_title_prefers_title_then_domain_then_default():
    graph = NavigationGraph()
    node = graph.create(url="https://www.exemplo.com/")
    assert node.display_title == "exemplo.com"
    graph.update(node.id, title="  Página de exemplo ")
    assert node.display_title == "Página de exemplo"
    graph.update(node.id, title="   ", url="about:blank")
    assert node.display_title == tr("page.default_title")

def test_update_changes_existing_node_without_creating_another():
    graph, (node,) = make(None)
    graph.update(node.id, title="T", url="https://a.com/")
    graph.update(node.id, url="https://b.com/")
    assert len(graph) == 1
    assert (node.title, node.url) == ("T", "https://b.com/")

def test_activate_updates_recent_order_and_active():
    graph, (a, b, c) = make(None, 0, 0)
    assert graph.recent_ids == [c.id, b.id, a.id]
    graph.activate(a.id)
    assert graph.active_id == a.id
    assert graph.recent_ids == [a.id, c.id, b.id]

def test_background_page_is_least_recent_and_unseen_until_visited():
    graph, (root,) = make(None)
    background = graph.create(parent_id=root.id, activate=False)
    assert graph.active_id == root.id
    assert graph.recent_ids == [root.id, background.id]
    assert background.unseen and graph.has_unseen
    graph.activate(background.id)
    assert not background.unseen and not graph.has_unseen

def test_opening_the_map_clears_the_unseen_dot():
    graph, (root,) = make(None)
    graph.create(parent_id=root.id, activate=False)
    graph.create(parent_id=root.id, activate=False)
    assert graph.has_unseen
    graph.mark_all_seen()
    assert not graph.has_unseen

def test_first_page_is_activated_even_if_background_requested():
    graph = NavigationGraph()
    node = graph.create(activate=False)
    assert graph.active_id == node.id and not node.unseen

def test_close_leaf_active_goes_to_parent():
    graph, (root, leaf) = make(None, 0)
    result = graph.close(leaf.id)
    assert leaf.id not in graph
    assert result.active_id == root.id == graph.active_id
    assert result.new_page is None and result.reparented == ()

def test_close_node_with_children_reparents_them_to_grandparent():
    graph, (root, middle, left, right) = make(None, 0, 1, 1)
    result = graph.close(middle.id)
    assert graph.get(left.id).parent_id == root.id
    assert graph.get(right.id).parent_id == root.id
    assert set(result.reparented) == {left.id, right.id}
    assert middle.id not in graph

def test_close_root_with_children_makes_them_independent_roots():
    graph, (root, first, second) = make(None, 0, 0)
    graph.close(root.id)
    assert graph.get(first.id).parent_id is None
    assert graph.get(second.id).parent_id is None
    assert {n.id for n in graph.roots()} == {first.id, second.id}

def test_close_active_prefers_parent_over_most_recent():
    graph, (root, other, child) = make(None, None, 0)
    graph.activate(other.id)
    graph.activate(child.id)
    result = graph.close(child.id)
    assert result.active_id == root.id

def test_close_active_root_goes_to_most_recently_used():
    graph, (a, b, c) = make(None, None, None)
    graph.activate(a.id)
    graph.activate(c.id)
    graph.activate(b.id)
    result = graph.close(b.id)
    assert result.active_id == c.id

def test_close_active_picks_unvisited_background_page_before_blank():
    graph, (root,) = make(None)
    background = graph.create(activate=False)
    result = graph.close(root.id)
    assert result.active_id == background.id and result.new_page is None

def test_close_non_active_page_keeps_active_unchanged():
    graph, (root, a, b) = make(None, 0, 0)
    graph.activate(a.id)
    result = graph.close(b.id)
    assert graph.active_id == a.id == result.active_id
    graph.close(root.id)
    assert graph.active_id == a.id

def test_close_last_page_is_replaced_by_independent_blank_page():
    graph, (only,) = make(None)
    graph.update(only.id, title="X", url="https://a.com/")
    result = graph.close(only.id)
    assert len(graph) == 1
    new = result.new_page
    assert new is not None and new.id != only.id
    assert new.parent_id is None and new.url == "about:blank" and new.title == ""
    assert graph.active_id == new.id == result.active_id
    assert graph.roots() == [new]

def test_last_page_replacement_in_a_tree_that_shrinks_to_one():
    graph, (root, child) = make(None, 0)
    graph.close(child.id)
    result = graph.close(root.id)
    assert result.new_page is not None and len(graph) == 1

def test_neighbor_by_creation_order_wraps_around():
    graph, (a, b, c) = make(None, 0, 0)
    graph.activate(a.id)
    assert graph.neighbor_by_creation(1) == b.id
    assert graph.neighbor_by_creation(-1) == c.id
    graph.activate(c.id)
    assert graph.neighbor_by_creation(1) == a.id

def test_neighbor_with_single_page_is_itself():
    graph, (only,) = make(None)
    assert graph.neighbor_by_creation(1) == only.id
    assert NavigationGraph().neighbor_by_creation(1) is None

@pytest.mark.parametrize("seed", range(25))
def test_random_operations_keep_invariants(seed):
    rng = random.Random(seed)
    graph = NavigationGraph()
    graph.create()
    for _ in range(300):
        ids = [n.id for n in graph.nodes()]
        action = rng.choice(["child", "root", "background", "activate", "close", "close", "move", "update"])
        if action == "child":
            graph.create(parent_id=rng.choice(ids))
        elif action == "root":
            graph.create()
        elif action == "background":
            graph.create(parent_id=rng.choice(ids + [None]), activate=False)
        elif action == "activate":
            graph.activate(rng.choice(ids))
        elif action == "close":
            graph.close(rng.choice(ids))
        elif action == "move":
            graph.move(rng.choice(ids), rng.uniform(-900, 900), rng.uniform(-900, 900))
        else:
            graph.update(rng.choice(ids), title="t", url="https://x.com/")
        check_invariants(graph)
        assert len(graph) >= 1

def restored_graph():
    from guild.core.session import SessionPage

    pages = [
        SessionPage(4, None, "https://a.com", "A", 10.0, 20.0, 4),
        SessionPage(9, 4, "https://b.com", "B", 30.0, 40.0, 9),
        SessionPage(6, 4, "https://c.com", "C", 50.0, 60.0, 6),
    ]
    graph = NavigationGraph()
    return graph, graph.restore(pages, 6)

def test_restore_keeps_ids_structure_positions_and_creation_order():
    graph, nodes = restored_graph()
    assert [n.id for n in graph.nodes()] == [4, 6, 9]
    assert [n.id for n in nodes] == [4, 6, 9]
    assert graph.get(9).parent_id == 4 and graph.get(4).parent_id is None
    assert (graph.get(9).x, graph.get(9).y) == (30.0, 40.0)
    assert (graph.get(6).title, graph.get(6).url) == ("C", "https://c.com")
    assert [c.id for c in graph.children(4)] == [6, 9]
    check_invariants(graph)

def test_restore_makes_the_saved_page_active_and_most_recent():
    graph, _ = restored_graph()
    assert graph.active_id == 6
    assert graph.recent_ids == [6, 9, 4]
    assert not graph.has_unseen

def test_pages_created_after_a_restore_get_fresh_ids_and_free_positions():
    graph, _ = restored_graph()
    created = graph.create(parent_id=4)
    assert created.id == 10 and created.order == 10
    assert all((created.x, created.y) != (n.x, n.y) for n in graph.nodes() if n.id != created.id)
    assert not map_layout.overlaps((created.x, created.y), (graph.get(9).x, graph.get(9).y))
    check_invariants(graph)

def test_closing_pages_after_a_restore_follows_the_usual_rules():
    graph, _ = restored_graph()
    result = graph.close(6)
    assert result.active_id == 4
    result = graph.close(4)
    assert result.reparented == (9,)
    assert graph.get(9).parent_id is None
    check_invariants(graph)

def test_restore_refuses_a_graph_that_already_has_pages():
    from guild.core.session import SessionPage

    graph = NavigationGraph()
    graph.create()
    with pytest.raises(RuntimeError):
        graph.restore([SessionPage(1, None, "about:blank", "", 0.0, 0.0, 1)], 1)

def test_restore_rejects_an_unknown_active_page():
    from guild.core.session import SessionPage

    with pytest.raises(KeyError):
        NavigationGraph().restore([SessionPage(1, None, "about:blank", "", 0.0, 0.0, 1)], 5)
