"""Phase 61 yardstick allocators: who strikes what, without the auction.

Each one replaces bridge step 2 (negotiation) for a whole run. They only pick
(jet, target, weapon, rounds); flying, striking, RTB and the world stay shared
with CNP, so outcome differences come from allocation alone. None of them is
on the radio, so jamming never touches an assignment.

``cnp_legacy_utility`` is not here: it is CNP with ``config.BID_UTILITY_LEGACY``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Protocol

from wraithnet import config
from wraithnet.agents import compute_bid_proposals
from wraithnet.bid_utility import proposal_damage_milli

if TYPE_CHECKING:
    from wraithnet.agents import JetAgentRuntime
    from wraithnet.broker import MessageBroker
    from wraithnet.schemas import TargetInfo
    from wraithnet.world import WraithNetModel

ALLOCATOR_NAMES = (
    "cnp",
    "cnp_legacy_utility",
    "random",
    "greedy_nearest",
    "central_oracle",
    "central_fog",
)


@dataclass(frozen=True)
class Option:
    """A jet's best legal proposal against one target (same pricing as a bid)."""

    weapon_type: str
    payload: int
    utility: float
    damage_milli: int


@dataclass(frozen=True)
class JetView:
    agent_id: str
    position: tuple[float, float]
    options: dict[str, Option]  # target_id -> option; absent = cannot deliver


@dataclass(frozen=True)
class TargetView:
    target_id: str
    position: tuple[float, float]
    need_milli: int  # expected damage not yet covered by committed jets


@dataclass(frozen=True)
class Assignment:
    target_id: str
    option: Option


class Allocator(Protocol):
    def assign(
        self, tick: int, jets: list[JetView], targets: list[TargetView]
    ) -> dict[str, Assignment]: ...


Pick = Callable[[list[JetView], dict[str, TargetView], dict[str, int]], tuple[str, str] | None]


def _fill(jets: list[JetView], targets: list[TargetView], pick: Pick) -> dict[str, Assignment]:
    """Assign one (jet, target) at a time until ``pick`` finds nothing left to do."""
    need = {t.target_id: t.need_milli for t in targets}
    by_id = {t.target_id: t for t in targets}
    free = sorted(jets, key=lambda j: j.agent_id)
    out: dict[str, Assignment] = {}
    while True:
        choice = pick(free, by_id, need)
        if choice is None:
            return out
        jet_id, target_id = choice
        jet = next(j for j in free if j.agent_id == jet_id)
        option = jet.options[target_id]
        out[jet_id] = Assignment(target_id, option)
        need[target_id] -= option.damage_milli
        free.remove(jet)


def _open(jet: JetView, need: dict[str, int]) -> list[str]:
    return sorted(t for t in jet.options if need.get(t, 0) > 0)


class RandomAllocator:
    """Each idle jet takes a random target it can hit that still needs damage."""

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def assign(self, tick, jets, targets):
        def pick(free, _by_id, need):
            for jet in free:
                choices = _open(jet, need)
                if choices:
                    return jet.agent_id, self._rng.choice(choices)
            return None

        return _fill(jets, targets, pick)


class GreedyNearestAllocator:
    """Repeatedly pair the closest jet and target that the jet can hit."""

    def assign(self, tick, jets, targets):
        def pick(free, by_id, need):
            pairs = [
                (math.dist(jet.position, by_id[t].position), jet.agent_id, t)
                for jet in free
                for t in _open(jet, need)
            ]
            return min(pairs)[1:] if pairs else None

        return _fill(jets, targets, pick)


class CentralAllocator:
    """Maximum total bid utility, one jet per target per round (Hungarian).

    Rounds repeat until no idle jet can add damage anywhere, so a target that
    needs two jets gets them. Only idle jets are assigned: committed jets keep
    their target, as they do under CNP. ``sees_truth`` picks the oracle (ground
    truth) or the fog variant (union of what the jets know); the solver is the same.
    """

    def __init__(self, sees_truth: bool) -> None:
        self.sees_truth = sees_truth

    def assign(self, tick, jets, targets):
        need = {t.target_id: t.need_milli for t in targets}
        free = sorted(jets, key=lambda j: j.agent_id)
        out: dict[str, Assignment] = {}
        while True:
            rows = [j for j in free if _open(j, need)]
            cols = sorted({t for j in rows for t in _open(j, need)})
            if not rows:
                return out
            matched = max_utility_matching(
                [[j.options[t].utility if t in _open(j, need) else None for t in cols] for j in rows]
            )
            for r, c in matched:
                jet, target_id = rows[r], cols[c]
                out[jet.agent_id] = Assignment(target_id, jet.options[target_id])
                need[target_id] -= jet.options[target_id].damage_milli
                free.remove(jet)


def max_utility_matching(utility: list[list[float | None]]) -> list[tuple[int, int]]:
    """(row, col) pairs with the highest total utility; ``None`` cells are forbidden.

    Utilities must be >= 0 (bid utilities are), so a forbidden cell is worth
    the same as leaving the row unmatched. Rectangular input is fine.
    """
    if not utility or not utility[0]:
        return []
    transpose = len(utility) > len(utility[0])
    grid = [list(col) for col in zip(*utility)] if transpose else utility
    cost = [[0.0 if u is None else -max(u, 0.0) for u in row] for row in grid]
    pairs = [
        (r, c) for r, c in enumerate(_hungarian(cost)) if grid[r][c] is not None
    ]
    return sorted((c, r) for r, c in pairs) if transpose else pairs


def _hungarian(cost: list[list[float]]) -> list[int]:
    """Column for each row minimising total cost; needs rows <= columns."""
    n, m = len(cost), len(cost[0])
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [math.inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], math.inf, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    rows = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            rows[p[j] - 1] = j - 1
    return rows


def make_allocator(name: str, seed: int) -> Allocator:
    if name == "random":
        return RandomAllocator(seed)
    if name == "greedy_nearest":
        return GreedyNearestAllocator()
    if name == "central_oracle":
        return CentralAllocator(sees_truth=True)
    if name == "central_fog":
        return CentralAllocator(sees_truth=False)
    raise ValueError(f"not a baseline allocator: {name!r}")


def _expected_milli(weapon_type: str | None, rounds: int) -> int:
    weapon = config.WEAPON_CATALOG.get(weapon_type or "")  # type: ignore[arg-type]
    if weapon is None:
        return 0
    return int(round(rounds * weapon.damage_per_hit * weapon.base_hit_probability * 1000.0))


def _knowledge(
    model: WraithNetModel,
    broker: MessageBroker,
    agents: dict[str, JetAgentRuntime],
    agent_id: str,
    sees_truth: bool,
) -> dict[str, TargetInfo]:
    """Live targets the allocator may use, priced for ``agent_id``'s airframe."""
    jet = model.jets[agent_id]
    if sees_truth:
        infos = model.target_infos(jet, broker, sensed_only=False)
    else:
        latest: dict[str, tuple[int, TargetInfo]] = {}
        for aid in sorted(agents):
            for tid, (info, seen) in agents[aid].world_view.items():
                if tid not in latest or seen > latest[tid][0]:
                    latest[tid] = (seen, info)
        infos = [
            info.model_copy(
                update={"min_overflight_altitude": model._min_overflight_altitude(jet, info.position)}
            )
            for _seen, info in latest.values()
        ]
    return {i.target_id: i for i in infos if i.hp_remaining > 0}


def allocate(
    allocator: Allocator,
    model: WraithNetModel,
    broker: MessageBroker,
    agents: dict[str, JetAgentRuntime],
) -> dict[str, Assignment]:
    """Bridge step 2 for a baseline: build views, assign, commit idle jets."""
    sees_truth = bool(getattr(allocator, "sees_truth", False))
    ids = [aid for aid in sorted(agents) if aid in model.jets]
    known = {aid: _knowledge(model, broker, agents, aid, sees_truth) for aid in ids}
    committed: dict[str, int] = {}
    for aid in ids:
        agent = agents[aid]
        tid = agent.committed_target_id
        if agent.role == "CONTRACTOR" and tid is not None:
            committed[tid] = committed.get(tid, 0) + _expected_milli(
                agent.committed_weapon_type, agent.committed_payload
            )
            if tid in known[aid]:
                agent._identified[tid] = known[aid][tid]
    idle = [aid for aid in ids if agents[aid].role == "IDLE"]
    targets: dict[str, TargetView] = {}
    for aid in idle:
        for tid, info in known[aid].items():
            targets.setdefault(
                tid,
                TargetView(tid, tuple(info.position), info.hp_remaining * 1000 - committed.get(tid, 0)),
            )
    jets = []
    for aid in idle:
        agent = agents[aid]
        obs = agent.latest_observation
        options = {}
        for tid, view in targets.items():
            if view.need_milli <= 0 or tid in agent._undeliverable or tid not in known[aid]:
                continue
            proposals = compute_bid_proposals(
                obs, known[aid][tid], hp_needed=math.ceil(view.need_milli / 1000)
            )
            if proposals:
                best = proposals[0]
                options[tid] = Option(
                    best.weapon_type, best.payload_offered, float(best.utility.total),
                    proposal_damage_milli(best),
                )
        jets.append(JetView(aid, tuple(obs.current_position), options))
    assignments = allocator.assign(model.tick, jets, sorted(targets.values(), key=lambda t: t.target_id))
    for aid, assignment in sorted(assignments.items()):
        agent = agents[aid]
        agent._identified[assignment.target_id] = known[aid][assignment.target_id]
        agent._commit(assignment.target_id, assignment.option.payload, assignment.option.weapon_type)
    return assignments
