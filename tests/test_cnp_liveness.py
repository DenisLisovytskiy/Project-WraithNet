"""Phase 59: CNP liveness and mission completion."""

import asyncio
from collections import Counter

import pytest

from wraithnet import config
from wraithnet.agents import JetAgentRuntime
from wraithnet.bases import default_home_airbase
from wraithnet.bridge import WraithNetBridge
from wraithnet.broker import MessageBroker
from wraithnet.generation_presets import parameters_for_preset
from wraithnet.main import run_scenario
from wraithnet.metrics import classify_outcome, weapons_ledger
from wraithnet.scenario_generator import generate_scenario
from wraithnet.scenario_schema import JetSpec, new_scenario_data, scenario_from_data
from wraithnet.tanks import TankSpec
from wraithnet.world import WraithNetModel
from tests.conftest import observation as _obs, set_observation as _set_obs, target_info as _target, tiny_scenario
from tests.test_corvettes import _corvette_scenario


async def _scan_every_tick(jets, target, ticks):
    for tick in range(ticks):
        for jet in jets:
            _set_obs(jet, _obs(jet.agent_id, (70.0, 70.0), {"JDAM": 0}, [target], tick=tick))
            await jet.scan_and_negotiate()


@pytest.mark.asyncio
async def test_empty_auctions_back_off_instead_of_repeating_every_tick():
    broker = MessageBroker()
    jets = [JetAgentRuntime(f"Jet_{i}", broker) for i in range(3)]
    tasks = [j.start() for j in jets]
    try:
        await _scan_every_tick(jets, _target(hp_required=1, hp_remaining=1), 200)
    finally:
        for j in jets:
            j.stop()
        await asyncio.gather(*tasks, return_exceptions=True)
    events = Counter(e["event"] for j in jets for e in j.negotiation_events)
    # 8, 16, 32, 64, 128 ticks of backoff: at most 5 auctions per jet in 200 ticks.
    assert 0 < events["cfp"] <= 3 * 5
    assert events["no_bids"] == events["cfp"]
    assert events["award"] == 0


@pytest.mark.asyncio
async def test_backoff_resets_when_a_jet_joins_the_net():
    broker = MessageBroker()
    jet = JetAgentRuntime("Jet_0", broker)
    task = jet.start()
    try:
        await _scan_every_tick([jet], _target(hp_required=1, hp_remaining=1), 1)
        assert jet._backing_off("Target_A")
        broker.register("Jet_New")
        assert not jet._backing_off("Target_A")
    finally:
        jet.stop()
        await asyncio.gather(task, return_exceptions=True)


def _jet_seeing(payload, *targets):
    jet = JetAgentRuntime("Jet_0", MessageBroker())
    _set_obs(jet, _obs("Jet_0", (10.0, 10.0), payload, list(targets)))
    return jet


def test_winchester_when_nothing_aboard_can_hurt_the_live_targets():
    radar = _target(target_id="Radar", target_type="MOBILE_RADAR", hp_required=1, hp_remaining=1)
    assert _jet_seeing({"JDAM": 4}, radar).winchester()
    assert not _jet_seeing({"JDAM": 4, "AGM65": 1}, radar).winchester()
    assert not _jet_seeing({"JDAM": 4}, _target()).winchester()


def test_winchester_rtb_turns_back_when_a_reachable_target_appears():
    radar = _target(target_id="Radar", target_type="MOBILE_RADAR", hp_required=1, hp_remaining=1)
    jet = _jet_seeing({"JDAM": 4}, radar)
    jet.begin_rtb("WINCHESTER")
    assert not jet.cancel_winchester()
    _set_obs(jet, _obs("Jet_0", (10.0, 10.0), {"JDAM": 4}, [radar, _target()], tick=1))
    assert jet.cancel_winchester()
    assert jet.role == "IDLE"


def test_stalled_contractor_drops_the_target_after_the_progress_ttl():
    broker = MessageBroker()
    jet = JetAgentRuntime("Jet_0", broker)
    target = _target()
    jet.role, jet.committed_target_id, jet.committed_weapon_type = "CONTRACTOR", "Target_A", "JDAM"
    jet.committed_payload = 1
    broker.try_open_contract("Target_A", "C1", "Mgr", 0)
    for tick in range(config.CONTRACT_PROGRESS_TTL_TICKS + 1):
        _set_obs(jet, _obs("Jet_0", (10.0, 10.0), {"JDAM": 4}, [target], tick=tick))
        jet.check_contract_progress()
    assert jet.role == "IDLE" and jet.committed_target_id is None
    assert not broker.is_claimed("Target_A")
    assert jet.negotiation_events[-1]["event"] == "contract_abandoned"
    assert "Target_A" in jet._undeliverable


def _tank_model(faction, payload):
    home = (2.0, 2.0)
    return WraithNetModel(seed=0, scenario=scenario_from_data(new_scenario_data(
        grid_width=40.0,
        grid_height=40.0,
        home_base=home,
        fixed_airbases=[default_home_airbase(home)],
        jets=[JetSpec(agent_id="Jet_1", position=(20.0, 20.0), payload=payload)],
        targets=[],
        tanks=[TankSpec(unit_id="Tank_1", faction=faction, position=(20.8, 20.0),
                        heading=0.0, frame_type="MBT_STANDARD", order="HOLD")],
    )))


def test_agm65_launch_at_an_enemy_tank_is_accepted():
    model = _tank_model("ENEMY", {"AGM65": 1})
    model.jets["Jet_1"].heading = 0.0
    ack = model.try_launch_from_jet(model.jets["Jet_1"], "Tank_1", "AGM65")
    assert ack.accepted, ack.reason


def test_friendly_tanks_are_not_offered_as_targets():
    model = _tank_model("FRIENDLY", {"JDAM": 1})
    obs = model.build_observation("Jet_1", MessageBroker())
    assert "Tank_1" not in {t.target_id for t in obs.known_targets}


def test_jdam_drop_damages_a_corvette():
    model = WraithNetModel(scenario=_corvette_scenario(
        corvette_pos=(20.0, 20.0), jet_pos=(20.0, 20.0), jet_payload={"JDAM": 1},
        loadout={"SAM_RADAR": 0, "CIWS": 0, "DECK_GUN": 0},
    ))
    jet, corvette = model.jets["Jet_1"], model.corvettes["Corvette_1"]
    jet.altitude = 10.0
    hp = corvette.hp
    model._apply_strike(jet, "Corvette_1", "JDAM")
    assert corvette.hp < hp
    assert jet.payload["JDAM"] == 0


@pytest.mark.asyncio
async def test_weapons_ledger_counts_rounds_and_leftover_payload():
    bridge = WraithNetBridge(scenario=tiny_scenario())
    await bridge.run(max_ticks=100)
    ledger = weapons_ledger(bridge.model)
    assert ledger["rounds"] == {"Near_Bunker": {"JDAM": {"fired": 1, "HIT": 1}}}
    assert ledger["payload_left"] == {"Solo_Jet": {}}


def _outcome(preset, seed):
    gen = generate_scenario(parameters_for_preset(preset, seed=seed))
    return classify_outcome(asyncio.run(run_scenario(gen.scenario, trace=False, max_ticks=1000)).model)


@pytest.mark.slow
@pytest.mark.parametrize("preset,seed,expected", [
    ("NIGHTMARE", 3, {"SOLVED"}),
    ("NIGHTMARE", 32, {"SOLVED", "ABORTED"}),
])
def test_former_tick_cap_seeds_end_with_an_explicit_outcome(preset, seed, expected):
    assert _outcome(preset, seed) in expected


@pytest.mark.slow
@pytest.mark.parametrize("preset", ["TRAINING", "STANDARD", "CONTESTED", "NIGHTMARE"])
def test_sweep_guard_no_tick_cap(preset):
    outcomes = Counter(_outcome(preset, seed) for seed in range(8))
    assert outcomes["TICK_CAP"] == 0, outcomes
    if preset == "TRAINING":
        assert outcomes["SOLVED"] == 8, outcomes
