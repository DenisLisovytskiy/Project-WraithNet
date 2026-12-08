"""Phase 65 Part A: each behaviour on a hand-built observation, and exactly one applies."""

import pytest

from tests.conftest import observation as _obs, target_info as _target
from wraithnet.agents import JetAgentRuntime
from wraithnet.behaviours import BEHAVIOURS
from wraithnet.broker import MessageBroker


def _fly(obs, *, role="IDLE", commit=None):
    """The jet's intent for ``obs``, with the names of every behaviour that applied."""
    jet = JetAgentRuntime(obs.agent_id, MessageBroker())
    jet.set_observation(obs)
    jet.refresh_world_view()
    jet.role = role
    if commit is not None:
        jet._commit(*commit)
    intent = jet.decide_intent()
    return jet, intent, [b.name for b in BEHAVIOURS if b.applies(jet.situation)]


def _jdam_run(position, **fields):
    bunker = _target(target_id="Bunker", position=(50.3, 50.0))
    obs = _obs("Bomber", position, {"JDAM": 2}, [bunker]).model_copy(update=fields)
    return _fly(obs, commit=("Bunker", 2, "JDAM"))


def test_recover_flies_home_when_rtb():
    obs = _obs("Jet", (40.0, 40.0), {"JDAM": 1}, [])
    jet, intent, applying = _fly(obs, role="RTB")
    assert applying == ["RECOVER"] == [jet.behaviour]
    assert intent.action_type == "MOVE" and intent.target_position == obs.home_base


def test_release_fires_when_in_envelope_in_arc_and_level():
    jet, intent, applying = _jdam_run(
        (50.0, 50.0), current_heading=90.0, current_altitude=10.0
    )
    assert applying == ["RELEASE"] == [jet.behaviour]
    assert intent.action_type == "STRIKE" and intent.target_id == "Bunker"
    assert jet.committed_payload == 1


def test_line_up_turns_and_rolls_upright_without_spending_a_round():
    jet, intent, applying = _jdam_run(
        (50.0, 50.0), current_heading=90.0, current_roll_deg=170.0, current_altitude=10.0
    )
    assert applying == ["LINE-UP"] == [jet.behaviour]
    assert intent.action_type == "IDLE" and intent.desired_roll_deg == pytest.approx(0.0)
    assert jet.committed_payload == 2


def test_line_up_turns_toward_a_target_off_the_nose():
    jet, intent, applying = _jdam_run((50.0, 50.0), current_heading=270.0)
    assert applying == ["LINE-UP"] == [jet.behaviour]
    assert intent.desired_heading == pytest.approx(90.0)


def test_run_in_closes_on_a_gate_outside_weapon_range():
    jet, intent, applying = _jdam_run((10.0, 10.0))
    assert applying == ["RUN-IN"] == [jet.behaviour]
    assert intent.action_type == "MOVE" and intent.target_position != (50.3, 50.0)


def test_seek_flies_to_the_nearest_briefed_position():
    obs = _obs("Jet", (10.0, 10.0), {"JDAM": 1}, []).model_copy(
        update={"briefed_seek_positions": [(80.0, 80.0), (30.0, 10.0)]}
    )
    jet, intent, applying = _fly(obs)
    assert applying == ["SEEK"] == [jet.behaviour]
    assert intent.target_position == (30.0, 10.0)


def test_loiter_orbits_once_on_the_briefed_position():
    obs = _obs("Jet", (80.0, 80.0), {"JDAM": 1}, []).model_copy(
        update={"briefed_seek_positions": [(80.0, 80.0)]}
    )
    jet, intent, applying = _fly(obs)
    assert applying == ["LOITER"] == [jet.behaviour]
    assert intent.action_type == "IDLE" and intent.speed_fraction < 1.0


def test_hold_when_nothing_is_briefed_or_committed():
    jet, intent, applying = _fly(_obs("Jet", (10.0, 10.0), {"JDAM": 1}, []))
    assert applying == ["HOLD"] == [jet.behaviour]
    assert intent.action_type == "IDLE"
