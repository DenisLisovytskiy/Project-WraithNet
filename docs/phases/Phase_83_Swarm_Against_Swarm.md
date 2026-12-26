# Phase 83 — Swarm Against Swarm

> **LLM implementation prompt:** Assume Phases 0–68 and 72 are complete; Phase 73 is recommended. Write a short design document first, using the next free number in `docs/`, and get it reviewed. Part A is a refactor that must land alone with golden summaries unchanged.

## Goal

Two swarms with the same abilities fight each other, each run by its own auction.

## Why

* So far the swarm is measured against fixed or scripted enemies. A script has weaknesses that a policy can fit by accident.
* Two configurations playing each other is the most direct comparison possible: CNP against greedy, with features on against off.
* It is the most watchable mission type the viewer could show.

## Part A — two sides in the world

1. `JetAgent.faction` always returns `FRIENDLY`. Make it a real field, and give each side its own base, objectives and radio network.
2. Carriers are always friendly and corvettes always enemy. Leave ships out of these missions at first.
3. List every place that means "the swarm" when it says "all jets": mission end, metrics, recall, allocators, viewers. Each must say which side it means.
4. A side never receives the other side's messages or observations. Add a test that would catch a leak.

## Part B — configuration per side

Switches are module-level values in `config.py`, read all over the code, so both sides would share them. Choose one approach in the design document. Default: give each agent a settings object holding only the behaviour switches that remain after Phase 68, and leave physical constants global.

Each side can also use its own allocator from Phase 61.

## Part C — mission

1. Symmetric by default: the same roster, mirrored start positions, and a few ground targets to attack and to defend on each side.
2. A side wins by completing its objectives first. Otherwise the result at the tick cap is decided by objectives done, then by jets left. A draw is possible.
3. Both sides decide on the same picture of a tick before anything moves. The order of agents must not favour one side.

## Part D — tournament

`experiment.py` gets a match mode: every configuration against every other, each seed played twice with sides swapped. The report gives win rates with intervals.

## Tests

* The same configuration on both sides over 200 seeds: the win rate for one side has an interval that includes 50%. This is the most important test in the phase.
* Swapping sides on a symmetric map mirrors the result.
* No message crosses between sides.
* One-sided missions have unchanged golden summaries after Part A.

## Acceptance criteria

1. The fairness test passes.
2. A tournament of `cnp`, `greedy_nearest` and `random`, with a table in the report. `central_oracle` may take part as a reference and is marked as such.
3. The report says whether the order from one-sided missions also holds here.
4. The viewer shows both swarms with their own colour, and the roster can switch sides.

## Non-goals

* No more than two sides, and no human player.
* No learning or self-play.
* No balance tuning of airframes.
