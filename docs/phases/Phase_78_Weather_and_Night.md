# Phase 78 — Weather & Night

> **LLM implementation prompt:** Assume Phases 0–68 and 77 are complete. Read `target_infos` and `has_combat_los` in `wraithnet/world.py` and the weapon guidance types in `wraithnet/config.py`. Clear daylight is the default and must change nothing.

## Goal

Visibility differs by place and time, and the swarm takes that into account when it decides who does what.

## Why

* Every jet sees every kind of target at exactly 65 units, day or night. All jets are equally good at looking.
* Conditions that differ across the map make bids differ for a reason other than distance.
* It is easy to see in the 3D viewer.

## Part A — one visibility function

1. Replace the direct uses of `config.SENSOR_RADIUS` in the world with one function: observer, target and conditions in, detection range out. With default conditions it returns 65.
2. Two sensor types: optical and radar. Night and cloud shorten optical range; heavy rain shortens radar range a little. A jet uses whichever reaches further.
3. Use the existing `SensorSignature`: hotter targets stand out at night, and a larger radar cross-section is seen from further away.
4. The generator and the feasibility check read `SENSOR_RADIUS` too. They must use the worst conditions of the scenario, or their guarantees no longer hold.

## Part B — conditions

* **Time of day:** day, dusk or night, fixed for the mission.
* **Weather cells:** circles with a type (cloud, rain, fog), a radius and a constant drift. Fog affects only low altitudes.
* **Weapons:** the catalogue has three guidance types. Cloud or fog between the launcher and the target shortens the range of `INFRARED` seekers, on both sides. `RADAR` weapons are not affected. A weapon with guidance `NONE` needs the target in sensor range at release. Do not add new guidance types.

## Part C — the swarm's side

1. A bid is lower when the conditions at the target make the offered weapon hard to use.
2. A jet that cannot release because of cloud may descend below it if altitude rules allow, wait for a limited time when the cell is about to drift away, or release the contract.
3. Jets know the weather only inside their own sensor range and from radio reports.

## Part D — display

Night lighting, cloud and rain in the 3D viewer. The editor can place weather cells. Keep it cheap: no volumetric clouds.

## Tests

* Default conditions give unchanged golden summaries.
* The same target is detected at a shorter range at night; a hot target loses less.
* A blocked weapon is not released, and the jet neither stalls nor circles forever.
* A drifting cell uncovers a target on the expected tick.

## Acceptance criteria

1. Sweep over clear, night, storm, and night plus storm, with solve rate, ticks and jets lost.
2. At least one condition changes solve rate or ticks, with an interval clear of zero. If none does, say so and do not ship Part C.
3. No new failures with the cause `TICK_CAP`.
4. Ticks per second drop by no more than 5% in clear conditions.

## Non-goals

* No wind effects on flight or bombs. No icing, turbulence or lightning.
* No weather forecast.
