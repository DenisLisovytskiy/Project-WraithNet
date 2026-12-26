# Phase 76 — Defend Missions

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `docs/34_Uncertainty_Trust_and_Opponents_Roadmap_Phases_76_84.md` §2, `wraithnet/objectives.py` and `wraithnet/tanks.py` before coding. The objective types already exist; do not add new ones. Attack missions must behave exactly as before.

## Goal

A mission type where the swarm protects something from an advancing enemy instead of destroying a fixed list of targets.

## Why

* `PROTECT` and `SURVIVE` are in the schema and are evaluated at mission end, but no agent reads them and the generator never creates them.
* In an attack mission every target is known at the start. In a defence, work arrives over time, so the swarm must hold jets and weapons back. That is a much harder test for a task auction.

## Part A — something to protect, something that attacks

1. Add a friendly ground installation (depot, radar or command post) with hit points. A friendly carrier can be a protected subject as well.
2. Enemy tanks with the `ADVANCE` order may fire at a protected installation in range. Today they fire only at other tanks.
3. Attackers arrive in waves. A scenario lists each wave's units and start tick; before that tick they are not in play.
4. If Phase 72 is done, a wave may contain enemy aircraft.

## Part B — the swarm's side

Behind the switch `DEFENCE_TASKING`, default off:

1. A known enemy's priority rises as its estimated arrival at the protected subject gets closer: distance minus weapon range, divided by speed.
2. Untasked jets hold near the protected subject, on the side the enemy was last seen, reusing `Loiter`.
3. A jet does not go home with useful weapons while a `SURVIVE` or `PROTECT` objective is running and it has fuel. If Phase 69 is done, jets rearm in turns, so that not all are on the ground together.

## Part C — generator and editor

1. A mission type `DEFEND` with parameters for wave count, wave size and time between waves. Bump `GENERATOR_VERSION`.
2. Feasibility: ammunition must cover all waves, and at least one jet must be able to reach each wave before it can fire at the subject.
3. The editor can place the installation and set waves. The HUD shows the subject's hit points and the time left.

## Tests

* An undefended installation is destroyed and the mission fails.
* A `SURVIVE` mission ends as solved at `until_tick` with the subject alive.
* Of two equal tanks, the one closer to firing range is auctioned first.
* Units of a later wave cannot be seen or hit before their start tick.
* Golden summaries of attack missions are unchanged.

## Acceptance criteria

1. 100 seeds on 3 defence difficulties: the solve rate is neither 0 nor 100 on at least two of them.
2. `DEFENCE_TASKING` on vs off: the solve rate or the subject's remaining hit points improve, with an interval clear of zero.
3. `cnp`, `greedy_nearest` and `central_fog` are compared on defence missions. The report says whether the result differs from attack missions.

## Non-goals

* No ground capture, no building or repairing.
* No attacks on the home base. Losing it would break recovery for every jet.
