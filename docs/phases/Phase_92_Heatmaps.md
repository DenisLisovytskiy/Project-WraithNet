# Phase 92 — Heatmaps

> **LLM implementation prompt:** Assume Phase 66 is complete. Read `build_run_record` in `wraithnet/metrics.py`, the matrix runner in `wraithnet/experiment.py` and `experiments/plot_allocation.py`. Do not keep full traces for whole sweeps; they are too large.

## Goal

A picture of where things happen across hundreds of runs: where jets die, where weapons are wasted, and where nobody ever looks.

## Why

* Sweeps report averages. A solve rate does not show that most losses happen in the same few places.
* `runs.jsonl` has no positions, and matrices keep no traces, so this cannot be worked out afterwards.

## Part A — record positions

Add a short event list to each run, in a separate file next to `runs.jsonl`: tick, position, kind, unit type.

| Event | Extra information |
|---|---|
| Jet lost | what destroyed it |
| Weapon released | weapon, target type, hit, miss or intercepted |
| Target surviving at the end | failure cause (Phase 66) |
| Jet close pass | only if Phase 85 is done |

Also store, per run, how many ticks each cell of a coarse grid was in view of at least one jet. The option `--events` turns this on. Without it, sweeps stay as they are.

## Part B — a common frame

Every generated map is different, so adding map coordinates of different seeds together mostly shows noise. Offer two views:

1. **One scenario, many runs:** the same map with different combat seeds or settings. Real map coordinates on top of the terrain.
2. **Many scenarios:** positions relative to something that has a meaning in all of them: distance and direction from the nearest SAM site, from the target attacked, or from base along the line to the objective.

## Part C — output

1. `python -m wraithnet.heatmap results/<name> --view sam --event jet_lost` writes a PNG.
2. With two cells it draws the difference, so that the effect of a feature can be seen. Use a colour scale that works for colour-blind readers, and show the number of events: a map made from 12 losses must look like one.
3. For the one-scenario view, the 3D viewer can lay the heatmap over the terrain. Build this last.

Matplotlib becomes an optional dependency for this command, not for the simulator.

## Tests

* The number of events matches the counts in the run record.
* A hand-made event list gives the expected cells.
* The relative view gives the same result for a scenario and its mirrored copy.
* Without `--events`, output files are unchanged.

## Acceptance criteria

1. The report uses heatmaps to answer three questions: where do jets die relative to a SAM's range, where are weapons wasted, and how much of the search area is never seen?
2. At least one answer leads to a concrete proposal. If none does, say so.
3. With `--events`, a sweep takes at most 5% longer, and the event file is at most 20 KB per run on average.

## Non-goals

* No web dashboard and no database.
* No statistics beyond counts and differences. Judging a feature stays with the paired intervals in `table.md`.
