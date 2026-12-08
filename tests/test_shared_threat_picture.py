"""Phase 63: shared threat picture, reservations in the auction, ordering."""

import asyncio
import itertools

import pytest
from pydantic import ValidationError

from tests.conftest import observation as _obs, target_info as _target, tiny_scenario
from wraithnet import config
from wraithnet.agents import JetAgentRuntime, compute_bid_proposals
from wraithnet.bid_schemas import ThreatContact
from wraithnet.bid_utility import contact_rank, exposure_from_threat_contacts
from wraithnet.broker import MessageBroker
from wraithnet.config import BROADCAST_ID
from wraithnet.schemas import Message, ObservedGunThreat
from wraithnet.world import WraithNetModel


async def _settle(n: int = 12) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


def _see(jet, position, payload, tick, targets=None, **extra):
    obs = _obs(jet.agent_id, position, payload, targets if targets is not None else [_target()], tick=tick)
    jet.set_observation(obs.model_copy(update=extra))
    jet.refresh_world_view()


def _events(jet, name):
    return [e for e in jet.negotiation_events if e["event"] == name]


def _gun(threat_id="G1", position=(40.0, 40.0), tick=0, observer="Jet_A", **kw):
    return ThreatContact(
        threat_id=threat_id, kind="GUN_AAA", position=position, engagement_range=12.0,
        observed_tick=tick, observer_id=observer, **{"source": "DIRECT", **kw},
    )


def _sam_target(position=(30.0, 10.0)):
    return _target(
        target_id="SAM_1", target_type="SAM_SITE", position=position, hp_required=1, hp_remaining=1
    )


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(config, "THREAT_MEMORY", True)


# --- Part A: memory and datalink -------------------------------------------------


def test_remembered_sam_is_priced_for_ttl_ticks_then_forgotten(memory):
    jet = JetAgentRuntime("Jet_A", MessageBroker())
    sam = _sam_target()
    target = _target()
    _see(jet, (10.0, 10.0), {"JDAM": 4}, 0, [target, sam])
    jet.refresh_threat_view()
    assert "SAM_1" in jet.threat_view
    ttl = config.DATALINK_CONTACT_TTL_TICKS
    _see(jet, (10.0, 10.0), {"JDAM": 4}, ttl, [target])  # out of sight, still inside TTL
    jet.refresh_threat_view()
    contacts = jet.known_threat_contacts()
    assert [c.threat_id for c in contacts] == ["SAM_1"]
    risk = compute_bid_proposals(jet.latest_observation, target, threat_contacts=contacts)[0].risk
    assert risk.radar_risk > 0.0
    _see(jet, (10.0, 10.0), {"JDAM": 4}, ttl + 1, [target])
    jet.refresh_threat_view()
    assert jet.known_threat_contacts() == []
    risk = compute_bid_proposals(
        jet.latest_observation, target, threat_contacts=jet.known_threat_contacts()
    )[0].risk
    assert risk.combined == 0.0


def test_destroyed_sam_leaves_the_threat_view(memory):
    jet = JetAgentRuntime("Jet_A", MessageBroker())
    _see(jet, (10.0, 10.0), {"JDAM": 4}, 0, [_target(), _sam_target()])
    jet.refresh_threat_view()
    dead = _sam_target().model_copy(update={"hp_remaining": 0})
    _see(jet, (10.0, 10.0), {"JDAM": 4}, 1, [_target(), dead])
    jet.refresh_threat_view()
    assert "SAM_1" not in jet.threat_view


def test_conflict_rule_keeps_freshest_then_direct_then_confidence(memory):
    jet = JetAgentRuntime("Jet_A", MessageBroker())
    old = _gun(tick=3)
    assert jet._store_threat(old)
    assert not jet._store_threat(_gun(tick=2, observer="Jet_Z"))  # older loses
    assert jet._store_threat(_gun(tick=4, source="DATALINK", observer="Jet_B"))  # newer wins
    assert jet._store_threat(_gun(tick=4, observer="Jet_B"))  # DIRECT beats DATALINK
    assert not jet._store_threat(_gun(tick=4, source="DATALINK", confidence=1.0, observer="Jet_Z"))
    assert contact_rank(_gun(tick=4, observer="Jet_C")) > contact_rank(_gun(tick=4, observer="Jet_B"))


@pytest.mark.asyncio
async def test_datalink_threat_reaches_a_jet_that_never_saw_it(memory, monkeypatch):
    monkeypatch.setattr(config, "ROUTE_EXPOSURE", True)
    broker = MessageBroker()
    a, b = JetAgentRuntime("Jet_A", broker), JetAgentRuntime("Jet_B", broker)
    tasks = [a.start(), b.start()]
    target = _target(position=(75.0, 75.0))
    gun = ObservedGunThreat(threat_id="G1", position=(42.0, 42.0), engagement_range=15.0)
    try:
        _see(a, (40.0, 30.0), {"JDAM": 4}, 0, [target], observed_gun_threats=[gun])
        _see(b, (10.0, 10.0), {"JDAM": 4}, 0, [target])
        before = compute_bid_proposals(
            b.latest_observation, target, threat_contacts=b.known_threat_contacts()
        )[0]
        assert before.risk.combined == 0.0
        await a.share_new_contacts()
        await _settle()
        [held] = b.known_threat_contacts()
        assert held.source == "DATALINK" and held.observer_id == "Jet_A"
        assert held.confidence == pytest.approx(config.THREAT_DATALINK_CONFIDENCE_FACTOR)
        after = compute_bid_proposals(
            b.latest_observation, target, threat_contacts=b.known_threat_contacts()
        )[0]
        assert after.risk.gun_risk > 0.0 and after.utility.survival < before.utility.survival
        # A static site is not re-sent while it has not moved.
        sent = len([m for m in a.received_messages]) + len(b.received_messages)
        _see(a, (40.0, 30.0), {"JDAM": 4}, 1, [target], observed_gun_threats=[gun])
        await a.share_new_contacts()
        await _settle()
        assert len(a.received_messages) + len(b.received_messages) == sent
    finally:
        for jet in (a, b):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


def test_told_gun_raises_the_transit_altitude_before_it_is_seen(memory):
    jet = JetAgentRuntime("Jet_B", MessageBroker())
    _see(jet, (10.0, 10.0), {"JDAM": 4}, 0)
    cruise = jet._cruise_altitude(jet.latest_observation)
    jet._store_threat(_gun(position=(30.0, 10.0), altitude_ceiling=80.0))
    assert jet._cruise_altitude(jet.latest_observation) > cruise
    far = JetAgentRuntime("Jet_C", MessageBroker())
    _see(far, (300.0, 300.0), {"JDAM": 4}, 0)
    far._store_threat(_gun(position=(30.0, 10.0), altitude_ceiling=80.0))
    assert far._cruise_altitude(far.latest_observation) == cruise  # out of sensor range


def test_datalink_threat_message_is_validated():
    contact = _gun().model_dump()
    ok = dict(
        message_id="m", tick=0, sender_id="A", receiver_id=BROADCAST_ID,
        message_type="DATALINK_THREAT", target_id="G1", threat_contacts=[contact],
    )
    Message(**ok)
    with pytest.raises(ValidationError):
        Message(**{**ok, "threat_contacts": []})
    with pytest.raises(ValidationError):
        Message(**{**ok, "receiver_id": "B"})


# --- Part A2: exposure from geometry -------------------------------------------------


def test_exposure_follows_the_route_not_the_maximum(monkeypatch):
    sam = ThreatContact(
        threat_id="S", kind="SAM_SITE", position=(50.0, 50.0), engagement_range=10.0,
        observed_tick=0,
    )
    through = [((30.0, 50.0), (70.0, 50.0), 20.0)]
    away = [((30.0, 10.0), (70.0, 10.0), 20.0)]
    assert exposure_from_threat_contacts([sam])[1] == 1.0  # position-blind maximum
    _ir, radar_through, _g = exposure_from_threat_contacts([sam], route=through)
    _ir, radar_away, _g = exposure_from_threat_contacts([sam], route=away)
    assert 0.4 < radar_through < 0.6 and radar_away == 0.0
    guns = ThreatContact(
        threat_id="G", kind="GUN_AAA", position=(50.0, 50.0), engagement_range=10.0,
        altitude_ceiling=15.0, observed_tick=0,
    )
    assert exposure_from_threat_contacts([guns], route=through)[2] == 0.0  # flown above its ceiling
    low = [((30.0, 50.0), (70.0, 50.0), 5.0)]
    assert 0.0 < exposure_from_threat_contacts([guns], route=low)[2] <= 1.0


def test_bidders_on_different_routes_price_the_same_sam_differently(monkeypatch):
    sam = ThreatContact(
        threat_id="S", kind="SAM_SITE", position=(40.0, 40.0), engagement_range=12.0,
        observed_tick=0,
    )
    target = _target(position=(75.0, 75.0))

    def survival(position):
        obs = _obs("Jet", position, {"JDAM": 4}, [target])
        return compute_bid_proposals(obs, target, threat_contacts=[sam])[0].utility.survival

    assert survival((10.0, 10.0)) == survival((10.0, 70.0))  # switch off: position-blind
    monkeypatch.setattr(config, "ROUTE_EXPOSURE", True)
    assert survival((10.0, 10.0)) < survival((10.0, 70.0))


# --- Part B: reservations -------------------------------------------------------------


def test_world_reports_hp_not_yet_covered_by_rounds_in_flight():
    model = WraithNetModel(scenario=tiny_scenario())
    jet = model.jets["Solo_Jet"]
    broker = MessageBroker()
    [info] = model.target_infos(jet, broker)
    assert info.unreserved_hp == 1 == info.hp_remaining
    model._reserve_damage("M-1", "Near_Bunker", 1)
    assert model.target_infos(jet, broker)[0].unreserved_hp == 0
    model._release_reservation("M-1", "Near_Bunker")
    assert model.target_infos(jet, broker)[0].unreserved_hp == 1
    obs = model.build_observation("Solo_Jet", broker)
    assert (obs.hp, obs.hp_max) == (jet.hp, jet.hp)


def test_target_info_carries_the_briefed_objective_standing():
    model = WraithNetModel(scenario=tiny_scenario())
    jet = model.jets["Solo_Jet"]
    from wraithnet.objectives import MissionObjective

    model.mission_objectives = [
        MissionObjective(
            objective_id="O", objective_type="DESTROY", subject_ids=["Near_Bunker"], priority=0.9
        )
    ]
    model._objective_standing = None
    [info] = model.target_infos(jet, MessageBroker())
    assert info.objective_required and info.objective_priority == 0.9


@pytest.mark.asyncio
async def test_rounds_in_the_air_close_the_auction_until_they_miss(monkeypatch):
    monkeypatch.setattr(config, "AUCTION_RESERVATIONS", True)
    broker = MessageBroker()
    mgr, con = JetAgentRuntime("Jet_M", broker), JetAgentRuntime("Jet_C", broker)
    tasks = [mgr.start(), con.start()]
    two_hp = dict(hp_required=2, hp_remaining=2)
    try:
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, [_target(**two_hp, unreserved_hp=0)])
        _see(con, (72.0, 70.0), {"JDAM": 4}, 0, [_target(**two_hp, unreserved_hp=0)])
        await mgr.scan_and_negotiate()
        await _settle()
        assert _events(mgr, "cfp") == [] and _events(mgr, "award") == []
        assert con.role == "IDLE" and not any(m.message_type == "CFP" for m in con.received_messages)
        # The round missed: the world releases the reservation.
        for jet, pay in ((mgr, 0), (con, 4)):
            _see(jet, jet.latest_observation.current_position, {"JDAM": pay}, 1,
                 [_target(**two_hp, unreserved_hp=2)])
        await mgr.scan_and_negotiate()
        await _settle()
        [cfp] = _events(mgr, "cfp")
        assert cfp["unreserved_hp"] == 2 and _events(mgr, "award")
        assert con.role == "CONTRACTOR"
    finally:
        for jet in (mgr, con):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_cfp_carries_the_reserved_hp(monkeypatch):
    monkeypatch.setattr(config, "AUCTION_RESERVATIONS", True)
    broker = MessageBroker()
    mgr, con = JetAgentRuntime("Jet_M", broker), JetAgentRuntime("Jet_C", broker)
    tasks = [mgr.start(), con.start()]
    three = dict(hp_required=3, hp_remaining=3, unreserved_hp=1)
    try:
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, [_target(**three)])
        _see(con, (72.0, 70.0), {"JDAM": 4}, 0, [_target(**three)])
        await mgr.scan_and_negotiate()
        await _settle()
        cfp = next(m for m in con.received_messages if m.message_type == "CFP")
        assert (cfp.raw_hp, cfp.reserved_hp, cfp.hp_remaining) == (3, 2, 1)
    finally:
        for jet in (mgr, con):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_failed_report_with_a_round_in_flight_waits_for_the_miss(monkeypatch):
    monkeypatch.setattr(config, "AUCTION_RESERVATIONS", True)
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    broker = MessageBroker()
    mgr, con = JetAgentRuntime("Jet_M", broker), JetAgentRuntime("Jet_C", broker)
    tasks = [mgr.start(), con.start()]
    two_hp = dict(hp_required=2, hp_remaining=2)
    try:
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, [_target(**two_hp, unreserved_hp=2)])
        _see(con, (72.0, 70.0), {"JDAM": 4}, 0, [_target(**two_hp, unreserved_hp=2)])
        await mgr.scan_and_negotiate()
        await _settle()
        assert con.role == "CONTRACTOR"
        con.committed_payload = 0  # every round has left the rail
        _see(con, (75.0, 75.0), {"JDAM": 0}, 2, [_target(**two_hp, unreserved_hp=0)])
        con.decide_intent()
        await _settle()
        assert "Target_A" in mgr._reopen
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 3, [_target(**two_hp, unreserved_hp=0)])
        await mgr.scan_and_negotiate()
        assert len(_events(mgr, "cfp")) == 1 and "Target_A" in mgr._reopen
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 4, [_target(**two_hp, unreserved_hp=2)])
        await mgr.scan_and_negotiate()
        assert len(_events(mgr, "cfp")) == 2
    finally:
        for jet in (mgr, con):
            jet.stop()
        await asyncio.gather(*tasks, return_exceptions=True)


# --- Part C: normalisation ------------------------------------------------------------


async def _auction(monkeypatch, *, skip=None, private=True, normalise=True):
    monkeypatch.setattr(config, "RISK_NORMALISATION_ROUND", normalise)
    broker = MessageBroker()
    mgr = JetAgentRuntime("Jet_M", broker)
    bidders = [JetAgentRuntime("Jet_B1", broker), JetAgentRuntime("Jet_B2", broker)]
    jets = [mgr, *bidders]
    tasks = [j.start() for j in jets]
    _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0)
    for jet, x in zip(bidders, (72.0, 74.0)):
        _see(jet, (x, 70.0), {"JDAM": 4}, 0)
    if private:
        bidders[0]._store_threat(_gun("G1", observer="Jet_B1"))
        bidders[1]._store_threat(_gun("G2", position=(60.0, 60.0), observer="Jet_B2"))
    if skip is not None:
        async def no_reprice(*_a, **_k):
            return None

        monkeypatch.setattr(bidders[skip], "_reprice", no_reprice)
    await mgr.scan_and_negotiate()
    await _settle()
    return mgr, bidders, jets, tasks


async def _close(jets, tasks):
    for jet in jets:
        jet.stop()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_bidders_with_different_private_contacts_end_on_one_context_hash(monkeypatch):
    mgr, _bidders, jets, tasks = await _auction(monkeypatch)
    try:
        [norm] = _events(mgr, "normalisation")
        assert norm["added_contact_ids"] == ["G1", "G2"]
        final = norm["context_hash"]
        bids = [m for m in mgr.received_messages if m.message_type == "BID"]
        for sender in ("Jet_B1", "Jet_B2"):
            rebid = [b for b in bids if b.sender_id == sender and b.context_hash == final]
            assert len(rebid) == 1
            assert {p["normalized_context_hash"] for p in rebid[0].proposals} == {final}
            used = {c["threat_id"] for p in rebid[0].proposals for c in p["threat_contacts_used"]}
            assert used == {"G1", "G2"}
        assert _events(mgr, "award") and all(
            e["reason"] != "CONTEXT_HASH_MISMATCH" for e in _events(mgr, "decline")
        )
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_bidder_that_skips_repricing_is_rejected_for_the_hash(monkeypatch):
    mgr, _bidders, jets, tasks = await _auction(monkeypatch, skip=1)
    try:
        declines = {e["bidder_id"]: e["reason"] for e in _events(mgr, "decline")}
        assert declines["Jet_B2"] == "CONTEXT_HASH_MISMATCH"
        assert "Jet_B1" not in declines or declines["Jet_B1"] != "CONTEXT_HASH_MISMATCH"
    finally:
        await _close(jets, tasks)


@pytest.mark.asyncio
async def test_round_is_skipped_when_no_bidder_knows_more(monkeypatch):
    mgr, _bidders, jets, tasks = await _auction(monkeypatch, private=False)
    try:
        assert _events(mgr, "normalisation") == []
        assert len([m for m in mgr.received_messages if m.message_type == "RISK_UPDATE"]) <= 1
        assert _events(mgr, "award")
    finally:
        await _close(jets, tasks)


# --- Part D: ordering -------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("ordering", [True, False])
async def test_required_target_is_opened_first_when_ordering_is_on(monkeypatch, ordering):
    monkeypatch.setattr(config, "TARGET_ORDERING", ordering)
    broker = MessageBroker()
    mgr = JetAgentRuntime("Jet_M", broker)
    seen_first = _target(target_id="T_opt", position=(60.0, 60.0), objective_priority=0.9)
    seen_second = _target(
        target_id="T_req", position=(70.0, 70.0), objective_required=True, objective_priority=0.3
    )
    try:
        _see(mgr, (65.0, 65.0), {"JDAM": 0}, 0, [seen_first, seen_second])
        await mgr.scan_and_negotiate()
        assert _events(mgr, "cfp")[0]["target_id"] == ("T_req" if ordering else "T_opt")
    finally:
        mgr.stop()


def test_order_key_is_required_priority_oldest_then_id():
    jet = JetAgentRuntime("Jet_M", MessageBroker())
    jet._unserviced_since.update({"A": 5, "B": 2, "C": 2, "D": 0})
    mk = lambda tid, req, pri: _target(  # noqa: E731
        target_id=tid, objective_required=req, objective_priority=pri
    )
    targets = [mk("A", True, 0.5), mk("B", True, 0.5), mk("C", True, 0.5), mk("D", False, 1.0), mk("E", True, 0.9)]
    assert [t.target_id for t in sorted(targets, key=jet._open_order)] == ["E", "B", "C", "A", "D"]


# --- Part E: legacy bid path ------------------------------------------------------------


def test_bid_without_proposals_fails_validation():
    with pytest.raises(ValidationError):
        Message(
            message_id="m", contract_id="c", tick=0, sender_id="B", receiver_id="M",
            message_type="BID", target_id="T", payload_offered=1, bid_utility=0.5,
            weapon_type="JDAM",
        )


@pytest.mark.asyncio
async def test_award_is_independent_of_message_arrival_order(monkeypatch):
    target = _target(hp_required=2, hp_remaining=2)

    def bid(sender, x, context_hash, payload=4):
        obs = _obs(sender, (x, 70.0), {"JDAM": payload}, [target])
        proposals = compute_bid_proposals(obs, target, context_hash=context_hash)
        return Message(
            message_id=f"{sender}-{context_hash}", contract_id="c1", tick=0, sender_id=sender,
            receiver_id="Jet_M", message_type="BID", target_id="Target_A",
            payload_offered=proposals[0].payload_offered,
            bid_utility=float(proposals[0].utility.total),
            weapon_type=proposals[0].weapon_type, context_hash=context_hash,
            proposals=[p.model_dump() for p in proposals],
        )

    bids = [bid("Jet_B1", 72.0, "H1"), bid("Jet_B2", 74.0, "H0"), bid("Jet_B2", 74.0, "H1"), bid("Jet_B3", 76.0, "H1")]
    outcomes = set()
    for order in itertools.permutations(bids):
        broker = MessageBroker()
        for name in ("Jet_B1", "Jet_B2", "Jet_B3"):
            broker.register(name)
        mgr = JetAgentRuntime("Jet_M", broker)
        sent = []

        async def record(message, sent=sent):
            sent.append(message)

        monkeypatch.setattr(broker, "send", record)
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0, [target])
        mgr.role, mgr.open_contract_id, mgr.managed_target_id = "MANAGER", "c1", "Target_A"
        mgr._cfp_round = 5
        mgr._risk_by_contract["c1"] = ("H1", [])
        mgr._collected_bids = list(order)
        await mgr._resolve_contract(2)
        outcomes.add(
            tuple(sorted((m.receiver_id, m.message_type, m.weapon_type, m.payload_offered) for m in sent))
        )
    assert len(outcomes) == 1
