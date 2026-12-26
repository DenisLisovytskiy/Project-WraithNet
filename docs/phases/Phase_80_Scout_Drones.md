# Phase 80 — Scout Drones

> **LLM implementation prompt:** Assume Phases 0–68, 77 and 79 are complete. Read `JET_FRAME_CATALOG` in `wraithnet/config.py` and the bidding code in `wraithnet/agents.py`. A drone is a new airframe in the existing agent class, not a new kind of agent.

## Goal

Small unarmed drones that search, watch targets and extend the radio network, working through the same auction as the jets.

## Why

* All jets do every job today. A member that can see but not shoot makes the swarm truly mixed.
* After Phase 77 finding targets takes time, and every jet that searches is not striking.
* A drone is a natural relay (Phase 79) and is cheap to lose, which gives the swarm a real choice about risk.

## Part A — the airframe

1. Add `SCOUT_DRONE` to the catalogue: slow, one hit point, small radar and heat signature, long endurance, no weapon slots.
2. Find every place that assumes a jet has weapons. An empty jet goes home as WINCHESTER; a drone must not.
3. Count drone losses separately from jet losses in metrics and in the debrief.

## Part B — tasks

Behind the switch `SCOUT_TASKS`, default off:

| Task | Purpose |
|---|---|
| Search | the Phase 77 search, with drones preferred for it |
| `WATCH` | stay in sensor range of a moving target or a known threat, so that its position stays fresh for a striking jet |
| `RELAY` | from Phase 79 |

A `WATCH` contract is announced by a jet that holds a strike on a moving target it cannot see yet.

## Part C — risk

1. Bids already include the risk to the bidder. Add a value per airframe, so a drone accepts risk that a jet should not.
2. A drone may fly into a suspected SAM area to find out whether a site is active. Limit how many drones may be spent on this per mission.

## Part D — launching

Drones start from the home base, or are released from a jet and take one weapon slot. Build the first; build the second only if the sweep shows that drones help.

## Tests

* A drone never bids on a strike and never goes home as WINCHESTER.
* A moving ship watched by a drone is hit by a jet that never saw it on its own sensor.
* When the drone is lost, the strike continues or is released, but does not hang.
* A scenario without drones is unchanged.

## Acceptance criteria

1. Sweep with 0, 2 and 4 drones: ticks to find all subjects, solve rate, jets lost, drones lost.
2. **Fair comparison:** also compare 2 drones with 1 extra jet. Drones must not look good only because the swarm is larger.
3. Drones lower the time to find all subjects, with an interval clear of zero.

## Non-goals

* No armed drones and no swarms of dozens.
* No recovery or reuse of drones released from a jet.
