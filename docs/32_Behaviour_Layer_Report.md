# Behaviour Layer Report

Phase 65 result. Design: [doc 31](31_Behaviour_Layer_and_Threat_Aware_Routing_Design_Document.md). Matrix: `experiments/behaviour_v1.json`. Raw runs: `results/behaviour_v1/runs.jsonl`, table: `results/behaviour_v1/table.md` (the `results/` folder is gitignored, so rerun the command below to regenerate).

Reproduce: `python -m wraithnet.experiment --matrix experiments/behaviour_v1.json --workers 12 --keep-traces none --out results/behaviour_v1`

## Setup

100 seeds (0-99) per preset, four presets, 1000 tick cap, seven cells, 2,800 runs. Intervals are 95% percentile bootstrap (2,000 resamples). The sweep was not reduced.

| cell | switches on | compared with |
|---|---|---|
| `baseline` | none | |
| `threat` | `THREAT_MEMORY`, `ROUTE_EXPOSURE` | `baseline` |
| `B_route` | threat + `ROUTE_PLANNING` | `threat` |
| `life` | `RADIO_CONTRACT_LIFECYCLE` | `baseline` |
| `C_deconflict` | life + `RELEASE_DECONFLICT` | `life` |
| `C_suppress` | threat + `SUPPRESSION_HOLD` | `threat` |
| `all` | threat + route + lifecycle + both Part C switches | `threat` |

Each switch is compared with the cell it depends on: routing plans over the threat picture, deconfliction needs the heartbeat, standoff needs threat memory.

A first run of the sweep found six `TICK_CAP` runs in `B_route`: a jet flying a route could orbit a waypoint inside its turning circle for ever. A waypoint that is inside twice the turn radius and more than 90 degrees off the nose now counts as passed (tested). `B_route` and `all` were re-run after the fix; the table below is the re-run. One `TICK_CAP` is left, in `all`, NIGHTMARE seed 83: a jet is still on `RUN-IN` after a moving ship target at the end. The same seed ends normally in `B_route` and in `threat`, so it comes from the Part C switches together with routing. It is not diagnosed.

## Results: jets lost, solved, ticks

Solved % and mean jets lost, with the bootstrap interval for jets lost. Ticks is the median over solved runs.

| preset | cell | solved % | jets lost | ticks (solved) |
|---|---|---|---|---|
| STANDARD | `threat` | 76 | 0.08 [0.03, 0.13] | 190 |
| STANDARD | `B_route` | 77 | 0.07 [0.03, 0.13] | 193 |
| STANDARD | `all` | 77 | 0.05 [0.01, 0.09] | 201 |
| CONTESTED | `threat` | 6 | 0.93 [0.77, 1.10] | 428 |
| CONTESTED | `B_route` | 7 | 0.92 [0.77, 1.08] | 401 |
| CONTESTED | `all` | 8 | 0.94 [0.78, 1.10] | 476 |
| NIGHTMARE | `threat` | 4 | 1.45 [1.21, 1.68] | 535 |
| NIGHTMARE | `B_route` | 1 | 1.60 [1.36, 1.82] | 560 |
| NIGHTMARE | `all` | 2 | 1.59 [1.35, 1.83] | 593 |

TRAINING is 100% solved with no losses in every cell.

* **Routing (`B_route` against `threat`).** Jets lost do not fall: -0.01 on STANDARD, -0.01 on CONTESTED, +0.15 on NIGHTMARE, every difference inside the interval. Solved: +1, +1, -3 points (intervals include 0). The median ticks of the few solved NIGHTMARE runs (n = 1) say nothing.
* **Release deconfliction (`C_deconflict` against `life`).** No measured effect: solved, ticks, jets lost and distance are identical in every preset (messages rise by about 4% from the relayed heartbeats). The behaviour is tested, but in these missions it hardly ever applies: it needs rounds in flight to cover the target while a second contractor is in arc, and the auction normally gives a target to one contractor at a time.
* **Suppression standoff (`C_suppress` against `threat`).** Jets lost: -0.03 on STANDARD (0.05 vs 0.08), +0.03 on CONTESTED, +0.11 on NIGHTMARE; solved: +1, -2, -1 points. Intervals include 0 everywhere.
* **All together.** Solved +1, +2, -2 points against `threat`; jets lost 0.05, 0.94, 1.59 against 0.08, 0.93, 1.45. Messages rise (NIGHTMARE 714 vs 569).

## Acceptance criteria

1. **`decide_intent` is a short dispatcher; no behaviour over about 60 lines.** Met.
2. **Behaviour name on the trace and in the roster.** Met.
3. **Sweep, routing on vs off: jets lost down, solve rate not lower, median ticks reported.** **Not met.** Jets lost are not lower in any preset beyond noise and are higher on NIGHTMARE (1.60 vs 1.45, interval overlaps); the solve rate is not lower on STANDARD and CONTESTED and lower by 3 points on NIGHTMARE (interval [-7, +0]). Median ticks are in the table. The planner routes round the envelopes it knows, but in these presets jets are lost mostly where they cannot know in advance (guns and SAMs not yet seen, fighters), so the knowledge it plans over comes too late. That is a reading of the numbers, not a tested cause.
4. **At most a 10% tick-rate drop on the Phase 60 benchmark.** Met, narrowly. `CONTESTED` seed 3, four interleaved rounds on one idle machine, mean ticks per second:

| run | ticks/s |
|---|---|
| `main`, all switches off | 1671 |
| this branch, all switches off | 1617 (-3.2%) |
| `main`, `THREAT_MEMORY` + `ROUTE_EXPOSURE` | 1546 |
| this branch, same switches | 1516 (-1.9%) |
| this branch, same + `ROUTE_PLANNING` | 1407 (-7.2% against the line above, -9.0% against `main`) |

The cost of routing was about 37% before the planner was memoised, per-signature cached, windowed, given a coarser lattice (0.75 turn radius) and spared from fuel checks where the fuel is far above the straight-line need (`ROUTE_DETOUR_BOUND`).

## Equivalence

With the Part B and C switches off, 24 mission summaries (4 presets x seeds 0-5) are identical to `main`'s. The golden summaries are unchanged.

## Reductions and what is not built

* The two further decommit triggers from Phase 64 (exposure threshold, defensive abort) are not built. Routing did not reduce losses, so there is no evidence here that they would help, and they would add to a path where the evidence is weak.
* The planner has no terrain, because the observation has none and the world lifts jets over obstacles itself.
* Suppression standoff releases the jet when the SAM leaves its threat picture. A jet outside the envelope may not see the SAM die; the contact then lasts until its time to live or the standoff timeout.
