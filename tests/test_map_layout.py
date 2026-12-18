import pytest

from guild.core import map_layout as ml

def test_first_root_is_at_origin():
    assert ml.position_for_root([]) == (0.0, 0.0)

def test_new_root_goes_below_the_lowest_node():
    occupied = [(0.0, 0.0), (260.0, 330.0), (520.0, 110.0)]
    assert ml.position_for_root(occupied) == (ml.ROOT_X, 330.0 + ml.V)

def test_first_child_is_one_column_right_of_parent_at_same_height():
    parent = (0.0, 40.0)
    assert ml.position_for_child(parent, [parent]) == (ml.H, 40.0)

def test_children_alternate_below_then_above():
    parent = (0.0, 0.0)
    occupied = [parent]
    produced = []
    for _ in range(5):
        pos = ml.position_for_child(parent, occupied)
        produced.append(pos)
        occupied.append(pos)
    ys = [y for _, y in produced]
    assert ys == [0.0, ml.V, -ml.V, 2 * ml.V, -2 * ml.V]
    assert {x for x, _ in produced} == {ml.H}

def test_skips_positions_taken_by_nodes_the_user_dragged():
    parent = (0.0, 0.0)
    dragged = (ml.H + 30.0, 20.0)
    pos = ml.position_for_child(parent, [parent, dragged])
    assert not ml.overlaps(pos, dragged)
    assert pos[0] == ml.H

def test_grid_positions_never_overlap_each_other():
    assert ml.H > ml.CARD_W and ml.V > ml.CARD_H

@pytest.mark.parametrize("a, b, expected", [
    ((0, 0), (0, 0), True),
    ((0, 0), (ml.CARD_W - 1, 0), True),
    ((0, 0), (ml.CARD_W, 0), False),
    ((0, 0), (0, ml.CARD_H - 1), True),
    ((0, 0), (0, ml.CARD_H), False),
    ((0, 0), (ml.H, ml.V), False),
])
def test_overlaps(a, b, expected):
    assert ml.overlaps(a, b) is expected

def test_many_children_never_collide():
    parent = (0.0, 0.0)
    occupied = [parent]
    for _ in range(40):
        pos = ml.position_for_child(parent, occupied)
        assert all(not ml.overlaps(pos, other) for other in occupied)
        occupied.append(pos)
