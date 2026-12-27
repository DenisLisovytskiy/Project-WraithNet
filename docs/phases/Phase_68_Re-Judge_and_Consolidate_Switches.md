# Phase 68 — Re-Judge & Consolidate the Switches

> **Status: PARTIAL (2026-12-27).** Decision rule in [doc 38](../38_Switch_Rejudge_Decision_Rule.md). Family sweep and allocator comparison in [report 39](../39_Switch_Rejudge_Report.md). Radio-true coordination wins on NIGHTMARE and is the one family the rule turns on; the default was not flipped because existing tests still assume the shared claim registry. CNP does not beat `greedy_nearest`. Dead switches were not deleted.

> **LLM implementation prompt:** Assume Phases 0–67 are complete. Read reports 26, 27, 28, 30 and 32 before starting. This phase is mostly measurement and deletion. Write the decision rule down before running the sweeps, and do not change it after seeing the results.

## Goal

One default swarm, made of the features that help. Everything that does not help is deleted.

## Why

* Phases 62–65 each added switches that default to off. No user gets their benefit, and every combination has to keep working.
* Their verdicts were reached on missions that often could not be won. "No measurable effect" may have meant "nothing could have helped".
* Report 26 found that the `BID_W_*` weights and `UTILITY_W_WEAPON` change no outcome.
* Five switches turned on together moved STANDARD from 80 to 83, CONTESTED from 6 to 7 and NIGHTMARE from 1 to 3 on the old rosters.

## Part A — rerun

Rerun the existing matrices `allocation_v1`, `radio_v1`, `threat_v1`, `multitask_v1`, `behaviour_v1` and `weights_v1` on the Phase 67 rosters, unchanged except for a new name (`_v2`). Then run one more matrix with all winners on, and that set with each winner removed in turn.

## Part B — decide

Per switch, using paired 95% intervals on the four presets:

| Result | Action |
|---|---|
| Solve rate up or jets lost down on at least one preset, neither worse on any | Turn on by default, remove the switch |
| No measurable difference | Delete the feature, unless a later phase needs it (see below) |
| Better on one preset, worse on another | Keep the switch, default off, and write down why |
| Worse | Delete |

Two exceptions:

* `THREAT_MEMORY`, `ROUTE_EXPOSURE` and `ROUTE_PLANNING` keep their switch until Phase 71 has been measured. They are built for threats that change, and today's threats do not.
* Radio-true coordination (Phase 62) is about honesty as well as results: the README says there is no central commander. If it is neutral on outcome, turn it on and report the message cost.

## Part C — clean up

1. Remove dead weights, switches, code paths and their tests.
2. Regenerate the golden summaries once, in a commit of their own.
3. Update the README, including the default behaviour and the comparison with `greedy_nearest`.

## Tests

* The full suite passes with the new defaults.
* `config.py` has no switch that is not read anywhere.

## Acceptance criteria

1. Every Phase 62–65 switch has a line in the report: result, interval, decision.
2. At most five behaviour switches remain in `config.py`.
3. The new default is not worse than the old default on any preset.
4. The report answers two questions on the new rosters: does CNP beat `greedy_nearest`, and how far is it from `central_fog`? If that last gap is large, CBBA comes back as a candidate phase.

## Non-goals

* No new coordination features.
* No tuning of weights beyond the existing `weights` matrix.
