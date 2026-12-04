"""Phase 60: the hot-path caches must not change a single outcome.

The golden file was written on the commit before Phase 60. After an intended
behaviour change, regenerate with
``WRAITHNET_UPDATE_GOLDEN=1 pytest tests/test_perf_equivalence.py -m slow``
and review the JSON diff in the commit.
"""

import asyncio
import json
import os
from pathlib import Path

import pytest

from wraithnet.generation_presets import parameters_for_preset
from wraithnet.main import run_scenario
from wraithnet.metrics import summarize
from wraithnet.scenario_generator import generate_scenario

pytestmark = [pytest.mark.slow, pytest.mark.e2e]

GOLDEN = Path(__file__).resolve().parent / "golden" / "seed_summaries.json"
MISSIONS = [
    (preset, seed)
    for preset in ("TRAINING", "STANDARD", "CONTESTED", "NIGHTMARE")
    for seed in range(6)
]


def _summary(preset: str, seed: int) -> dict:
    scenario = generate_scenario(parameters_for_preset(preset, seed=seed)).scenario
    bridge = asyncio.run(run_scenario(scenario, max_ticks=1000, trace=False))
    return json.loads(json.dumps(summarize(bridge.model)))


def test_seed_summaries_match_the_golden_file():
    summaries = {f"{p}-{s}": _summary(p, s) for p, s in MISSIONS}
    if os.environ.get("WRAITHNET_UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(
            json.dumps(summaries, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for key, summary in summaries.items():
        assert summary == expected[key], key
