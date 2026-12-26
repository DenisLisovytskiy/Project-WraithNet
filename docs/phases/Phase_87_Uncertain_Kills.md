# Phase 87 — Uncertain Kills

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Search for every use of `hp_remaining` in `wraithnet/agents.py`, `wraithnet/behaviours.py`, `wraithnet/allocators.py` and `wraithnet/bid_utility.py` before coding; there are many. The world's true values stay as they are. Only what a jet is told changes.

## Goal

After a strike, the swarm has to find out whether it worked, and decide between looking again, striking again and moving on.

## Why

* Each jet reads the exact remaining hit points of every target in sensor range and passes them on by radio.
* So overkill and missed kills cannot come from a wrong belief. Doc 33's main limit is ammunition, and firing again "to be sure" is exactly what costs ammunition.
* Checking a strike is a task a jet without weapons can still do.

## Part A — what a jet can see

Scenario setting `uncertain_damage`, default off:

1. An observation gives one of three states: `INTACT`, `DAMAGED` or `DESTROYED`, not a number.
2. The state can be wrong. The chance of a mistake falls with closeness and with time in view, and is higher for bunkers, whose damage is hard to see from outside.
3. A site that fires or emits is certainly not destroyed.
4. The original hit points of each target type are known, as today.

## Part B — belief

1. A jet keeps an estimated remaining value per target: the starting value, lowered by reported hits, corrected by what is seen.
2. Reports carry the observation and who made it, not only a conclusion. Counting one hit twice must be impossible, so each release has an id.
3. The auction asks for the estimated remaining hit points. Everything that reads `hp_remaining` for a decision reads the estimate.

## Part C — checking

Behind the switch `STRIKE_ASSESSMENT`, default off:

1. After a strike, if the estimate is unclear, the swarm can announce an `ASSESS` task: get close enough to see.
2. It is announced only when it is worth more than simply firing again. For a target with a common weapon available, a second shot can be cheaper than a look.
3. A jet that passes by anyway checks without a contract.

The mission ends by the true state, as today. The jets go home when they believe that they are finished (`RADIO_MISSION_BY_KNOWLEDGE`). They can be wrong, and that must show in the debrief as its own failure cause.

## Tests

* The same hit reported by two jets is counted once.
* A target wrongly seen as destroyed is corrected when it fires.
* A target believed dead by everyone but still alive leads to a failed mission with the new cause.
* No agent code reads the true value when the setting is on. Test this by giving the world a value that would change the decision.
* With the setting off, golden summaries are unchanged.

## Acceptance criteria

1. Sweep: exact, uncertain without `STRIKE_ASSESSMENT`, and uncertain with it. Report solve rate, rounds per hit point destroyed, ticks, and missions ended too early.
2. Checking lowers rounds wasted on dead targets or missions ended too early, with an interval clear of zero, and does not lower the solve rate.
3. Chosen default error rates are written down with a reason.

## Non-goals

* No image processing and no satellites.
* No false reports on purpose. That is Phase 82.
