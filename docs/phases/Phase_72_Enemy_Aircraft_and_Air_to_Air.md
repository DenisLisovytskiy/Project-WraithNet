# Phase 72 — Enemy Aircraft & Air-to-Air

> **LLM implementation prompt:** Assume Phases 0–71 are complete. This is the largest phase since combined arms. Part A is a design document, using the next free number in `docs/`, and it must be reviewed before any code. Land Parts B, C and D as separate pull requests. A scenario without enemy aircraft must behave exactly as before.

## Goal

Enemy fighters exist, can be detected, and can be fought with the air-to-air missiles already in the weapon catalogue.

## Why

* `AIRCRAFT` is already a target class, and the AIM-9X, AMRAAM and gun pod may legally hit it. Nothing uses this: there is no enemy aircraft, and the two missiles suit no ground target.
* A mission with moving, armed opponents tests decentralised coordination harder than fixed sites do.
* Escort and patrol (Phase 73) need an opponent.

## Part A — design document

It must settle:

1. **Representation.** Does an enemy jet reuse `JetAgent` with a faction, or get its own class? Prefer reuse: the flight model, fuel, countermeasures and missile code already work. List every place that assumes a jet is friendly.
2. **Enemy behaviour.** A small state machine: patrol, intercept, engage, disengage, return. No contract net for the enemy.
3. **Detection.** Radar range by aspect or airframe, terrain line of sight, and what the swarm shares over the radio.
4. **Engagement rules.** Launch range, seeker limits and evasion, reusing the Phase 38–40 missile and countermeasure code.
5. **Mission end.** Whether enemy aircraft are required targets or only a threat. Default: only a threat.

## Part B — enemy aircraft in the world

Schema, spawning, movement and detection. They fly patrols but nobody shoots yet. The trace and both viewers show them with their faction colour, and the editor can place them.

## Part C — combat

1. Enemy fighters engage jets in range.
2. Friendly jets with air-to-air missiles defend themselves. This is a local decision, not a contract.
3. An enemy aircraft known to the swarm counts as a threat in bids and routes.

## Part D — generator

Add an enemy fighter count to the generation parameters: 0 for TRAINING and STANDARD, more for CONTESTED and NIGHTMARE behind an explicit option. The packer must add air-to-air missiles without taking slots needed for required targets, and feasibility must account for that. Bump `GENERATOR_VERSION`.

## Tests

* An enemy fighter behind terrain is not detected.
* A jet with an AMRAAM engages an incoming fighter; a jet without one evades.
* No friendly jet is ever targeted by a friendly missile.
* An enemy fighter that runs low on fuel or weapons leaves.
* Seeded runs are repeatable.
* Golden summaries of existing scenarios are unchanged.

## Acceptance criteria

1. The design document was reviewed before Part B started.
2. Sweep with 0, 2 and 4 enemy fighters: solve rate, jets lost, air-to-air missiles fired and hit.
3. Losses to fighters appear as their own cause in the debrief and in the Phase 66 ledger.
4. Ticks per second drop by no more than 15% with 4 enemy fighters on the Phase 60 benchmark.

## Non-goals

* No detailed dogfight model. The simulation stays at one decision per tick.
* No enemy bombers, helicopters or drones.
* No escort or patrol roles. That is Phase 73.
