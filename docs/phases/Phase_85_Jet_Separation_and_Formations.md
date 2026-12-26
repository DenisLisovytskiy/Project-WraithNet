# Phase 85 — Jet Separation & Formations

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `docs/35_Realism_Scale_and_Usability_Roadmap_Phases_85_93.md` §1.1 and `wraithnet/behaviours.py`. Part A must land and be measured before Part B is started.

## Goal

Jets keep a safe distance from each other, and fly together when that helps.

## Why

* Two jets came within 1 unit of each other in 57 of 100 CONTESTED and in all 100 NIGHTMARE missions. The simulation does not notice, and in the 3D viewer the models overlap.
* Separation is checked only for the start positions.

## Part A — separation

Behind the switch `JET_SEPARATION`, default off:

1. Record the smallest distance between jets, and the number of ticks under the limit, in the run record. This part is always on.
2. A jet that will come within `MIN_JET_SEPARATION` of another in the next few ticks changes altitude first, and heading only when altitude rules leave no room.
3. Which jet gives way follows from a fixed rule both can work out alone: a jet on its run-in keeps its course, otherwise the one with the higher id moves. No messages are needed.
4. A jet uses its own sensors and the last known positions of others, not the world's list of jets.
5. Jets holding at the same point take different altitudes.
6. Terrain avoidance always wins over separation. Close to base, the limit does not apply.

Do not add collisions that destroy jets. First show that the swarm can avoid them.

## Part B — formations

Behind the switch `FORMATION_TRANSIT`, default off:

1. Two to four jets heading for the same area may fly as a group: one leads, the others hold a fixed offset.
2. A group forms only when the detour is short, and ends when a member gets a run-in, a threat reaction or bingo fuel.
3. If the leader is lost, the next jet by id leads.

Build this only if there is a reason besides looks. Name one that can be measured, for example shared warning of missiles, or an escort (Phase 73).

## Tests

* Two jets on a head-on course pass each other outside the limit.
* A jet on its run-in does not swerve.
* Over a mountain ridge, separation never pushes a jet below its safe altitude.
* Four jets holding at one point have four altitudes.
* Same seed, same run. With the switches off, golden summaries are unchanged.

## Acceptance criteria

1. Missions with two jets under 1 unit away from base: at most 5 of 100 on every preset.
2. Solve rate not lower and jets lost not higher. Report the change in ticks.
3. No new failures with the cause `TICK_CAP`; avoiding each other must not make jets circle forever.
4. Part B is kept only if its named benefit is shown.

## Non-goals

* No air traffic control and no reserved flight paths.
* No aerodynamic effects between jets.
