# Honest Feasibility Report

Phase 66 result. Matrix: `experiments/feasibility_v1.json`. Raw runs: `results/feasibility_v1b/runs.jsonl` (the `results/` folder is gitignored).

Reproduce: `python -m wraithnet.experiment --matrix experiments/feasibility_v1.json --workers 12 --keep-traces none --out results/feasibility_v1b`

## What changed

The feasibility check and the world now share `min_overflight_altitude`. A weapon with a `max_release_altitude` counts toward a target only if that floor is at or under the ceiling. Failures of that kind use the issue code `RELEASE_CEILING`. Enemy tanks are in the air-ammunition budget even when friendly tanks are present. Weapon units contribute their real damage to the flow; a damage-2 or damage-3 round may still split across targets (documented approximation).

The generator is version 5. It repairs a roster by swapping JDAM/GUN_POD rounds for AGM-65 or AGM-84 when a target sits above the JDAM ceiling. Seeds 0–99 on all four presets generated, and every accepted scenario passed the ceiling-aware flow.

Each unsolved run records `failure_cause` and `surviving_targets_by_type`. The default golden summary is unchanged.

## Baseline, seeds 0–99, default switches

Old baseline from doc 33 (generator v4): TRAINING not listed there; STANDARD 80, CONTESTED 6, NIGHTMARE 1 solved of 100.

| Preset | Solved | Jets lost | TICK_CAP | Main failure causes |
|---|---:|---:|---:|---|
| TRAINING | 100 | 0.00 | 0 | — |
| STANDARD | 81 | 0.05 | 0 | NO_USABLE_WEAPON 15, JETS_LOST 2, LEFT_WITH_WEAPONS 2 |
| CONTESTED | 8 | 0.89 | 0 | JETS_LOST 39, UNREACHABLE_RELEASE 24, NO_USABLE_WEAPON 17, LEFT_WITH_WEAPONS 8, NOT_FOUND 3, INTERCEPTED 1 |
| NIGHTMARE | 5 | 1.30 | 0 | JETS_LOST 44, UNREACHABLE_RELEASE 28, LEFT_WITH_WEAPONS 15, NO_USABLE_WEAPON 7, INTERCEPTED 1 |

Every unsolved run has a cause. `TICK_CAP` is 0% of unsolved runs.

`UNREACHABLE_RELEASE` is still common on CONTESTED and NIGHTMARE: the roster now carries a weapon that can be released on the high target, but the swarm still spends the wrong rounds or never gets the right jet there. Phase 67 is the loadout and reservation pass.
