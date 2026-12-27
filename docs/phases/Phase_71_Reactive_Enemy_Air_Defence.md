# Phase 71 — Reactive Enemy Air Defence

> **Status: PARTIAL (2026-12-27).** Emission control, shoot-and-move and the warning network are behind `reactive_sam`, default off. Design in [doc 42](../42_Reactive_Enemy_Air_Defence_Design.md). Sweep in [report 43](../43_Reactive_Air_Defence_Report.md): CONTESTED emission 41 → 27 solved; all three together leave NIGHTMARE at 26 against a baseline of 21, so the mission is not harder on every preset. `THREAT_MEMORY` is worse on CONTESTED jets lost; the other two switches show no measurable difference. None is turned on, and none is deleted.

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Write a short design document first, using the next free number in `docs/`, and get it reviewed before coding. Read `_register_sam_launches` in `wraithnet/world.py` and the threat-memory code from Phase 63. Each behaviour has its own scenario-level setting, default off, so existing scenarios do not change.

## Goal

SAM sites react to the swarm: they switch radars off, move, and warn each other.

## Why

* Today each SAM fires at the nearest jet in range whenever its cooldown is over. It never hides, moves or cooperates.
* Threat memory, route exposure and route planning (Phases 63 and 65) showed little or no effect. They are meant for a threat picture that changes, and today's never does.
* Doc 23 §7 postponed reactive enemies because they would have hidden the swarm's own stalls. After Phases 66–68 those problems are measured separately.
* An AGM-88 needs an emitting radar, so an enemy that switches off creates a real decision: wait, use another weapon, or keep it silent while others pass.

## Part A — emission control

A SAM site has the states `EMITTING` and `SILENT`. It goes silent when an anti-radar missile is inbound, or for part of the time as an ambush. A silent site cannot launch, cannot be hit by an AGM-88, and is not detected through its emissions. Going silent while an AGM-88 is in flight lowers that missile's chance to hit; it does not make it miss for certain.

## Part B — shoot and move

A mobile launcher packs up after a set number of launches, drives to another valid position within a set distance, and sets up again. It cannot fire while moving. Reuse the tank movement and terrain checks.

## Part C — warning network

Sites within radio range share detected jets, so a silent site can switch on just as a jet comes into range. Two sites do not fire at the same jet when another is available. Jamming breaks the link, which gives the jammer a measurable purpose: report 26 found none.

## Part D — the swarm's side

Only what is needed to cope:

1. A known threat that has gone silent stays in threat memory with falling confidence. It is not deleted.
2. A target that moved is searched for again near its last known position.
3. A jet holding an AGM-88 for a silent radar waits for a limited time, then releases the contract.

## Tests

* An AGM-88 launched at a site that stays on hits more often than at one that goes silent.
* A site that moved is not at its old position, never fires while moving, and always ends on valid terrain.
* With the link jammed, a silent site is not warned.
* With all settings off, golden summaries are unchanged.
* Same seed, same run: enemy decisions use the seeded generator.

## Acceptance criteria

1. The design document exists and says what information each enemy decision uses. Enemies never read the swarm's internal state.
2. A sweep per behaviour and with all three on, reporting solve rate and jets lost. The mission should get harder.
3. In the reactive cells, `THREAT_MEMORY`, `ROUTE_EXPOSURE` and `ROUTE_PLANNING` are measured again. Phase 68 left them undecided for this reason: turn them on or delete them.
4. No increase in runs that end at the tick cap because the swarm waits for a silent radar.

## Non-goals

* No learning enemy, no enemy negotiation protocol.
* No decoy emitters and no enemy aircraft (Phase 72).
