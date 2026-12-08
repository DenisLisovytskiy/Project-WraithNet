"""Phase 65 Part B: routes around known threat envelopes."""

import math

import pytest

from tests.conftest import observation as _obs, target_info as _target
from wraithnet import config
from wraithnet.agents import JetAgentRuntime, compute_bid_proposals, route_planner
from wraithnet.bid_schemas import ThreatContact
from wraithnet.bid_utility import exposure_from_threat_contacts
from wraithnet.broker import MessageBroker
from wraithnet.routing import RoutePlanner

EXTENT = (100.0, 100.0)
START, GOAL = (20.0, 50.0), (80.0, 50.0)


def _sam(threat_id="SAM_1", position=(50.0, 50.0), reach=15.0, tick=0):
    return ThreatContact(
        threat_id=threat_id, kind="SAM_SITE", position=position, engagement_range=reach,
        observed_tick=tick, observer_id="Jet_A",
    )


@pytest.fixture
def routing(monkeypatch):
    monkeypatch.setattr(config, "ROUTE_PLANNING", True)
    monkeypatch.setattr(config, "THREAT_MEMORY", True)


def _path_length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _closest_approach(points, centre):
    """Smallest distance from ``centre`` to the polyline, sampled every unit."""
    best = math.inf
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.dist(a, b)))
        for i in range(n + 1):
            f = i / n
            best = min(best, math.dist((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), centre))
    return best


def test_route_round_a_sam_stays_outside_the_envelope_and_is_longer(routing):
    planner = RoutePlanner([_sam()], EXTENT, 20.0)
    points = [START, *planner.waypoints(START, GOAL)]
    assert points[-1] == GOAL
    assert _closest_approach(points, (50.0, 50.0)) >= 15.0
    assert _path_length(points) > math.dist(START, GOAL) + 1.0
    assert _path_length(points) < 1.4 * math.dist(START, GOAL)


def test_zero_risk_weight_is_the_straight_line(routing, monkeypatch):
    monkeypatch.setattr(config, "ROUTE_RISK_WEIGHT", 0.0)
    assert RoutePlanner([_sam()], EXTENT, 20.0).waypoints(START, GOAL) == [GOAL]
    assert route_planner(_obs("Jet_A", START, {"JDAM": 1}, []), [_sam()]) is None


def test_a_route_through_a_clear_sky_is_the_straight_line(routing):
    assert RoutePlanner([_sam(position=(50.0, 90.0))], EXTENT, 20.0).waypoints(START, GOAL) == [GOAL]


def test_with_no_gap_the_route_goes_straight_through(routing):
    planner = RoutePlanner([_sam(reach=200.0)], EXTENT, 20.0)  # covers the whole map
    assert planner.risk(START, GOAL) > 0.0
    assert planner.waypoints(START, GOAL) == [GOAL]


def test_through_a_sam_the_jet_flies_the_low_layer():
    from wraithnet.altitude_tactics import transit_altitude

    sam = _target(target_id="SAM_1", target_type="SAM_SITE", position=(50.0, 50.0),
                  hp_required=1, hp_remaining=1)
    obs = _obs("Jet_A", (45.0, 50.0), {"JDAM": 1}, [sam])
    assert transit_altitude(obs, [sam]) == 0.0


def test_planner_price_matches_the_exposure_bids_use(routing, monkeypatch):
    monkeypatch.setattr(config, "ROUTE_ENVELOPE_MARGIN", 0.0)
    sam = _sam()
    planner = RoutePlanner([sam], EXTENT, 20.0)
    for a, b in ((START, GOAL), ((40.0, 40.0), (60.0, 60.0)), ((50.0, 0.0), (50.0, 30.0))):
        ir, radar, gun = exposure_from_threat_contacts([sam], route=[(a, b, 0.0)])
        assert planner.risk(a, b) == pytest.approx(1.0 - (1.0 - ir) * (1.0 - radar) * (1.0 - gun))


def test_bids_price_the_planned_route_not_the_straight_line(routing, monkeypatch):
    monkeypatch.setattr(config, "ROUTE_EXPOSURE", True)
    obs = _obs("Jet_A", START, {"JDAM": 2}, [_target(position=GOAL)]).model_copy(
        update={"home_base": START}
    )
    target = _target(position=GOAL)
    straight = compute_bid_proposals(obs, target, threat_contacts=[_sam()])[0]
    monkeypatch.setattr(config, "ROUTE_PLANNING", False)
    blind = compute_bid_proposals(obs, target, threat_contacts=[_sam()])[0]
    assert straight.risk.radar_risk < blind.risk.radar_risk
    assert straight.utility.total > blind.utility.total


def _jet_with_sam(position=START):
    jet = JetAgentRuntime("Jet_A", MessageBroker())
    jet.set_observation(_obs("Jet_A", position, {"JDAM": 2}, []))
    jet._store_threat(_sam())
    return jet


def test_steer_flies_a_waypoint_round_the_envelope_then_the_goal(routing):
    jet = _jet_with_sam()
    point, is_goal = jet.steer(jet.latest_observation, GOAL)
    assert not is_goal and point != GOAL
    assert jet.route_replans == 1
    # Flying the route, the jet reaches the last waypoint and heads for the goal.
    for _ in range(10):
        jet.set_observation(_obs("Jet_A", point, {"JDAM": 2}, []))
        point, is_goal = jet.steer(jet.latest_observation, GOAL)
        if is_goal:
            break
    assert is_goal and point == GOAL


def test_a_waypoint_inside_the_turning_circle_and_behind_counts_as_passed(routing):
    jet = _jet_with_sam()
    point, _ = jet.steer(jet.latest_observation, GOAL)
    # Close to the waypoint but heading away from it: it cannot be turned onto.
    away = (point[0] - 10.0, point[1])
    obs = _obs("Jet_A", away, {"JDAM": 2}, []).model_copy(update={"current_heading": 270.0})
    jet.set_observation(obs)
    assert jet.steer(obs, GOAL)[0] != point


def test_an_unchanged_picture_does_not_replan_and_a_new_threat_does(routing):
    jet = _jet_with_sam()
    jet.steer(jet.latest_observation, GOAL)
    for tick in range(1, 4):  # the same threat seen again, later: not a change
        jet.set_observation(_obs("Jet_A", START, {"JDAM": 2}, [], tick=tick))
        jet._store_threat(_sam(tick=tick))
        jet.steer(jet.latest_observation, GOAL)
    assert jet.route_replans == 1
    jet._store_threat(_sam("SAM_2", position=(50.0, 75.0)))  # learned mid-flight
    before = jet.steer(jet.latest_observation, GOAL)
    assert jet.route_replans == 2
    assert before[0] != GOAL


def test_steer_is_a_straight_line_with_routing_off(monkeypatch):
    monkeypatch.setattr(config, "THREAT_MEMORY", True)
    jet = _jet_with_sam()
    assert jet.steer(jet.latest_observation, GOAL) == (GOAL, True)
    assert jet.route_replans == 0


def _fuel_for(length):
    frame = config.JET_FRAME_CATALOG["STRIKE_FIGHTER"]
    return length / frame.max_speed * frame.fuel_burn_per_tick * config.RTB_FUEL_SAFETY_MARGIN


def test_a_jet_whose_safe_path_does_not_fit_its_fuel_does_not_bid(routing):
    target = _target(position=GOAL)
    planner = RoutePlanner([_sam()], EXTENT, 20.0)
    straight = 2.0 * math.dist(START, GOAL)
    planned = planner.length(START, GOAL) + planner.length(GOAL, START)
    assert planned > 1.08 * straight
    # Fuel for the straight out-and-back, with a hair to spare, but not for the detour.
    obs = _obs("Jet_A", START, {"JDAM": 2}, [target]).model_copy(
        update={"home_base": START, "fuel": _fuel_for(straight * 1.04)}
    )
    assert compute_bid_proposals(obs, target, threat_contacts=[_sam()]) == []
    rich = obs.model_copy(update={"fuel": _fuel_for(planned * 1.1)})
    assert compute_bid_proposals(rich, target, threat_contacts=[_sam()])


def test_routing_off_leaves_the_fuel_rule_as_it_was(monkeypatch):
    target = _target(position=GOAL)
    obs = _obs("Jet_A", START, {"JDAM": 2}, [target]).model_copy(
        update={"home_base": START, "fuel": 1.0}
    )
    assert compute_bid_proposals(obs, target, threat_contacts=[_sam()])


def test_bingo_uses_the_length_of_the_planned_way_home(routing):
    jet = _jet_with_sam()
    obs = jet.latest_observation.model_copy(update={"home_base": GOAL})
    planned = RoutePlanner([_sam()], EXTENT, 20.0).length(START, GOAL)
    straight = math.dist(START, GOAL)
    # Enough fuel for the straight way home but not the detour.
    fuel = _fuel_for(straight * 1.02)
    assert fuel < _fuel_for(planned)
    jet.set_observation(obs.model_copy(update={"fuel": fuel}))
    assert jet.bingo_fuel_reached()
    jet.set_observation(obs.model_copy(update={"fuel": _fuel_for(planned) * 1.01}))
    assert not jet.bingo_fuel_reached()
