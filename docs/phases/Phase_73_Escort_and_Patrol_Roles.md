# Phase 73 — Escort & Patrol Roles

> **LLM implementation prompt:** Assume Phases 0–72 are complete. Read `wraithnet/behaviours.py` and the contract lifecycle in `wraithnet/agents.py` first. Use the existing contract net for the new tasks; do not add a second assignment mechanism. Everything goes behind the switch `ESCORT_TASKS`, default off.

## Goal

The swarm decides for itself which jets protect others and which jets strike.

## Why

* After Phase 72, jets defend only themselves. A strike jet full of bombs has to run or die.
* Every contract today ends with a destroyed target. A protection task lasts for a period and has no kill at the end, so it tests whether the protocol handles more than strikes.
* Doc 23 and Phase 65 left escort for the time when there is something to escort against.

## Part A — two new task types

| Task | Announced by | Ends when |
|---|---|---|
| `ESCORT` | a contractor whose route is exposed to a known enemy fighter | the strike is done, the escorted jet turns home, or either jet is lost |
| `PATROL` | a jet that knows of enemy fighters near several open targets | no known fighter remains in the area, or the time limit passes |

A bid is based on air-to-air missiles left, distance and fuel. Jets without air-to-air missiles do not bid.

## Part B — value

An escort is worth the expected loss it prevents: the escorted jet's exposure to the fighter times the value of that jet and its contract. Use the same units as strike bids, so a jet can compare the two. If no escort bids, the strike jet decides on its own whether to continue. A strike must never wait forever for an escort.

## Part C — behaviours

Add `Escort` and `Patrol` to the behaviour list:

* `Escort` keeps a position between the strike jet and the threat, engages a fighter that comes within launch range, and does not chase it beyond a set distance.
* `Patrol` flies an orbit over the assigned area, reusing `Loiter`.

## Part D — display

The roster and the 3D viewer show who escorts whom.

## Tests

* A strike jet facing a known fighter gets an escort when a suitable jet is free, and continues or releases its contract when none is.
* An escort returns to its position after a short engagement.
* The escorted jet is lost: the escort becomes available for other work within a few ticks.
* No escort for an escort.
* With no enemy aircraft, no such task is ever announced.

## Acceptance criteria

1. Sweep with 2 and 4 enemy fighters, switch on vs off: fewer strike jets lost to fighters, with an interval clear of zero on at least one preset.
2. Solve rate not lower. If escorts take too many jets from strikes, the report says so.
3. Message cost per mission is reported.
4. No new runs that end at the tick cap.

## Non-goals

* No fixed formations and no permanent roles. Every jet can still do every task its payload allows.
* No escort for tanks or ships.
