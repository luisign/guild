from __future__ import annotations

from collections.abc import Iterable

Point = tuple[float, float]

H = 260.0
V = 110.0
CARD_W = 220.0
CARD_H = 80.0
ROOT_X = 0.0

_MAX_STEPS = 10_000

def overlaps(a: Point, b: Point) -> bool:
    return abs(a[0] - b[0]) < CARD_W and abs(a[1] - b[1]) < CARD_H

def _is_free(candidate: Point, occupied: list[Point]) -> bool:
    return not any(overlaps(candidate, other) for other in occupied)

def position_for_child(parent: Point, occupied: Iterable[Point]) -> Point:
    taken = list(occupied)
    x = parent[0] + H
    for step in range(_MAX_STEPS):
        offset = (step + 1) // 2 if step % 2 == 1 else -(step // 2)
        candidate = (x, parent[1] + offset * V)
        if _is_free(candidate, taken):
            return candidate
    raise RuntimeError("Nenhuma posição livre encontrada")


def position_for_root(occupied: Iterable[Point]) -> Point:
    taken = list(occupied)
    if not taken:
        return (ROOT_X, 0.0)
    return (ROOT_X, max(y for _, y in taken) + V)
