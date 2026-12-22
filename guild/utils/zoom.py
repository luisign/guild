from __future__ import annotations
import math

DEFAULT_PERCENT = 100
STEPS = (25, 33, 50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500)
ENGINE_MIN_FACTOR = 0.25
ENGINE_MAX_FACTOR = 5.0
_EPSILON = 1e-9

def factor_for(percent: int, base: float) -> float:
    return base * percent / 100

def allowed_steps(base: float) -> tuple[int, ...]:
    lowest = math.ceil(ENGINE_MIN_FACTOR / base * 100 - _EPSILON)
    highest = math.floor(ENGINE_MAX_FACTOR / base * 100 + _EPSILON)
    return tuple(step for step in STEPS if lowest <= step <= highest)

def next_percent(current: int, direction: int, base: float = 1.0) -> int:
    steps = allowed_steps(base)
    if direction > 0:
        return next((step for step in steps if step > current), current)
    return next((step for step in reversed(steps) if step < current), current)
