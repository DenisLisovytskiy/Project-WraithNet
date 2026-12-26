# Phase 77 — Uncertain Briefing & Search

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `docs/34_Uncertainty_Trust_and_Opponents_Roadmap_Phases_76_84.md` §1, then `_briefed_subjects` in `wraithnet/world.py`, and `Seek` and `Loiter` in `wraithnet/behaviours.py`. An exact briefing stays the default, and with it nothing may change. Phases 78–80 depend on this phase.

## Goal

The briefing says roughly where targets are, and the swarm searches for them together.

## Why

* Each jet is given the current position of every required target on every tick, including moving ships.
* Because of that, sensor range and radio range hardly affect the solve rate, so any feature about sensing or communication is likely to measure as useless.
* With an uncertain briefing the swarm has no plan: it flies to the briefed point and holds there. With an error of 25 units and a sensor range of 15, the median CONTESTED run reached the 1000-tick cap.

## Part A — the briefing

1. Add `briefing_error` to the scenario: 0 (default) means exact. Above 0, each subject gets one offset drawn from the scenario seed, inside a circle of that radius.
2. The briefing is fixed at mission start. A moving target's briefed position does not follow it.
3. A subject can be left out of the position briefing. The jets then know that it exists, but not where.
4. The jets are told the size of the error, so they know how large an area to search.

## Part B — searching together

Behind the switch `COOPERATIVE_SEARCH`, default off:

1. Each jet keeps a coarse grid of when each cell was last seen, by itself or by others. A cell counts as seen only with terrain line of sight.
2. Jets share newly seen cells by radio, a few times per ten ticks at most.
3. An untasked jet picks the cell with the best value: likelihood of holding a missing subject, divided by distance, lowered when another jet has announced that it is going there.
4. When the whole search area has been seen without a result, the area grows. A moving target can enter a cell that was already searched, so old sightings lose value over time.
5. Searching stops when every subject is found or bingo fuel is reached.

This is a greedy rule on purpose. Do not build an optimal search planner.

## Part C — display

The viewer can show the search grid and the briefed circle next to the true position.

## Tests

* With `briefing_error` 0 and the switch off, golden summaries are unchanged.
* Same seed, same offsets.
* Two jets in radio contact do not search the same cell at the same time; without contact they may.
* A target behind a ridge is not marked as found from the wrong side.
* A target outside the briefed circle is found eventually.

## Acceptance criteria

1. Sweep over error 0, 25 and 50 and sensor range 65, 30 and 15, search on vs off, on the Phase 67 rosters.
2. With an error of 25 or more and a sensor range of 30 or less, search on lowers the median ticks to solve, or raises the solve rate, with an interval clear of zero.
3. The experiment from doc 34 §1.1 is repeated with an error of 25. The report says whether radio range now matters. If it does not, Phase 79 must be reconsidered before it is built.
4. Choose a default error per preset for later phases and write down why.

## Non-goals

* No false briefings (Phase 81) and no lying jets (Phase 82).
* No probability filter such as a particle filter.
