"""Phase 65 Part B: routes around known threat envelopes (pure).

The jet plans on a coarse 8-connected lattice laid over the map, with cells a
fraction of the slowest airframe's turn radius. An edge costs its length times
``1 + ROUTE_RISK_WEIGHT x exposure``, the exposure being the chance of a hit
that bids price (``exposure_from_threat_contacts``: the share of the edge inside
an envelope, kinds combined as independent chances) at the cheaper of two
altitude layers, low and transit. ``networkx.astar_path`` finds the cheapest
path, which is then pulled taut into a short list of waypoints.

The jet has no terrain in its observation and the world lifts it over obstacles
itself, so the lattice is not cut by terrain.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from functools import lru_cache

import networkx as nx

from wraithnet import config
from wraithnet.bid_schemas import ThreatContact

Point = tuple[float, float]


def cell_size() -> float:
    slowest = min(config.JET_FRAME_CATALOG.values(), key=lambda f: f.max_speed)
    radius = slowest.max_speed / math.radians(slowest.turn_rate_deg_per_tick)
    return config.ROUTE_CELL_TURN_RADII * radius


@lru_cache(maxsize=None)
def _lattice(cols: int, rows: int) -> nx.Graph:
    graph = nx.Graph()
    for c in range(cols):
        for r in range(rows):
            for dc, dr in ((1, 0), (0, 1), (1, 1), (1, -1)):
                if 0 <= c + dc < cols and 0 <= r + dr < rows:
                    graph.add_edge((c, r), (c + dc, r + dr))
    return graph


def threat_signature(contacts: Sequence[ThreatContact]) -> tuple:
    """What a route depends on: the envelopes, not when they were last seen."""
    return tuple(
        sorted(
            (
                (c.threat_id, c.position, c.engagement_range, c.altitude_ceiling)
                for c in contacts
                if c.engagement_range is not None
            ),
            key=lambda e: e[0],
        )
    )


_PLANNERS: dict[tuple, RoutePlanner] = {}


def planner_for(
    contacts: Sequence[ThreatContact],
    extent: Point,
    cruise_altitude: float,
    gun_ceiling_margin: float,
) -> RoutePlanner | None:
    """The planner for this threat picture, the same object while the picture
    holds (so routes are re-planned only when it changes). None when routing is
    off or no envelope is known: the jet flies the straight line."""
    if not config.ROUTE_PLANNING or config.ROUTE_RISK_WEIGHT <= 0.0:
        return None
    signature = threat_signature(contacts)
    if not signature:
        return None
    # The high layer clears every known gun, as the transit altitude does.
    ceilings = [e[3] for e in signature if e[3] is not None]
    high = max([cruise_altitude, *(c + gun_ceiling_margin for c in ceilings)])
    key = (
        signature, extent, high, config.ROUTE_ENVELOPE_MARGIN,
        config.ROUTE_CELL_TURN_RADII, config.ROUTE_SAMPLE_STEP,
    )
    planner = _PLANNERS.get(key)
    if planner is None:
        if len(_PLANNERS) >= 64:
            _PLANNERS.clear()
        planner = _PLANNERS[key] = RoutePlanner(contacts, extent, high)
    return planner


class RoutePlanner:
    """Plans around the contacts that have an envelope, inside ``extent``.

    One planner serves one threat picture: it remembers every edge it priced and
    every search it ran, so a picture that has not changed costs little to plan
    against again.
    """

    def __init__(
        self,
        contacts: Sequence[ThreatContact],
        extent: Point,
        transit_altitude: float,
    ) -> None:
        # (x, y, reach, kind slot, gun ceiling, weight): slots are IR, radar, gun.
        self._envelopes = []
        for c in contacts:
            if c.engagement_range is None:
                continue
            gun = "GUN" in c.kind
            slot = 2 if gun else 0 if "IR" in c.kind else 1
            self._envelopes.append(
                (
                    c.position[0],
                    c.position[1],
                    float(c.engagement_range) + config.ROUTE_ENVELOPE_MARGIN,
                    slot,
                    c.altitude_ceiling if gun else None,
                    min(1.0, max(0.0, c.readiness * c.confidence)),
                )
            )
        self.extent = extent
        self.layers = (0.0, float(transit_altitude))
        self.cell = cell_size()
        self._risk: dict[tuple[Point, Point], float] = {}
        self._paths: dict[tuple, list[Point]] = {}
        self._waypoints: dict[tuple[Point, Point], list[Point]] = {}

    def risk(self, a: Point, b: Point) -> float:
        """Chance of being hit along a-b, at the cheaper layer, in [0, 1]."""
        key = (a, b) if a <= b else (b, a)
        value = self._risk.get(key)
        if value is None:
            value = self._risk[key] = min(self._risk_at(a, b, z) for z in self.layers)
        return value

    def _risk_at(self, a: Point, b: Point, altitude: float) -> float:
        length = math.dist(a, b)
        n = max(1, math.ceil(length / max(config.ROUTE_SAMPLE_STEP, 1e-9)))
        dx, dy = b[0] - a[0], b[1] - a[1]
        miss = [1.0, 1.0, 1.0]
        for x, y, reach, slot, ceiling, weight in self._envelopes:
            if ceiling is not None and altitude > ceiling:
                continue  # a gun cannot reach this high
            # Skip an envelope the edge's closest point never enters.
            t = 0.0 if length == 0.0 else ((x - a[0]) * dx + (y - a[1]) * dy) / length**2
            t = min(1.0, max(0.0, t))
            if math.hypot(a[0] + t * dx - x, a[1] + t * dy - y) > reach:
                continue
            inside = sum(
                1
                for i in range(n)
                if math.hypot(a[0] + dx * (i + 0.5) / n - x, a[1] + dy * (i + 0.5) / n - y)
                <= reach
            )
            miss[slot] *= 1.0 - weight * inside / n
        return 1.0 - miss[0] * miss[1] * miss[2]

    def _cost(self, a: Point, b: Point) -> float:
        return math.dist(a, b) * (1.0 + config.ROUTE_RISK_WEIGHT * self.risk(a, b))

    def waypoints(self, start: Point, goal: Point) -> list[Point]:
        """The points to fly at from ``start``, the last one being ``goal``."""
        key = (start, goal)
        if key not in self._waypoints:
            if len(self._waypoints) >= 4096:
                self._waypoints.clear()
            self._waypoints[key] = self._plan(start, goal)
        return list(self._waypoints[key])

    def length(self, start: Point, goal: Point) -> float:
        points = [start, *self.waypoints(start, goal)]
        return sum(math.dist(a, b) for a, b in zip(points, points[1:]))

    def _plan(self, start: Point, goal: Point) -> list[Point]:
        if config.ROUTE_RISK_WEIGHT <= 0.0 or self.risk(start, goal) <= 0.0:
            return [goal]
        path = [start, *self._lattice_path(start, goal), goal]
        # Pull taut: skip to the furthest point reached no dearer than the path.
        cumulative = [0.0]
        for a, b in zip(path, path[1:]):
            cumulative.append(cumulative[-1] + self._cost(a, b))
        points: list[Point] = []
        i = 0
        while i < len(path) - 1:
            j = next(
                j
                for j in range(len(path) - 1, i, -1)
                if j == i + 1
                or self._cost(path[i], path[j]) <= cumulative[j] - cumulative[i] + 1e-9
            )
            points.append(path[j])
            i = j
        return points

    def _lattice_path(self, start: Point, goal: Point) -> list[Point]:
        """Cheapest lattice nodes from the one nearest ``start`` to the one nearest
        ``goal``. Remembered per pair of nodes, so jets setting out from the same
        cell share one search."""
        cell = self.cell
        top = [int(self.extent[k] // cell) for k in (0, 1)]
        a, b = (
            tuple(min(max(round(p[k] / cell), 0), top[k]) for k in (0, 1))
            for p in (start, goal)
        )
        nodes = self._paths.get((a, b))
        if nodes is None:
            # Search only the room needed to go round the widest envelope.
            room = math.ceil(max(e[2] for e in self._envelopes) / cell) + 2
            lo = [min(a[k], b[k]) - room for k in (0, 1)]
            hi = [max(a[k], b[k]) + room for k in (0, 1)]

            def at(node: tuple[int, int]) -> Point:
                return (node[0] * cell, node[1] * cell)

            def weight(u, v, _edge):
                if any(not lo[k] <= n[k] <= hi[k] for n in (u, v) for k in (0, 1)):
                    return None  # outside the window: the edge is hidden
                return self._cost(at(u), at(v))

            found = nx.astar_path(
                _lattice(top[0] + 1, top[1] + 1),
                a,
                b,
                heuristic=lambda n, _t: math.dist(at(n), at(b)),
                weight=weight,
            )
            nodes = self._paths[(a, b)] = [at(n) for n in found]
        return nodes
