"""Phase 66: release-ceiling feasibility and the failure ledger."""

from __future__ import annotations

from wraithnet.altitude_tactics import min_overflight_altitude
from wraithnet.config import JET_FRAME_CATALOG
from wraithnet.generation_presets import parameters_for_preset
from wraithnet.metrics import failure_cause, surviving_targets_by_type
from wraithnet.scenario_feasibility import RELEASE_CEILING, analyze_feasibility
from wraithnet.scenario_generator import generate_scenario
from wraithnet.scenario_schema import JetSpec, TargetSpec, new_scenario_data, scenario_from_data
from wraithnet.terrain import TerrainCell, all_plains_terrain, world_to_cell
from wraithnet.world import JetOutcome, WraithNetModel


def _city_terrain(position: tuple[float, float], height: float = 22.0):
    terrain = all_plains_terrain(100.0, 100.0)
    col, row = world_to_cell(terrain, position[0], position[1])
    cells = [list(r) for r in terrain.cells]
    cells[row][col] = TerrainCell(terrain_type="CITY", building_height=height)
    return terrain.model_copy(update={"cells": cells})


def _bunker_scenario(*, payload: dict, position=(50.0, 50.0), high: bool = False):
    data = dict(
        jets=[JetSpec(agent_id="Jet_1", position=(10.0, 10.0), payload=payload)],
        targets=[
            TargetSpec(
                target_id="Bunker",
                position=position,
                hp_required=1,
                target_type="HARDENED_BUNKER",
            )
        ],
        home_base=(5.0, 5.0),
    )
    if high:
        data["terrain"] = _city_terrain(position)
        data["grid_width"] = 100.0
        data["grid_height"] = 100.0
    return scenario_from_data(new_scenario_data(**data))


def test_high_bunker_with_only_jdams_fails_release_ceiling():
    report = analyze_feasibility(_bunker_scenario(payload={"JDAM": 2}, high=True))
    assert report.feasible is False
    assert any(i.code == RELEASE_CEILING for i in report.issues)


def test_high_bunker_passes_with_a_weapon_that_has_no_ceiling():
    report = analyze_feasibility(_bunker_scenario(payload={"AGM65": 2}, high=True))
    assert not any(i.code == RELEASE_CEILING for i in report.issues)
    assert report.feasible is True


def test_feasibility_and_world_share_overflight_altitude():
    scenario = _bunker_scenario(payload={"JDAM": 1}, high=True)
    model = WraithNetModel(scenario=scenario)
    jet = model.jets["Jet_1"]
    world_floor = model._min_overflight_altitude(jet, (50.0, 50.0))
    shared = min_overflight_altitude(
        scenario.terrain,
        (50.0, 50.0),
        JET_FRAME_CATALOG[jet.frame_type],
        scenario.altitude_rules,
        obstacles=model._obstacle_rows,
    )
    assert world_floor == shared
    assert world_floor > 15.0


def _finished(scenario, *, solved=False, running=False):
    model = WraithNetModel(scenario=scenario)
    model.mission_solved = solved
    model.running = running
    return model


def test_solved_run_has_no_failure_cause():
    model = _finished(_bunker_scenario(payload={"JDAM": 1}), solved=True)
    model.targets["Bunker"].hp_remaining = 0
    assert failure_cause(model, identified_ids={"Bunker"}) is None


def test_failure_cause_not_found():
    model = _finished(_bunker_scenario(payload={"JDAM": 1}))
    assert failure_cause(model, identified_ids=set()) == "NOT_FOUND"


def test_failure_cause_no_usable_weapon():
    model = _finished(_bunker_scenario(payload={"JDAM": 1}))
    model.jets["Jet_1"].payload = {}
    assert failure_cause(model, identified_ids={"Bunker"}) == "NO_USABLE_WEAPON"


def test_failure_cause_unreachable_release():
    model = _finished(_bunker_scenario(payload={"JDAM": 2}, high=True))
    assert failure_cause(model, identified_ids={"Bunker"}) == "UNREACHABLE_RELEASE"


def test_failure_cause_intercepted():
    model = _finished(_bunker_scenario(payload={"AGM65": 1}))
    model.jets["Jet_1"].payload = {}
    model.missile_events.append({"event": "impact", "outcome": "INTERCEPTED"})
    assert failure_cause(model, identified_ids={"Bunker"}) == "INTERCEPTED"


def test_failure_cause_jets_lost():
    model = _finished(_bunker_scenario(payload={"JDAM": 1}))
    jet = model.jets.pop("Jet_1")
    model.jet_outcomes["Jet_1"] = JetOutcome(
        agent_id="Jet_1",
        frame_type=jet.frame_type,
        outcome="destroyed",
        distance_traveled=1.0,
        final_payload_remaining={"JDAM": 1},
    )
    assert failure_cause(model, identified_ids={"Bunker"}) == "JETS_LOST"


def test_failure_cause_left_with_weapons():
    model = _finished(_bunker_scenario(payload={"JDAM": 2}))
    jet = model.jets.pop("Jet_1")
    model.jet_outcomes["Jet_1"] = JetOutcome(
        agent_id="Jet_1",
        frame_type=jet.frame_type,
        outcome="returned_to_base",
        distance_traveled=1.0,
        final_payload_remaining={"JDAM": 2},
    )
    assert failure_cause(model, identified_ids={"Bunker"}) == "LEFT_WITH_WEAPONS"
    assert surviving_targets_by_type(model) == {"HARDENED_BUNKER": 1}


def test_failure_cause_tick_cap():
    scenario = _bunker_scenario(payload={"JDAM": 1})
    model = _finished(scenario, running=True)
    model.targets["Bunker"].hp_remaining = 0
    model.mission_solved = False
    assert failure_cause(model, identified_ids={"Bunker"}) == "TICK_CAP"


def test_generation_succeeds_for_a_handful_of_seeds():
    for preset in ("TRAINING", "STANDARD", "CONTESTED", "NIGHTMARE"):
        for seed in range(3):
            result = generate_scenario(parameters_for_preset(preset, seed=seed))
            report = analyze_feasibility(result.scenario)
            assert report.feasible
            units_ok = not any(i.code == RELEASE_CEILING for i in report.issues)
            assert units_ok
