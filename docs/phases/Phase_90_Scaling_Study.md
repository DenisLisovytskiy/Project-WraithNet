# Phase 90 — Scaling Study

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `docs/35_Realism_Scale_and_Usability_Roadmap_Phases_85_93.md` §1.3 and `docs/phases/Phase_60_Simulation_Hot_Path_Performance.md`. This is a measurement phase. Optimise only what the profile shows, and keep every result identical.

## Goal

Know how the auction behaves with 10, 25, 50, 100 and 200 jets: how fast it runs, how much it talks and how well it decides compared with a central planner.

## Why

* The usual argument for a decentralised swarm is that it scales. This project has never tested it: the generator stops at 20 jets.
* A first measurement shows messages growing in line with the number of jets, and time per tick jumping from 2.6 ms at 10 jets to 42.7 ms at 25. Nobody knows why.
* `MAX_TICK_NEGOTIATION_YIELDS` cuts a tick's negotiation off after 256 scheduling rounds. In a large swarm this could silently drop auctions.

## Part A — explain the jump

Profile 10, 15, 20 and 25 jets on the same missions. Name the function and the reason. Copied jets start on the same positions as the originals, so first rule out that the test itself causes it.

## Part B — missions that grow

1. Raise the generator's limits, and add a scale parameter that multiplies jets, targets and threats together and enlarges the map to keep the density the same.
2. The feasibility check must still hold. Report how long generation takes; `_max_flow_covers_hp` works on a full matrix of units and targets.
3. Existing presets must generate exactly the same scenarios as before.

## Part C — measure

A matrix `experiments/scaling_v1.json` with sizes 10, 25, 50, 100 and 200 and the allocators `cnp`, `greedy_nearest` and `central_fog`. Per cell:

* solve rate, jets lost, and ticks;
* wall time per tick, split into negotiation and world;
* messages per tick and per target destroyed;
* how often the negotiation cut-off was reached;
* the gap between `cnp` and `central_fog`.

Use fewer seeds for the large sizes if needed, and say so.

## Part D — fix what breaks

Only for problems found in A and C. Likely candidates: inviting only jets near the target instead of everybody, and a spatial index for sensor checks. Limiting invitations changes behaviour, so it goes behind a switch and is judged by a sweep.

## Tests

* The scale parameter at 1 gives the same scenario as today.
* A 100-jet mission is repeatable with the same seed.
* Reaching the negotiation cut-off is counted.
* Pure speed improvements leave golden summaries unchanged.

## Acceptance criteria

1. The report has one chart per measure, with swarm size on the horizontal axis, and answers in a sentence: up to which size does the auction work well, and what limits it?
2. The jump between 10 and 25 jets is explained.
3. A 100-jet mission runs at 10 ticks per second or better on a laptop, or the report says what prevents it.
4. The viewer opens a 100-jet replay. Its frame rate is reported.

## Non-goals

* No rewrite in another language and no use of several machines.
* No hierarchy of groups or leaders. If the study shows that one is needed, that is a new phase.
