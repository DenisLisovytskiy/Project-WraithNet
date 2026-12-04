"""Phase 61: yardstick allocators, the matrix runner and its statistics."""

import itertools
import json
import random

import pytest

from wraithnet import config
from wraithnet.allocators import (
    CentralAllocator,
    GreedyNearestAllocator,
    JetView,
    Option,
    RandomAllocator,
    TargetView,
    max_utility_matching,
)
from wraithnet.experiment import RUNS_FILE, load_matrix, main, read_rows, run_one
from wraithnet.experiment_stats import bootstrap_ci, paired_differences

ALLOCATORS = {
    "random": lambda: RandomAllocator(seed=3),
    "greedy_nearest": GreedyNearestAllocator,
    "central": lambda: CentralAllocator(sees_truth=True),
}


def _option(utility: float, damage_milli: int = 1000) -> Option:
    return Option("JDAM", 1, utility, damage_milli)


def _three_by_three() -> tuple[list[JetView], list[TargetView]]:
    """Nearest pairing (A-T1, B-T2, C-T3) is worth 0.7; swapping A and B is worth 2.3."""
    jets = [
        JetView("A", (0.0, 0.0), {"T1": _option(0.1), "T2": _option(0.9)}),
        JetView("B", (10.0, 0.0), {"T1": _option(0.9), "T2": _option(0.1)}),
        JetView("C", (20.0, 0.0), {"T3": _option(0.5)}),
    ]
    targets = [
        TargetView("T1", (1.0, 0.0), 1000),
        TargetView("T2", (11.0, 0.0), 1000),
        TargetView("T3", (21.0, 0.0), 1000),
    ]
    return jets, targets


def _picked(assignments) -> dict[str, str]:
    return {jet: a.target_id for jet, a in assignments.items()}


def _total(jets, assignments) -> float:
    options = {j.agent_id: j.options for j in jets}
    return sum(options[jet][a.target_id].utility for jet, a in assignments.items())


def test_greedy_nearest_pairs_each_jet_with_the_closest_target():
    jets, targets = _three_by_three()
    assert _picked(GreedyNearestAllocator().assign(0, jets, targets)) == {
        "A": "T1", "B": "T2", "C": "T3",
    }


def test_central_allocator_takes_the_highest_total_utility():
    jets, targets = _three_by_three()
    assert _picked(CentralAllocator(sees_truth=True).assign(0, jets, targets)) == {
        "A": "T2", "B": "T1", "C": "T3",
    }


def test_random_allocator_gives_every_jet_a_target_it_can_hit_and_repeats_per_seed():
    jets, targets = _three_by_three()
    first = _picked(RandomAllocator(seed=7).assign(0, jets, targets))
    assert first == _picked(RandomAllocator(seed=7).assign(0, jets, targets))
    assert sorted(first) == ["A", "B", "C"]
    assert len(set(first.values())) == 3, "each target needs exactly one jet"
    assert all(first[j.agent_id] in j.options for j in jets)


def test_a_target_needing_two_hits_gets_two_jets():
    jets = [
        JetView("A", (0.0, 0.0), {"T1": _option(0.5)}),
        JetView("B", (1.0, 0.0), {"T1": _option(0.4)}),
    ]
    targets = [TargetView("T1", (0.0, 1.0), 2000)]
    for make in ALLOCATORS.values():
        assert _picked(make().assign(0, jets, targets)) == {"A": "T1", "B": "T1"}


def test_covered_targets_and_jets_without_a_weapon_get_nothing():
    jets = [JetView("A", (0.0, 0.0), {"T1": _option(0.5)}), JetView("B", (0.0, 0.0), {})]
    targets = [TargetView("T1", (0.0, 1.0), 0)]
    for make in ALLOCATORS.values():
        assert make().assign(0, jets, targets) == {}


def _brute_force_best(utility):
    rows, cols = len(utility), len(utility[0])
    best = 0.0
    for perm in itertools.permutations(range(max(rows, cols)), rows):
        pairs = [(r, c) for r, c in enumerate(perm) if c < cols and utility[r][c] is not None]
        best = max(best, sum(utility[r][c] for r, c in pairs))
    return best


def test_matching_is_optimal_and_the_central_allocator_beats_every_other():
    rng = random.Random(61)
    for _ in range(200):
        n_jets, n_targets = rng.randint(1, 5), rng.randint(1, 5)
        utility = [
            [None if rng.random() < 0.3 else round(rng.random(), 3) for _ in range(n_targets)]
            for _ in range(n_jets)
        ]
        pairs = max_utility_matching(utility)
        assert len({r for r, _ in pairs}) == len({c for _, c in pairs}) == len(pairs)
        assert all(utility[r][c] is not None for r, c in pairs)
        assert sum(utility[r][c] for r, c in pairs) == pytest.approx(_brute_force_best(utility))

        jets = [
            JetView(
                f"J{r}",
                (rng.random() * 100, rng.random() * 100),
                {f"T{c}": _option(u) for c, u in enumerate(row) if u is not None},
            )
            for r, row in enumerate(utility)
        ]
        targets = [
            TargetView(f"T{c}", (rng.random() * 100, rng.random() * 100), 1000)
            for c in range(n_targets)
        ]
        totals = {name: _total(jets, make().assign(0, jets, targets)) for name, make in ALLOCATORS.items()}
        assert totals["central"] >= max(totals.values()) - 1e-9


def test_bootstrap_of_a_constant_sample_has_zero_width():
    assert bootstrap_ci([4.0] * 25) == (4.0, 4.0, 4.0)
    assert bootstrap_ci([]) is None


def test_paired_difference_of_identical_runs_is_zero():
    runs = {seed: float(seed % 3) for seed in range(30)}
    diffs = paired_differences(runs, dict(runs))
    assert diffs == [0.0] * 30
    assert bootstrap_ci(diffs, lambda v: sum(v) / len(v)) == (0.0, 0.0, 0.0)
    assert paired_differences({1: 1.0, 2: 3.0}, {2: 1.0, 5: 0.0}) == [2.0]


def test_legacy_utility_run_puts_config_back_for_the_next_job():
    row = run_one({
        "preset": "TRAINING", "seed": 0, "max_ticks": 5, "params": {},
        "config_overrides": {}, "allocator": "cnp_legacy_utility",
        "keep_traces": "none", "trace_dir": None, "commit": "test",
    })
    assert row["outcome"] != "ERROR", row.get("error")
    assert row["allocator"] == "cnp_legacy_utility"
    assert config.BID_UTILITY_LEGACY is False


def test_matrix_rejects_unknown_allocators_and_duplicate_cells(tmp_path):
    path = tmp_path / "m.json"
    base = {"name": "m", "presets": ["TRAINING"], "seeds": "0"}
    path.write_text(json.dumps({**base, "cells": [{"cell": "x", "allocator": "auction"}]}))
    with pytest.raises(ValueError, match="unknown allocator"):
        load_matrix(path)
    path.write_text(json.dumps({**base, "cells": [{"cell": "x"}, {"cell": "x"}]}))
    with pytest.raises(ValueError, match="unique"):
        load_matrix(path)


@pytest.mark.slow
@pytest.mark.e2e
def test_matrix_runs_every_cell_and_resume_adds_nothing(tmp_path):
    spec = {
        "name": "tiny", "max_ticks": 300, "presets": ["TRAINING"], "seeds": "0-1",
        "baseline_cell": "greedy_nearest",
        "cells": [{"cell": name, "allocator": name} for name in (
            "cnp", "cnp_legacy_utility", "random", "greedy_nearest", "central_oracle", "central_fog",
        )],
    }
    path, out = tmp_path / "tiny.json", tmp_path / "out"
    path.write_text(json.dumps(spec))
    main(["--matrix", str(path), "--out", str(out), "--workers", "2"])
    rows = read_rows(out / RUNS_FILE)
    assert len(rows) == 12
    assert {r["outcome"] for r in rows} == {"SOLVED"}
    table = (out / "table.md").read_text(encoding="utf-8")
    assert all(f"`{c['cell']}`" in table for c in spec["cells"])
    main(["--matrix", str(path), "--out", str(out), "--workers", "2", "--resume"])
    assert len(read_rows(out / RUNS_FILE)) == 12
