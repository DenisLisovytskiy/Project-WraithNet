"""Phase 71: reactive SAM emission, movement, warning, and seeded decisions."""

from __future__ import annotations

from wraithnet import config
from wraithnet.scenario_schema import (
    JammerSpec,
    JetSpec,
    ReactiveSam,
    SamSiteSpec,
    new_scenario_data,
    scenario_from_data,
)
from wraithnet.terrain import all_plains_terrain, is_passable
from wraithnet.world import WraithNetModel


def _scenario(**reactive):
    return scenario_from_data(
        new_scenario_data(
            grid_width=100.0,
            grid_height=100.0,
            terrain=all_plains_terrain(100.0, 100.0),
            combat_seed=1,
            jets=[
                JetSpec(
                    agent_id="Jet_1",
                    position=(40.0, 70.0),
                    payload={"AGM88": 4},
                )
            ],
            targets=[],
            sam_sites=[
                SamSiteSpec(
                    target_id="SAM_A",
                    position=(40.0, 85.0),
                    hp_required=8,
                    target_type="SAM_SITE",
                ),
                SamSiteSpec(
                    target_id="SAM_B",
                    position=(55.0, 85.0),
                    hp_required=8,
                    target_type="SAM_SITE",
                ),
            ],
            jammers=[],
            home_base=(5.0, 5.0),
            reactive_sam=ReactiveSam(ambush_chance=0.0, **reactive),
        )
    )


def _fly_agm88(model: WraithNetModel, *, go_silent: bool) -> bool:
    jet = model.jets["Jet_1"]
    model.space.move_agent(jet, (40.0, 70.0))
    ack = model.try_launch_from_jet(jet, "SAM_A", "AGM88")
    assert ack.accepted, ack.reason
    if go_silent:
        model._set_sam_emitting(model.sam_sites["SAM_A"], False)
    for _ in range(12):
        model.tick += 1
        model._advance_and_resolve_missiles()
        if not model.active_missiles:
            break
    return model.targets["SAM_A"].hp_remaining < 8


def test_agm88_hits_more_often_when_the_site_stays_on():
    on = silent = 0
    for seed in range(40):
        base = _scenario(emission_control=True)
        emitting = base.model_copy(update={"combat_seed": seed})
        quiet = base.model_copy(update={"combat_seed": seed})
        on += _fly_agm88(WraithNetModel(scenario=emitting), go_silent=False)
        silent += _fly_agm88(WraithNetModel(scenario=quiet), go_silent=True)
    assert on > silent


def test_silent_site_is_not_an_agm88_emitter():
    model = WraithNetModel(scenario=_scenario(emission_control=True))
    model._set_sam_emitting(model.sam_sites["SAM_A"], False)
    ack = model.try_launch_from_jet(model.jets["Jet_1"], "SAM_A", "AGM88")
    assert not ack.accepted
    assert ack.reason == "requires_radar_emitter"


def test_moved_site_leaves_the_old_cell_and_stays_on_land():
    model = WraithNetModel(scenario=_scenario(shoot_and_move=True))
    sam = model.sam_sites["SAM_A"]
    start = sam.position
    jet = model.jets["Jet_1"]
    model.space.move_agent(jet, (40.0, 78.0))
    fired_while_moving = False
    for _ in range(40):
        was_moving = sam.moving
        before = {
            e["missile_id"]
            for e in model.missile_events
            if e.get("event") == "launch" and e.get("shooter_id") == "SAM_A"
        }
        model.step({})
        after = {
            e["missile_id"]
            for e in model.missile_events
            if e.get("event") == "launch" and e.get("shooter_id") == "SAM_A"
        }
        # Arrival ends the move in the movement stage; a shot after that is setup, not travel.
        if was_moving and sam.moving and after - before:
            fired_while_moving = True
        if not sam.moving and sam.position != start:
            break
    assert sam.position != start
    assert not fired_while_moving
    assert is_passable(model.terrain, sam.position, "GROUND")
    assert model.targets["SAM_A"].position == sam.position


def test_jammed_link_does_not_warn_a_silent_site():
    quiet = _scenario(emission_control=True, warning_network=True)
    jammed = quiet.model_copy(
        update={"jammers": [JammerSpec(jammer_id="J1", position=(40.0, 85.0))]}
    )
    open_model = WraithNetModel(scenario=quiet)
    jam_model = WraithNetModel(scenario=jammed)
    for model in (open_model, jam_model):
        model._set_sam_emitting(model.sam_sites["SAM_A"], False)
        model.space.move_agent(model.jets["Jet_1"], (48.0, 85.0))
        model._register_sam_launches()
    assert open_model.sam_sites["SAM_A"].emitting
    assert not jam_model.sam_sites["SAM_A"].emitting


def test_a_moved_site_is_hunted_at_its_last_known_position():
    from wraithnet.agents import JetAgentRuntime
    from wraithnet.broker import MessageBroker
    from tests.conftest import observation, target_info

    spawn = (40.0, 85.0)
    last_known = (46.0, 85.0)
    agent = JetAgentRuntime("Jet_1", MessageBroker())
    sam = target_info(
        target_id="SAM_A",
        position=spawn,
        target_type="SAM_SITE",
        hp_required=8,
        hp_remaining=8,
    )
    obs = observation("Jet_1", (40.0, 70.0), {"AGM88": 2}, [sam]).model_copy(
        update={"briefed_seek_positions": [spawn], "briefed_subject_ids": ["SAM_A"]}
    )
    agent.set_observation(obs)
    agent.refresh_world_view()
    assert spawn in agent._hunt_positions(obs)

    moved = sam.model_copy(update={"position": last_known})
    agent.world_view["SAM_A"] = (moved, 2)
    agent._identified["SAM_A"] = moved
    agent._brief_anchor["SAM_A"] = spawn
    assert agent._hunt_positions(obs) == [last_known]


def test_a_moved_site_is_no_longer_marked_undeliverable():
    from wraithnet.agents import JetAgentRuntime
    from wraithnet.broker import MessageBroker
    from tests.conftest import target_info

    agent = JetAgentRuntime("Jet_1", MessageBroker())
    agent._undeliverable.add("SAM_A")
    agent.world_view["SAM_A"] = (
        target_info(target_id="SAM_A", position=(40.0, 85.0), target_type="SAM_SITE"),
        1,
    )
    agent._remember_identified()
    agent.world_view["SAM_A"] = (
        target_info(target_id="SAM_A", position=(46.0, 85.0), target_type="SAM_SITE"),
        2,
    )
    agent._remember_identified()
    assert "SAM_A" not in agent._undeliverable


def test_same_seed_repeats_enemy_decisions():
    scenario = _scenario(
        emission_control=True, shoot_and_move=True, warning_network=True
    ).model_copy(
        update={
            "reactive_sam": ReactiveSam(
                emission_control=True,
                shoot_and_move=True,
                warning_network=True,
                ambush_chance=0.15,
            )
        }
    )
    first = WraithNetModel(scenario=scenario)
    second = WraithNetModel(scenario=scenario)
    for _ in range(12):
        first.step({})
        second.step({})
    assert {
        sid: (sam.position, sam.emitting, sam.moving, sam.launches)
        for sid, sam in first.sam_sites.items()
    } == {
        sid: (sam.position, sam.emitting, sam.moving, sam.launches)
        for sid, sam in second.sam_sites.items()
    }
    assert config.SENSOR_RADIUS > 0
