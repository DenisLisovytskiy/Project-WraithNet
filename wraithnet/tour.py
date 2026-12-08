"""Phase 64: the tour a jet with queued commitments flies (pure).

A tour is current position, then each queued target in order, then home.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Point = tuple[float, float]


def tour_length(start: Point, stops: Sequence[Point], home: Point | None) -> float:
    path = [start, *stops] + ([home] if home is not None else [])
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def best_insertion(
    start: Point,
    stops: Sequence[Point],
    new: Point,
    home: Point | None,
    first: int = 0,
) -> tuple[int, float]:
    """(index in ``stops`` to insert ``new`` at, extra distance flown).

    ``first`` is the earliest slot allowed: 1 keeps the stop being flown now.
    Ties go to the earlier slot.
    """
    base = tour_length(start, stops, home)
    best = (first, math.inf)
    for i in range(first, len(stops) + 1):
        extra = tour_length(start, [*stops[:i], new, *stops[i:]], home) - base
        if extra < best[1] - 1e-9:
            best = (i, extra)
    return best
