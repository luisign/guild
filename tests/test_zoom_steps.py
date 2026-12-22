import pytest

from guild.core.settings import SCALES
from guild.utils import zoom

def test_the_steps_are_the_usual_browser_ones_in_ascending_order():
    assert zoom.STEPS == (25, 33, 50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500)
    assert list(zoom.STEPS) == sorted(set(zoom.STEPS))
    assert zoom.DEFAULT_PERCENT == 100

def test_zooming_in_goes_to_the_next_step_and_out_to_the_previous_one():
    assert zoom.next_percent(100, 1) == 110
    assert zoom.next_percent(110, 1) == 125
    assert zoom.next_percent(100, -1) == 90
    assert zoom.next_percent(90, -1) == 80
    assert zoom.next_percent(25, 1) == 33
    assert zoom.next_percent(500, -1) == 400

def test_the_ends_do_not_move():
    assert zoom.next_percent(500, 1) == 500
    assert zoom.next_percent(25, -1) == 25

def test_a_value_between_steps_goes_to_the_nearest_step_in_the_direction_asked():
    assert zoom.next_percent(105, 1) == 110
    assert zoom.next_percent(105, -1) == 100

def test_the_factor_given_to_the_engine_is_the_percentage_over_the_base():
    assert zoom.factor_for(100, 1.0) == 1.0
    assert zoom.factor_for(125, 1.0) == pytest.approx(1.25)
    assert zoom.factor_for(100, 1 / 1.5) == pytest.approx(1 / 1.5)
    assert zoom.factor_for(150, 1 / 1.5) == pytest.approx(1.0)

@pytest.mark.parametrize("scale", [percent / 100 for percent in SCALES])
def test_every_step_on_offer_is_inside_what_the_engine_accepts(scale):
    base = 1 / scale
    steps = zoom.allowed_steps(base)
    assert zoom.DEFAULT_PERCENT in steps
    assert steps == tuple(sorted(steps))
    for step in steps:
        assert zoom.ENGINE_MIN_FACTOR - 1e-9 <= zoom.factor_for(step, base) <= zoom.ENGINE_MAX_FACTOR + 1e-9

@pytest.mark.parametrize(
    ("scale", "lowest"),
    [(1.0, 25), (1.25, 33), (1.5, 50)],
)
def test_a_bigger_interface_scale_raises_the_lowest_step(scale, lowest):
    steps = zoom.allowed_steps(1 / scale)
    assert steps[0] == lowest
    assert steps[-1] == 500
    assert zoom.next_percent(lowest, -1, 1 / scale) == lowest

def test_the_highest_step_is_limited_when_the_base_is_above_one():
    assert zoom.allowed_steps(2.0)[-1] == 250
    assert zoom.next_percent(250, 1, 2.0) == 250

def test_a_step_just_over_or_under_the_engine_limits_is_left_out():
    assert 50 not in zoom.allowed_steps(0.495)
    assert zoom.allowed_steps(0.495)[0] == 67
    assert 100 not in zoom.allowed_steps(5.025)
    assert zoom.allowed_steps(5.025)[-1] == 90
