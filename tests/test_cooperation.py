"""Phase 65 Part C: release deconfliction in time, and suppression timing."""

import asyncio

import pytest

from tests.conftest import observation as _obs, target_info as _target
from wraithnet import config
from wraithnet.agents import JetAgentRuntime
from wraithnet.bid_schemas import ThreatContact
from wraithnet.behaviours import BEHAVIOURS
from wraithnet.broker import MessageBroker
from wraithnet.schemas import Message

BUNKER = (50.3, 50.0)


def _fly(obs, *, peers=(), contacts=(), rounds=2, tick=0):
    jet = JetAgentRuntime(obs.agent_id, MessageBroker())
    jet.set_observation(obs)
    jet.refresh_world_view()
    jet._commit("Bunker", rounds, "JDAM")
    for peer, tot in peers:
        jet._peer_tot[("Bunker", peer)] = (tot, tick)
    for contact in contacts:
        jet._store_threat(contact)
    intent = jet.decide_intent()
    applying = [b.name for b in BEHAVIOURS if b.applies(jet.situation)]
    assert applying == [jet.behaviour]
    return jet, intent


def _release_obs(unreserved_hp, tick=0):
    bunker = _target(target_id="Bunker", position=BUNKER, unreserved_hp=unreserved_hp)
    obs = _obs("Late", (50.0, 50.0), {"JDAM": 2}, [bunker], tick=tick)
    return obs.model_copy(update={"current_heading": 90.0, "current_altitude": 10.0})


@pytest.fixture
def deconflict(monkeypatch):
    monkeypatch.setattr(config, "RELEASE_DECONFLICT", True)


def test_later_jet_holds_while_rounds_in_flight_cover_the_target(deconflict):
    jet, intent = _fly(_release_obs(0), peers=[("Early", 0)])
    assert jet.behaviour == "DECONFLICT"
    assert intent.action_type == "IDLE" and intent.speed_fraction < 1.0
    assert jet.committed_payload == 2  # nothing fired


def test_later_jet_fires_once_a_round_misses(deconflict):
    jet, intent = _fly(_release_obs(1), peers=[("Early", 0)])
    assert jet.behaviour == "RELEASE" and intent.action_type == "STRIKE"


def test_the_first_jet_is_not_held_by_a_peer_behind_it(deconflict):
    jet, _ = _fly(_release_obs(0), peers=[("Behind", 40)])
    assert jet.behaviour == "RELEASE"


def test_a_stale_peer_does_not_hold_a_jet(deconflict):
    jet, _ = _fly(_release_obs(0, tick=100), peers=[("Early", 0)])
    assert jet.behaviour == "RELEASE"


def test_the_hold_lasts_one_orbit_at_most(deconflict, monkeypatch):
    monkeypatch.setattr(config, "DECONFLICT_HOLD_TICKS", 3)
    obs = _release_obs(0)
    jet, _ = _fly(obs, peers=[("Early", 0)])
    names = [jet.behaviour]
    for _ in range(4):
        jet.decide_intent()
        names.append(jet.behaviour)
    assert names == ["DECONFLICT"] * 3 + ["RELEASE"] * 2


def test_switch_off_fires_as_before():
    jet, _ = _fly(_release_obs(0), peers=[("Early", 0)])
    assert jet.behaviour == "RELEASE"


async def test_manager_relays_a_contractors_time_on_target_to_its_peers(deconflict):
    manager = JetAgentRuntime("Mgr", MessageBroker())
    manager.managed_contracts["Bunker"] = {"Early", "Late"}
    sent = []
    manager._post = lambda kind, target, **fields: sent.append((kind, target, fields))
    await manager.handle_message(
        Message(
            message_id="m1", tick=3, sender_id="Early", receiver_id="Mgr", message_type="HEARTBEAT",
            target_id="Bunker", contract_id="c1", time_on_target=9,
        )
    )
    assert [(k, f["receiver_id"], f["peer_id"], f["time_on_target"]) for k, _t, f in sent] == [
        ("HEARTBEAT", "Late", "Early", 9)
    ]


async def test_contractor_stores_the_relayed_time_on_target(deconflict):
    late = JetAgentRuntime("Late", MessageBroker())
    await late.handle_message(
        Message(
            message_id="m2", tick=4, sender_id="Mgr", receiver_id="Late", message_type="HEARTBEAT",
            target_id="Bunker", contract_id="c1", time_on_target=9, peer_id="Early",
        )
    )
    assert late._peer_tot == {("Bunker", "Early"): (9, 4)}


def test_a_contractors_heartbeat_carries_its_time_on_target(deconflict):
    jet, _ = _fly(_release_obs(5))
    assert jet._time_on_target(jet._commitments()[0]) == jet.situation.time_on_target


# --- suppression timing ------------------------------------------------------------


def _sam(position=(50.0, 70.0), reach=15.0):
    return ThreatContact(
        threat_id="SAM_1", kind="SAM_SITE", position=position, engagement_range=reach,
        observed_tick=0, observer_id="Jet_A",
    )


@pytest.fixture
def suppress(monkeypatch):
    monkeypatch.setattr(config, "SUPPRESSION_HOLD", True)
    monkeypatch.setattr(config, "THREAT_MEMORY", True)


def _approach(y, tick=0):
    bunker = _target(target_id="Bunker", position=(50.0, 60.0))
    return _obs("Jet", (50.0, y), {"JDAM": 2}, [bunker], tick=tick)


def test_jet_waits_at_the_envelope_edge_of_a_sam_covering_its_target(suppress):
    jet, intent = _fly(_approach(52.0), contacts=[_sam()])  # 18 from the SAM, 3 outside it
    assert jet.behaviour == "STANDOFF"
    assert intent.action_type == "IDLE" and intent.speed_fraction < 1.0


def test_jet_far_from_the_envelope_keeps_running_in(suppress):
    jet, _ = _fly(_approach(20.0), contacts=[_sam()])
    assert jet.behaviour == "RUN-IN"


def test_jet_proceeds_when_the_sam_is_gone(suppress):
    jet, _ = _fly(_approach(52.0))
    assert jet.behaviour == "RUN-IN"


def test_jet_assigned_the_sam_itself_is_not_held(suppress):
    jet = JetAgentRuntime("Jet", MessageBroker())
    sam = _target(target_id="SAM_1", target_type="SAM_SITE", position=(50.0, 70.0),
                  hp_required=1, hp_remaining=1)
    jet.set_observation(_obs("Jet", (50.0, 52.0), {"JDAM": 2}, [sam]))
    jet.refresh_world_view()
    jet._commit("SAM_1", 2, "JDAM")
    jet._store_threat(_sam())
    jet.decide_intent()
    assert jet.behaviour == "RUN-IN"


def test_the_wait_ends_at_the_timeout(suppress, monkeypatch):
    monkeypatch.setattr(config, "SUPPRESSION_TIMEOUT_TICKS", 3)
    jet, _ = _fly(_approach(52.0), contacts=[_sam()])
    names = [jet.behaviour]
    for _ in range(3):
        jet.decide_intent()
        names.append(jet.behaviour)
    assert names == ["STANDOFF"] * 3 + ["RUN-IN"]


def test_switch_off_runs_in_as_before():
    jet, _ = _fly(_approach(52.0), contacts=[_sam()])
    assert jet.behaviour == "RUN-IN"
