# Phase 84 — Weak-Spot Finder

> **LLM implementation prompt:** Assume Phase 66 is complete. This phase needs none of 67–83 and gets more useful the earlier it is built. Read `wraithnet/experiment.py` and `GenerationParameters` in `wraithnet/generation_schemas.py`. Use the existing runner and the standard library; do not add an optimisation library.

## Goal

A command that searches for missions the swarm should win but does not, reduces each to a small example, and saves it.

## Why

* Every sweep uses the four presets. Weaknesses between or outside them are never seen.
* The problems found so far (jets circling forever, bombs that cannot be released, a jet stuck behind a ship) were found by hand, often long after they were introduced.
* A small failing example is the best starting point for a fix and becomes a regression test.

## Part A — what counts as a weak spot

A mission is interesting when it passes the Phase 66 feasibility check and one of these holds:

1. the default swarm fails and another allocator solves it (the strongest signal, because it proves that the mission can be won);
2. it ends at the tick cap;
3. it loses more than half of the jets while another allocator loses none;
4. it raises an exception or breaks an invariant from the shared test helper.

Rank in the order 4, 1, 2, 3.

## Part B — search

`python -m wraithnet.weakspots --budget 2000 --seed 0`

1. Start with random parameters inside the legal ranges of `GenerationParameters`, not only around the presets.
2. Spend half of the budget on random missions and half on small changes to the most interesting ones so far.
3. Run in parallel with the existing worker code. The same seed and budget give the same result, whatever the number of workers.
4. Group the results by failure cause and main parameters, so that one weakness found fifty times is reported once.

## Part C — make it small

For the best example of each group, remove one thing at a time (a target, a threat, a jet, a jammer, a terrain feature) and keep the change if the mission still fails in the same way and is still feasible. Stop when nothing more can be removed or the limit is reached.

Removing jets or weapons can make a mission impossible, so run the feasibility check at every step.

## Part D — output

* `results/weakspots/<date>/report.md`: the groups, how often each occurred, the failure cause, and the command to replay it.
* A scenario file for each group that opens in the editor and the viewer.
* A documented way to copy one into `tests/regressions/`, where a single test runs every file and checks that it is solved. A file for a weakness that is not fixed yet is marked as an expected failure.

## Tests

* With a deliberately broken swarm (for example, jets that never attack SAM sites), the tool finds the weakness within a small budget, and the reduced example contains a SAM site.
* A reduced example fails with the same cause as the original.
* An infeasible mission is never reported.
* One worker and four workers give the same report.

## Acceptance criteria

1. A run with a budget of 2000 completes, and its report is reviewed by hand. The phase report says how many groups were real problems.
2. At least three real weaknesses are saved as scenario files, each with a one-line description.
3. Reduced examples have at most half the entities of the original in the median.
4. Optional: a nightly run with a small budget, uploading its report without failing the build.

## Non-goals

* It does not fix anything, and it does not tune weights.
* No search over agent settings. That is what the matrices are for.
