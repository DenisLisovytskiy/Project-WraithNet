# Phase 66 — Honest Feasibility & Failure Ledger

> **Status: DONE (2026-12-27).** Shared overflight floor, `RELEASE_CEILING`, enemy-tank air budget, real weapon damage in the flow, generator v5 roster repair, and `failure_cause` on the run record. Seeds 0–99 on four presets all generated and passed the ceiling-aware check. Sweep in [report 36](../36_Honest_Feasibility_Report.md): STANDARD 81, CONTESTED 8, NIGHTMARE 5 solved of 100; every unsolved run has a cause; `TICK_CAP` is 0. The default golden summary is unchanged.

> **LLM implementation prompt:** Assume Phases 0–65 are complete. Read `docs/33_Failure_Analysis_and_Phases_66_75_Roadmap.md` §1 and `analyze_feasibility` in `wraithnet/scenario_feasibility.py` before coding. Part A changes which scenarios the generator accepts, so it needs a `GENERATOR_VERSION` bump. Part B only adds fields to the run record and must not change any mission result.

## Goal

A mission that passes the feasibility check can be won with the ammunition it supplies, and every failed run says why it failed.

## Why

* 45 of 100 CONTESTED and 45 of 100 NIGHTMARE missions pass today's check but cannot be won: their targets sit above the release ceiling of the bombs meant for them. The swarm solved none of those 90.
* `experiment.py` reports SOLVED or not. Finding out why 94 CONTESTED runs failed took a separate script, and report 26 had to leave the cause open.

## Part A — count the release ceiling

1. Move the calculation inside `World._min_overflight_altitude` into a function that needs only terrain, obstacles, altitude rules and airframe. The world and the feasibility check both call it. Do not write a second version.
2. In `_build_weapon_units`, a weapon with a `max_release_altitude` is eligible for a target only if the jet's lowest overflight altitude there is at or under that ceiling. `weapons_release.py` already has this comparison; reuse it.
3. Report the new failure under its own issue code (for example `RELEASE_CEILING`), naming the targets, so the editor can show it.
4. Enemy tanks: when friendly tanks exist, the check leaves enemy tanks out of the air budget, yet jets fired 110 AGM-65s at them on CONTESTED and 306 on NIGHTMARE. Choose one rule and use it in both places: either budget for them, or have jets leave them to the friendly tanks. Default: budget for them.
5. `_max_flow_covers_hp` gives every weapon unit a source capacity of 1, so a weapon that does 2 or 3 damage counts as 1. Fix the capacity, and keep the rule that one round counts toward at most one target. A plain flow can split a damage-3 round across targets, so either prevent that or document it as a known approximation.

## Part B — failure ledger

Add `failure_cause` to the record from `metrics.build_run_record`, set only when the mission is not solved. The first match wins:

| Cause | Meaning |
|---|---|
| `NOT_FOUND` | a required target was never identified |
| `NO_USABLE_WEAPON` | a target is alive and no surviving or returned jet has a weapon that can hurt it |
| `UNREACHABLE_RELEASE` | weapons are left, but none can be released at that target |
| `INTERCEPTED` | the last weapons able to hurt the target were shot down |
| `JETS_LOST` | the weapons needed were on destroyed jets |
| `LEFT_WITH_WEAPONS` | usable weapons came home while the target lived |
| `TICK_CAP` | none of the above and the cap was reached |

Also store the surviving targets by type. `experiment.py` adds a cause table to `table.md`.

Read the state once after the run. Do not call `effective_known_targets()` every tick; that is slow enough to stall a sweep.

## Tests

* A bunker on high ground with only JDAMs fails with the new code; adding a weapon without a ceiling makes it pass.
* The feasibility check and the world give the same overflight altitude for the same jet and point.
* One hand-built finished world per failure cause.
* A solved run has no `failure_cause`.

## Acceptance criteria

1. Over seeds 0–99 on all four presets, no accepted scenario fails the ceiling-aware flow.
2. Generation still succeeds for all 400 of those seeds. If the generator now rejects too often, it repairs the roster instead of giving up.
3. Every unsolved run in the sweep has a cause, and `TICK_CAP` is under 5% of them.
4. Part B alone leaves the golden summaries unchanged.
5. The new baseline table is recorded in a short report, next to the old one.

## Non-goals

* No change to what the swarm decides, except the enemy-tank rule if that option is chosen.
* No probability model for hits and interceptions. Phase 67 covers that with the reserve factor.
* The presets' reserve factors stay as they are here.
