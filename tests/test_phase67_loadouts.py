"""Phase 67: AGM-88 loadouts and scarce-weapon reservation."""

from __future__ import annotations

from wraithnet import config
from wraithnet.agents import compute_bid_proposals
from wraithnet.generation_presets import parameters_for_preset
from wraithnet.scenario_feasibility import analyze_feasibility
from wraithnet.scenario_generator import generate_scenario
from wraithnet.scenario_schema import JetSpec, TargetSpec, new_scenario_data, scenario_from_data
from wraithnet.terrain import TerrainCell, all_plains_terrain, world_to_cell
from tests.conftest import observation, target_info


def test_generated_sam_rosters_carry_an_agm88():
    for preset in ("STANDARD", "CONTESTED"):
        found_sam = False
        for seed in range(8):
            scenario = generate_scenario(parameters_for_preset(preset, seed=seed)).scenario
            if not scenario.sam_sites:
                continue
            found_sam = True
            assert any(jet.payload.get("AGM88", 0) > 0 for jet in scenario.jets)
        assert found_sam


def test_high_ground_roster_can_release_on_the_target():
    terrain = all_plains_terrain(100.0, 100.0)
    col, row = world_to_cell(terrain, 50.0, 50.0)
    cells = [list(r) for r in terrain.cells]
    cells[row][col] = TerrainCell(terrain_type="CITY", building_height=22.0)
    scenario = scenario_from_data(
        new_scenario_data(
            grid_width=100.0,
            grid_height=100.0,
            terrain=terrain.model_copy(update={"cells": cells}),
            jets=[
                JetSpec(
                    agent_id="Jet_1",
                    position=(10.0, 10.0),
                    payload={"AGM65": 2},
                )
            ],
            targets=[
                TargetSpec(
                    target_id="Bunker",
                    position=(50.0, 50.0),
                    hp_required=1,
                    target_type="HARDENED_BUNKER",
                )
            ],
            home_base=(5.0, 5.0),
        )
    )
    report = analyze_feasibility(scenario)
    assert report.feasible is True


def test_reservation_offers_jdam_for_sam_while_radar_lives(monkeypatch):
    monkeypatch.setattr(config, "WEAPON_RESERVATION", True)
    sam = target_info(
        target_id="SAM",
        target_type="SAM_SITE",
        position=(40.0, 40.0),
        hp_required=1,
        hp_remaining=1,
    )
    radar = target_info(
        target_id="Radar",
        target_type="MOBILE_RADAR",
        position=(42.0, 40.0),
        hp_required=1,
        hp_remaining=1,
    )
    obs = observation("Jet_1", (40.0, 40.0), {"JDAM": 1, "AGM65": 1}, [sam, radar])
    weapons = {p.weapon_type for p in compute_bid_proposals(obs, sam)}
    assert weapons == {"JDAM"}


def test_reservation_offers_agm65_once_no_radar_is_left(monkeypatch):
    monkeypatch.setattr(config, "WEAPON_RESERVATION", True)
    sam = target_info(
        target_id="SAM",
        target_type="SAM_SITE",
        position=(40.0, 40.0),
        hp_required=1,
        hp_remaining=1,
    )
    obs = observation("Jet_1", (40.0, 40.0), {"AGM65": 1}, [sam])
    weapons = {p.weapon_type for p in compute_bid_proposals(obs, sam)}
    assert weapons == {"AGM65"}


def test_agm65_only_jet_still_bids_on_a_sam(monkeypatch):
    monkeypatch.setattr(config, "WEAPON_RESERVATION", True)
    sam = target_info(
        target_id="SAM",
        target_type="SAM_SITE",
        position=(40.0, 40.0),
        hp_required=1,
        hp_remaining=1,
    )
    radar = target_info(
        target_id="Radar",
        target_type="MOBILE_RADAR",
        position=(42.0, 40.0),
        hp_required=1,
        hp_remaining=1,
    )
    obs = observation("Jet_1", (40.0, 40.0), {"AGM65": 1}, [sam, radar])
    weapons = {p.weapon_type for p in compute_bid_proposals(obs, sam)}
    assert weapons == {"AGM65"}
