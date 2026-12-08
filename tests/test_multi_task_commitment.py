"""Phase 64: multi-task queue, insertion bids, decommitment, precedence, manager-not-a-role."""

import asyncio
import dataclasses
import itertools
import math

import pytest

from tests.conftest import observation as _obs, target_info as _target
from wraithnet import config
from wraithnet.agents import JetAgentRuntime, compute_bid_proposals
from wraithnet.broker import MessageBroker
from wraithnet.schemas import Message
from wraithnet.tour import best_insertion, tour_length


async def _settle(n: int = 30) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


def _see(jet, position, payload, tick, targets, **extra):
    obs = _obs(jet.agent_id, position, payload, targets, tick=tick)
    jet.set_observation(obs.model_copy(update=extra))
    jet.refresh_world_view()


def _events(jet, name):
    return [e for e in jet.negotiation_events if e["event"] == name]


def _bunker(target_id, position, hp_required=2, hp_remaining=2, **kw):
    return _target(
        target_id=target_id, position=position, hp_required=hp_required,
        hp_remaining=hp_remaining, **kw,
    )


@pytest.fixture
def multi(monkeypatch):
    monkeypatch.setattr(config, "MULTI_TASK_COMMITMENT", True)


# --- pure tour maths ---------------------------------------------------------------


def test_insertion_tour_is_shorter_than_nearest_first_from_scratch():
    start, home = (5.0, 5.0), (0.0, 0.0)
    awarded = [(17.0, 14.0), (37.0, 6.0), (20.0, 1.0)]
    stops = [awarded[0]]
    for point in awarded[1:]:
        slot, _extra = best_insertion(start, stops, point, home, first=1)
        stops.insert(slot, point)
    here, rest, order = start, list(awarded), []
    while rest:
        nearest = min(rest, key=lambda p: math.dist(here, p))
        rest.remove(nearest)
        order.append(nearest)
        here = nearest
    assert tour_length(start, stops, home) < tour_length(start, order, home) - 5.0


def test_insertion_never_displaces_the_head_and_ties_go_to_the_earlier_slot():
    slot, extra = best_insertion((0.0, 0.0), [(10.0, 0.0)], (5.0, 0.0), (0.0, 0.0), first=1)
    assert slot == 1 and extra == pytest.approx(0.0)
    slot, _ = best_insertion((0.0, 0.0), [(10.0, 0.0), (20.0, 0.0)], (3.0, 0.0), (0.0, 0.0), first=1)
    assert slot >= 1


# --- Part A: queue ---------------------------------------------------------------


def _holder(position=(10.0, 10.0), payload=None, targets=None):
    jet = JetAgentRuntime("Jet_C", MessageBroker())
    targets = targets or [
        _bunker("A", (60.0, 10.0)), _bunker("B", (40.0, 12.0)), _bunker("C", (90.0, 10.0)),
    ]
    _see(jet, position, payload or {"JDAM": 6}, 0, targets)
    return jet


def test_commitments_queue_behind_the_head_at_the_cheapest_slot(multi):
    jet = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("C", 2, "JDAM", manager_id="Jet_M", contract_id="c2")
    jet._commit("B", 2, "JDAM", manager_id="Jet_M", contract_id="c3")
    assert jet.committed_target_id == "A"
    # B is on the way home from C; the head A is not displaced.
    assert [c.target_id for c in jet._tail] == ["C", "B"]
    assert jet.role == "CONTRACTOR"


def test_head_ending_promotes_the_next_commitment(multi):
    jet = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("B", 2, "JDAM", manager_id="Jet_M", contract_id="c2")
    dead = _bunker("A", (60.0, 10.0)).model_copy(update={"hp_remaining": 0})
    _see(jet, (10.0, 10.0), {"JDAM": 6}, 1, [dead, _bunker("B", (40.0, 12.0))])
    jet.decide_intent()
    assert (jet.committed_target_id, jet.committed_payload, jet.role) == ("B", 2, "CONTRACTOR")
    assert jet._tail == []


def test_marginal_cost_of_a_second_bid_is_the_detour_not_the_distance(multi):
    jet = _holder()
    idle = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    target = _bunker("B", (40.0, 12.0))
    queued = jet._proposals(jet.latest_observation, target)[0]
    fresh = compute_bid_proposals(idle.latest_observation, target)[0]
    obs = jet.latest_observation
    _slot, extra = best_insertion(
        obs.current_position, [(60.0, 10.0)], (40.0, 12.0), obs.home_base, first=1
    )
    assert queued.utility.reach == pytest.approx(1.0 - extra / obs.map_diagonal)
    assert fresh.utility.reach == pytest.approx(
        1.0 - math.dist(obs.current_position, (40.0, 12.0)) / obs.map_diagonal
    )
    assert extra < math.dist(obs.current_position, (40.0, 12.0))
    assert queued.utility.total > fresh.utility.total


def test_offers_never_exceed_carried_minus_committed_across_the_queue(multi):
    jet = _holder(payload={"JDAM": 4, "AGM65": 2})
    jet._commit("A", 3, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("B", 2, "AGM65", manager_id="Jet_M", contract_id="c2")
    target = _bunker("C", (90.0, 10.0), hp_required=5, hp_remaining=5)
    offers = {p.weapon_type: p.payload_offered for p in jet._proposals(jet.latest_observation, target)}
    assert offers == {"JDAM": 1}
    jet._commit("C", 1, "JDAM", manager_id="Jet_M", contract_id="c3")
    assert jet._proposals(jet.latest_observation, target) == []


def test_bid_is_refused_when_the_tour_no_longer_fits_the_fuel(multi):
    jet = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    target = _bunker("B", (40.0, 12.0))
    assert jet._proposals(jet.latest_observation, target)
    _see(jet, (10.0, 10.0), {"JDAM": 6}, 1, jet.latest_observation.known_targets, fuel=5.0)
    assert jet._proposals(jet.latest_observation, target) == []


def test_queued_task_is_handed_back_when_the_tour_stops_fitting(multi, monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    jet = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("B", 2, "JDAM", manager_id="Jet_M", contract_id="c2")
    _see(jet, (10.0, 10.0), {"JDAM": 6}, 1, jet.latest_observation.known_targets, fuel=5.0)
    jet.check_contract_progress()
    assert jet._tail == [] and _events(jet, "queue_pruned")[0]["target_id"] == "B"
    assert jet.committed_target_id == "A"


@pytest.mark.asyncio
async def test_a_contractor_wins_a_second_contract_and_heartbeats_both(multi, monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    broker = MessageBroker()
    mgr, con = JetAgentRuntime("Jet_M", broker), JetAgentRuntime("Jet_C", broker)
    tasks = [mgr.start(), con.start()]
    try:
        both = [_bunker("A", (60.0, 10.0)), _bunker("B", (40.0, 12.0))]
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, both[:1])
        _see(con, (10.0, 10.0), {"JDAM": 6}, 0, both)
        await mgr.scan_and_negotiate()
        await _settle()
        assert con.committed_target_id == "A" and con._tail == []
        # The same manager, a tick on, auctions the second bunker.
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 1, both[1:])
        mgr._identified.pop("A", None)
        mgr.world_view.pop("A", None)
        await mgr.scan_and_negotiate()
        await _settle()
        assert [c.target_id for c in con._tail] == ["B"]
        assert con.role == "CONTRACTOR"
        # Each commitment beats on its own cadence, from its own start tick.
        period = config.CONTRACT_HEARTBEAT_TICKS
        for tick in (period, 1 + period):
            _see(con, (10.0, 10.0), {"JDAM": 6}, tick, both)
            con.check_contract_progress()
            await _settle()
        beats = {m.target_id for m in mgr.received_messages if m.message_type == "HEARTBEAT"}
        assert beats == {"A", "B"}
    finally:
        for jet in (mgr, con):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


def test_rtb_reports_every_queued_task(multi, monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    broker = MessageBroker()
    jet = JetAgentRuntime("Jet_C", broker)
    posted = []
    monkeypatch.setattr(broker, "post", posted.append)
    _see(jet, (10.0, 10.0), {"JDAM": 6}, 0, [_bunker("A", (60.0, 10.0)), _bunker("B", (40.0, 12.0))])
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("B", 2, "JDAM", manager_id="Jet_M", contract_id="c2")
    jet.begin_rtb()
    assert sorted((m.target_id, m.status) for m in posted if m.message_type == "REPORT") == [
        ("A", "ABORTED"), ("B", "ABORTED"),
    ]
    assert jet._tail == [] and jet.role == "RTB"


# --- Part C: decommitment ----------------------------------------------------------------


@pytest.fixture
def decommit(multi, monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    monkeypatch.setattr(config, "DECOMMITMENT", True)
    monkeypatch.setattr(config, "DECOMMIT_MARGIN", 0.01)


FAR, NEAR = (90.0, 10.0), (25.0, 10.0)


async def _decommit_world(cooldown_tick=None, handovers=0):
    """A contractor on its way to a far bunker with every round committed, a manager
    for the far bunker, and a second manager about to open a nearer one."""
    broker = MessageBroker()
    holder, m1, m2 = (JetAgentRuntime(n, broker) for n in ("Jet_C", "Jet_M1", "Jet_M2"))
    jets = [holder, m1, m2]
    tasks = [j.start() for j in jets]
    far, near = _bunker("FAR", FAR), _bunker("NEAR", NEAR)
    _see(holder, (10.0, 10.0), {"JDAM": 2}, 0, [far, near])
    _see(m1, (70.0, 70.0), {"JDAM": 0}, 0, [far])
    _see(m2, (70.0, 72.0), {"JDAM": 0}, 0, [near])
    holder._commit("FAR", 2, "JDAM", manager_id="Jet_M1", contract_id="c1", handovers=handovers)
    m1.managed_contracts["FAR"] = {"Jet_C"}
    return holder, m1, m2, jets, tasks


async def _close(jets, tasks):
    for jet in jets:
        jet.stop()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_better_cfp_mid_transit_hands_the_task_back_and_the_manager_reawards(decommit):
    holder, m1, m2, jets, tasks = await _decommit_world()
    try:
        await m2.scan_and_negotiate()
        await _settle()
        assert holder.committed_target_id == "NEAR" and holder._tail == []
        [event] = _events(holder, "decommit")
        assert event["target_id"] == "FAR" and event["for_target_id"] == "NEAR"
        assert "FAR" in m1._reopen and m1._handovers == {"FAR": 1}
        assert [e["reason"] for e in _events(m1, "report")] == ["DECOMMIT"]
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_decommit_penalty_shows_in_the_next_bid_and_expires(decommit):
    holder, m1, m2, jets, tasks = await _decommit_world()
    try:
        await m2.scan_and_negotiate()
        await _settle()
        target = _bunker("X", (40.0, 40.0))
        _see(holder, (10.0, 10.0), {"JDAM": 6}, 1, [target])
        with_penalty = holder._proposals(holder.latest_observation, target)[0].utility.total
        _see(holder, (10.0, 10.0), {"JDAM": 6}, 1 + config.DECOMMIT_PENALTY_TICKS + 1, [target])
        plain = holder._proposals(holder.latest_observation, target)[0].utility.total
        assert with_penalty == pytest.approx(plain - config.DECOMMIT_PENALTY)
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_no_decommit_inside_the_run_in(decommit):
    holder, m1, m2, jets, tasks = await _decommit_world()
    try:
        far, near = _bunker("FAR", FAR), _bunker("NEAR", NEAR)
        _see(holder, (FAR[0] - 2.0, 10.0), {"JDAM": 2}, 1, [far, near])
        await m2.scan_and_negotiate()
        await _settle()
        assert holder.committed_target_id == "FAR" and not _events(holder, "decommit")
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_decommit_cooldown_and_handover_cap(decommit):
    holder, m1, m2, jets, tasks = await _decommit_world()
    try:
        # Just handed one back: the next CFP inside the cooldown does not move it.
        holder._decommit_tick = 0
        _see(holder, (10.0, 10.0), {"JDAM": 2}, config.DECOMMIT_COOLDOWN_TICKS - 1,
             [_bunker("FAR", FAR), _bunker("NEAR", NEAR)])
        m2._tick_clock = None
        _see(m2, (70.0, 72.0), {"JDAM": 0}, config.DECOMMIT_COOLDOWN_TICKS - 1, [_bunker("NEAR", NEAR)])
        await m2.scan_and_negotiate()
        await _settle()
        assert holder.committed_target_id == "FAR"
    finally:
        await _close(jets, tasks)
    holder, m1, m2, jets, tasks = await _decommit_world(handovers=config.DECOMMIT_MAX_HANDOVERS)
    try:
        await m2.scan_and_negotiate()
        await _settle()
        assert holder.committed_target_id == "FAR" and not _events(holder, "decommit")
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_decommit_needs_the_switch_and_the_lifecycle(multi, monkeypatch):
    for decommitment, lifecycle in ((False, False), (True, False), (False, True)):
        monkeypatch.setattr(config, "DECOMMITMENT", decommitment)
        monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", lifecycle)
        holder, m1, m2, jets, tasks = await _decommit_world()
        try:
            await m2.scan_and_negotiate()
            await _settle()
            assert holder.committed_target_id == "FAR"
        finally:
            await _close(jets, tasks)


# --- Part D: precedence ------------------------------------------------------------------


def _sam(position=(30.0, 10.0)):
    return _target(
        target_id="SAM_1", target_type="SAM_SITE", position=position, hp_required=1, hp_remaining=1
    )


@pytest.fixture
def precedence(monkeypatch):
    monkeypatch.setattr(config, "TASK_PRECEDENCE", True)


@pytest.mark.asyncio
async def test_the_sam_is_opened_before_the_bunker_it_covers(precedence):
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    bunker = _bunker("AAA_BUNKER", (35.0, 10.0))  # id sorts first, and it lies inside the SAM's envelope
    _see(jet, (10.0, 10.0), {"JDAM": 0}, 0, [bunker, _sam()])
    await jet.scan_and_negotiate()
    assert [e["target_id"] for e in _events(jet, "cfp")][:1] == ["SAM_1"]
    assert not _events(jet, "precedence_defer")


@pytest.mark.asyncio
async def test_the_covered_bunker_waits_for_an_unclaimed_sam_then_times_out(precedence):
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    bunker = _bunker("B", (35.0, 10.0))
    _see(jet, (10.0, 10.0), {"JDAM": 0}, 0, [bunker, _sam()])
    jet.broker.try_open_contract("SAM_1", "other", "Jet_X", 0)  # taken: nothing to wait for
    await jet.scan_and_negotiate()
    assert [e["target_id"] for e in _events(jet, "cfp")] == ["B"]
    # An unclaimed SAM nobody can hit: wait, but only so long.
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    _see(jet, (10.0, 10.0), {"JDAM": 0}, 0, [bunker, _sam()])
    jet._undeliverable.add("SAM_1")
    await jet.scan_and_negotiate()
    assert _events(jet, "cfp") == [] and _events(jet, "precedence_defer")[0]["covered_by"] == ["SAM_1"]
    _see(jet, (10.0, 10.0), {"JDAM": 0}, config.PRECEDENCE_DEFER_TICKS, [bunker, _sam()])
    await jet.scan_and_negotiate()
    assert [e["target_id"] for e in _events(jet, "cfp")] == ["B"]


@pytest.mark.asyncio
async def test_a_standoff_weapon_may_take_the_covered_bunker_at_once(precedence, monkeypatch):
    spec = config.WEAPON_CATALOG["AGM65"]
    monkeypatch.setitem(config.WEAPON_CATALOG, "AGM65", dataclasses.replace(spec, range=40.0))
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    bunker = _bunker("B", (35.0, 10.0))
    _see(jet, (10.0, 10.0), {"AGM65": 4}, 0, [bunker, _sam()])
    jet._undeliverable.add("SAM_1")
    await jet.scan_and_negotiate()
    assert [e["target_id"] for e in _events(jet, "cfp")] == ["B"]


@pytest.mark.asyncio
async def test_a_bid_on_a_covered_target_carries_the_covering_threat_ids(precedence):
    broker = MessageBroker()
    mgr, con = JetAgentRuntime("Jet_M", broker), JetAgentRuntime("Jet_C", broker)
    tasks = [mgr.start(), con.start()]
    try:
        bunker = _bunker("B", (35.0, 10.0))
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, [bunker, _sam()])
        _see(con, (10.0, 10.0), {"JDAM": 4}, 0, [bunker, _sam()])
        mgr.broker.try_open_contract("SAM_1", "other", "Jet_X", 0)
        await mgr.scan_and_negotiate()
        await _settle()
        bid = next(m for m in mgr.received_messages if m.message_type == "BID")
        assert bid.target_id == "B" and bid.covered_by == ["SAM_1"]
    finally:
        for jet in (mgr, con):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


# --- Part E: manager is not a role ----------------------------------------------------


@pytest.mark.asyncio
async def test_a_manager_wins_a_different_contract_in_the_same_tick(multi, monkeypatch):
    monkeypatch.setattr(config, "MANAGER_NOT_A_ROLE", True)
    broker = MessageBroker()
    m, n, x = (JetAgentRuntime(i, broker) for i in ("Jet_M", "Jet_N", "Jet_X"))
    jets = [m, n, x]
    tasks = [j.start() for j in jets]
    try:
        radar_a = _target(target_id="RADAR_A", target_type="MOBILE_RADAR", position=(30.0, 30.0),
                          hp_required=1, hp_remaining=1)
        bunker_b = _bunker("B", (20.0, 20.0))
        both = [radar_a, bunker_b]
        _see(m, (15.0, 15.0), {"JDAM": 4}, 0, both)  # JDAM cannot hit the radar: it can manage it only
        _see(n, (70.0, 70.0), {"JDAM": 0}, 0, both)
        _see(x, (25.0, 25.0), {"AGM65": 2}, 0, both)
        running = asyncio.ensure_future(m.try_become_manager(radar_a))
        await asyncio.sleep(0)
        other = asyncio.ensure_future(n.try_become_manager(bunker_b))
        await asyncio.gather(running, other)
        await _settle()
        assert m.committed_target_id == "B"
        assert x.committed_target_id == "RADAR_A"
        assert m.managed_target_id is None and _events(m, "award")
        assert m.role == "CONTRACTOR"
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_managing_leaves_the_flying_role_alone(monkeypatch):
    monkeypatch.setattr(config, "MANAGER_NOT_A_ROLE", True)
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    _see(jet, (10.0, 10.0), {"JDAM": 0}, 0, [_bunker("A", (60.0, 10.0))])
    seen = []
    original = jet._await_bid_window

    async def spy():
        seen.append((jet.role, jet.managed_target_id))
        return await original()

    jet._await_bid_window = spy
    await jet.scan_and_negotiate()
    assert seen[0] == ("IDLE", "A")


# --- switches off ----------------------------------------------------------------------


def test_every_phase_64_switch_defaults_off():
    for name in (
        "MULTI_TASK_COMMITMENT", "DECOMMITMENT", "TASK_PRECEDENCE", "MANAGER_NOT_A_ROLE",
    ):
        assert getattr(config, name) is False
    assert config.MAX_COMMITMENTS_PER_JET == 3 and config.DECOMMIT_MAX_HANDOVERS == 2


def test_with_the_switches_off_a_jet_keeps_one_commitment_and_no_tail():
    jet = _holder()
    jet._commit("A", 2, "JDAM", manager_id="Jet_M", contract_id="c1")
    jet._commit("B", 2, "JDAM", manager_id="Jet_M", contract_id="c2")  # the legacy overwrite
    assert jet.committed_target_id == "B" and jet._tail == []
    assert not jet._can_bid()


def _message(**kw):
    return Message(message_id="m", tick=0, sender_id="a", receiver_id="b", target_id="t", **kw)


def test_new_message_fields_default_to_nothing():
    msg = _message(message_type="REJECT", contract_id="c")
    assert msg.handovers == 0 and msg.covered_by == []


# --- scheduling order --------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.e2e
@pytest.mark.parametrize("preset,seed", [("STANDARD", 0), ("STANDARD", 3), ("CONTESTED", 1)])
def test_outcome_does_not_depend_on_the_order_messages_reach_their_receivers(
    monkeypatch, preset, seed
):
    from wraithnet.generation_presets import parameters_for_preset
    from wraithnet.main import run_scenario
    from wraithnet.metrics import summarize
    from wraithnet.scenario_generator import generate_scenario

    for name in (
        "MULTI_TASK_COMMITMENT", "DECOMMITMENT", "TASK_PRECEDENCE", "MANAGER_NOT_A_ROLE",
        "RADIO_CONTRACT_LIFECYCLE",
    ):
        monkeypatch.setattr(config, name, True)
    scenario = generate_scenario(parameters_for_preset(preset, seed=seed)).scenario

    def run() -> dict:
        bridge = asyncio.run(run_scenario(scenario, max_ticks=1000, trace=False))
        return summarize(bridge.model)

    forward = run()
    route = MessageBroker._route

    def reversed_route(self, message):
        kept = self._mailboxes
        self._mailboxes = dict(reversed(list(kept.items())))
        try:
            route(self, message)
        finally:
            self._mailboxes = kept

    monkeypatch.setattr(MessageBroker, "_route", reversed_route)
    assert run() == forward
