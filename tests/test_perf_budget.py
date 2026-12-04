"""Phase 60 Part D: a floor on simulated ticks per second.

Before Phase 60, CONTESTED seed 3 flew about 250 ticks/s on an i5-12500H; after
it, about 1,800. The floor sits at 3x the old rate, so only a real regression
on a comparable machine trips it.
"""

import asyncio
import time

import pytest

from wraithnet.generation_presets import parameters_for_preset
from wraithnet.main import run_scenario
from wraithnet.scenario_generator import generate_scenario

pytestmark = pytest.mark.slow

MIN_TICKS_PER_SECOND = 750


def test_contested_mission_tick_rate_stays_above_the_floor():
    scenario = generate_scenario(parameters_for_preset("CONTESTED", seed=3)).scenario
    started = time.perf_counter()
    bridge = asyncio.run(run_scenario(scenario, max_ticks=1000, trace=False))
    rate = bridge.model.tick / (time.perf_counter() - started)
    assert bridge.model.tick > 300, "the guard needs a long mission to time"
    assert rate > MIN_TICKS_PER_SECOND, f"{rate:.0f} ticks/s"
