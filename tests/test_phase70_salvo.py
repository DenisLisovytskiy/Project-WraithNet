"""Phase 70: CIWS versus salvo spacing, and the old seed-83 stall."""

from __future__ import annotations

import asyncio

from tests.test_corvettes import _corvette_scenario
from wraithnet.generation_presets import parameters_for_preset
from wraithnet.main import run_scenario
from wraithnet.metrics import classify_outcome
from wraithnet.scenario_generator import generate_scenario
from wraithnet.scenario_schema import scenario_from_data
from wraithnet.world import WraithNetModel


def _hit_rate(n: int, gap: int, seeds: range) -> float:
    hits = launched = 0
    for seed in seeds:
        scenario = _corvette_scenario(
            corvette_pos=(20.0, 20.0),
            jet_pos=(20.0, 5.0),
            jet_payload={"AGM84": 2},
            loadout={"SAM_RADAR": 0, "CIWS": 40, "DECK_GUN": 0},
            combat_seed=seed,
        )
        data = scenario.model_dump()
        data["jets"][0]["frame_type"] = "HEAVY_BOMBER"
        data["jets"][0]["payload"] = {"AGM84": n}
        model = WraithNetModel(scenario=scenario_from_data(data))
        model.corvettes["Corvette_1"].hp = 99
        model.corvettes["Corvette_1"].hp_max = 99
        jet = model.jets["Jet_1"]
        jet.heading = 0.0
        fired = 0
        for tick in range(80):
            due = n if gap == 0 and tick == 0 else (
                1 if gap > 0 and fired < n and tick % gap == 0 else 0
            )
            for _ in range(due):
                if model.try_launch_from_jet(jet, "Corvette_1", "AGM84").accepted:
                    fired += 1
            model.tick += 1
            model._tick_stages_done.clear()
            model._tick_stages_done.update(
                {
                    "pre_move_obs",
                    "apply_movement",
                    "post_move_obs",
                    "register_launches",
                    "countermeasures",
                }
            )
            model.stage_resolve_combat({})
            if fired >= n and not any(m.status == "IN_FLIGHT" for m in model.missiles):
                break
        hits += sum(
            1
            for event in model.missile_events
            if event.get("event") == "impact" and event.get("outcome") == "HIT"
        )
        launched += fired
    return hits / launched


def test_simultaneous_arrival_does_not_beat_spaced_arrival():
    seeds = range(40)
    together = _hit_rate(3, 0, seeds)
    spaced = _hit_rate(3, 3, seeds)
    assert together <= spaced + 0.08


def test_nightmare_seed_83_finishes_before_the_tick_cap():
    scenario = generate_scenario(parameters_for_preset("NIGHTMARE", seed=83)).scenario
    bridge = asyncio.run(run_scenario(scenario, max_ticks=1000, trace=False))
    assert classify_outcome(bridge.model) != "TICK_CAP"
    assert bridge.model.tick < 1000
