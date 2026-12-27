"""Phase 69: rearm and multi-sortie operations."""

from __future__ import annotations

import asyncio

from wraithnet.bridge import WraithNetBridge
from wraithnet.main import run_scenario
from wraithnet.metrics import summarize
from wraithnet.scenario_schema import (
    JetSpec,
    TargetSpec,
    new_scenario_data,
    scenario_from_data,
)
from wraithnet.config import BROADCAST_ID
from wraithnet.schemas import Message
from wraithnet.world import WraithNetModel
from tests.test_world import assert_all_jet_ids_intact


def _scenario(*, supplies=None, jets=None, targets=None, home=(10.0, 10.0)):
    data = new_scenario_data(
        grid_width=80.0,
        grid_height=80.0,
        home_base=home,
        jets=jets
        or [
            JetSpec(agent_id="Jet_1", position=home, payload={"JDAM": 1}),
        ],
        targets=targets
        or [
            TargetSpec(
                target_id="Bunker_A",
                position=(22.0, 10.0),
                hp_required=1,
                target_type="HARDENED_BUNKER",
            ),
            TargetSpec(
                target_id="Bunker_B",
                position=(22.0, 18.0),
                hp_required=1,
                target_type="HARDENED_BUNKER",
            ),
        ],
        sam_sites=[],
        jammers=[],
    )
    if supplies is not None:
        data["base_supplies"] = supplies
    return scenario_from_data(data)


def test_scenario_without_supplies_still_removes_a_landed_jet():
    model = WraithNetModel(scenario=_scenario())
    jet = model.jets["Jet_1"]
    jet.is_rtb = True
    for _ in range(8):
        model.step({})
        if "Jet_1" not in model.jets:
            break
    assert "Jet_1" not in model.jets
    assert model.jet_outcomes["Jet_1"].outcome == "returned_to_base"
    assert_all_jet_ids_intact(model)


def test_landed_jet_rearms_and_can_kill_again():
    scenario = _scenario(
        supplies={"weapons": {"JDAM": 1}, "turnaround_ticks": 3, "service_slots": 1}
    )
    bridge = asyncio.run(run_scenario(scenario, max_ticks=400, trace=False))
    summary = summarize(bridge.model)
    assert summary["targets_destroyed"] == 2
    assert summary["solved"] is True
    assert max(summary["sorties_per_jet"].values()) >= 2
    assert summary["stock_used"].get("JDAM", 0) >= 1


def test_second_jet_waits_for_the_only_service_slot():
    scenario = _scenario(
        supplies={"weapons": {"JDAM": 2}, "turnaround_ticks": 6, "service_slots": 1},
        jets=[
            JetSpec(agent_id="Jet_1", position=(10.0, 10.0), payload={}),
            JetSpec(agent_id="Jet_2", position=(10.0, 10.0), payload={}),
        ],
        targets=[
            TargetSpec(
                target_id="Bunker_A",
                position=(40.0, 40.0),
                hp_required=1,
                target_type="HARDENED_BUNKER",
            )
        ],
    )
    model = WraithNetModel(scenario=scenario)
    for jet in model.jets.values():
        jet.is_rtb = True
        jet.payload = {}
    model.step({})
    grounded = [j for j in model.jets.values() if j.on_ground]
    assert len(grounded) == 2
    servicing = [j for j in grounded if j.turnaround_remaining > 0]
    waiting = [j for j in grounded if j.turnaround_remaining == 0]
    assert len(servicing) == 1
    assert len(waiting) == 1
    assert_all_jet_ids_intact(model)


def test_empty_stock_ends_the_mission_instead_of_the_tick_cap():
    scenario = _scenario(
        supplies={"weapons": {}, "turnaround_ticks": 2, "service_slots": 1},
        jets=[JetSpec(agent_id="Jet_1", position=(10.0, 10.0), payload={})],
        targets=[
            TargetSpec(
                target_id="Bunker_A",
                position=(40.0, 40.0),
                hp_required=1,
                target_type="HARDENED_BUNKER",
            )
        ],
    )
    bridge = asyncio.run(run_scenario(scenario, max_ticks=80, trace=False))
    assert bridge.model.running is False
    assert bridge.model.tick < 80
    assert bridge.model.mission_solved is False


def test_turnaround_jet_gets_no_radio_and_wins_no_contract():
    scenario = _scenario(
        supplies={"weapons": {"JDAM": 2}, "turnaround_ticks": 12, "service_slots": 1},
        jets=[
            JetSpec(agent_id="Jet_1", position=(10.0, 10.0), payload={}),
            JetSpec(agent_id="Jet_2", position=(18.0, 10.0), payload={"JDAM": 1}),
        ],
        targets=[
            TargetSpec(
                target_id="Bunker_A",
                position=(40.0, 40.0),
                hp_required=1,
                target_type="HARDENED_BUNKER",
            )
        ],
    )
    bridge = WraithNetBridge(scenario=scenario)
    jet = bridge.model.jets["Jet_1"]
    jet.is_rtb = True
    jet.payload = {}
    bridge.model.step({})
    assert bridge.model.jets["Jet_1"].on_ground
    bridge.agents["Jet_1"].role = "TURNAROUND"
    bridge.broker.set_jammed("Jet_1", True)

    async def _probe() -> None:
        await bridge.broker.send(
            Message(
                message_id="probe-1",
                contract_id="c1",
                tick=bridge.model.tick,
                sender_id="Jet_2",
                receiver_id=BROADCAST_ID,
                message_type="CFP",
                target_id="Bunker_A",
                hp_remaining=1,
            )
        )

    asyncio.run(_probe())
    assert bridge.broker.inbox_size("Jet_1") == 0
    assert bridge.agents["Jet_1"].may_negotiate() is False
