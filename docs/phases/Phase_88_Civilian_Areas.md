# Phase 88 — Civilian Areas

> **LLM implementation prompt:** Assume Phases 0–67 are complete. Read `docs/35_Realism_Scale_and_Usability_Roadmap_Phases_85_93.md` §1.2, the terrain types in `wraithnet/terrain.py` and the weapon catalogue in `wraithnet/config.py`. Part A only measures and must not change any mission.

## Goal

Missions have places the swarm must not hit, and it finds another weapon, another moment or another target.

## Why

* `CITY` cells block sight and slow ground units, but hitting a target beside one has no consequence.
* 9–14% of targets stand in or next to a city cell, and 36–73 of 100 missions contain at least one. The situation already exists in generated missions, so no new map content is needed.
* Today every constraint on a weapon is physical. A rule is a new kind of constraint, and one that can make the strongest weapon the wrong one.

## Part A — effect radius

1. Give each weapon a `blast_radius`. Weapons with a large warhead have a larger one.
2. When a weapon lands, count the city cells within that radius. A miss lands beside the target, at a seeded offset.
3. Record collateral hits in the run record and show them in the debrief.

## Part B — rules

A scenario can set one of these; the default is `NONE`:

| Rule | Meaning |
|---|---|
| `NONE` | as today |
| `MINIMISE` | each city cell hit costs points in the bid |
| `FORBID` | a weapon whose blast radius reaches a city cell may not be released |

No-strike zones can also be drawn in the editor, independent of cities. They always count as `FORBID`.

## Part C — the swarm's side

1. The release check refuses a forbidden release, in the same place that checks altitude and attitude.
2. Bids know it earlier: a jet that has only a forbidden weapon for a target does not bid.
3. For a moving target, the jet may wait until it has left the zone, for a limited time.
4. **Feasibility:** with `FORBID`, every required target must have an allowed weapon in the roster. The generator adds one or moves the target. Extend the ceiling check from Phase 66 instead of adding a second mechanism, and bump `GENERATOR_VERSION`.

## Tests

* A bomb beside a city is refused under `FORBID`, and a small missile is allowed.
* Under `MINIMISE` the small weapon wins the auction, but the bomb is used when nothing else is left.
* A tank driving out of a city is attacked after it has left.
* No generated `FORBID` mission has a required target without an allowed weapon.
* With `NONE`, golden summaries are unchanged.

## Acceptance criteria

1. Part A: a table of collateral hits per preset for the unchanged swarm.
2. Sweep of the three rules. Under `FORBID` collateral hits from weapons that hit their target are zero, and the solve rate is reported. Hits from misses are listed separately.
3. No new failures with the cause `TICK_CAP` because jets wait for a target that never leaves.

## Non-goals

* No civilian vehicles or people as units, and no casualty numbers.
* No legal or political model beyond the three rules.
