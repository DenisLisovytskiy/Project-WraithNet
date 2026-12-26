# Phase 86 — Battle Damage

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `_apply_platform_damage` in `wraithnet/world.py` and `can_deliver` and the bidding code in `wraithnet/agents.py`. Keep the model small: four systems, two states each.

## Goal

A hit that does not destroy a jet can disable part of it, and the swarm gives the jet work it can still do.

## Why

* 10–21% of jets survive a hit. Today only `hp` changes, so a jet with one hit point left works like a new one.
* A swarm should cope with members that are partly broken, not only with members that are gone. Reassigning work in that case is a natural strength of an auction.

## Part A — damage

Scenario setting `battle_damage`, default off. When a jet loses hit points and survives, a seeded roll may disable one working system. The chance rises with the share of hit points lost.

| System | Effect when disabled |
|---|---|
| Sensors | detection range halved |
| Engine | lower maximum speed and climb |
| Weapons | one weapon type cannot be released |
| Radio | sends nothing, still receives |

Total loss of control is already covered by `hp` reaching zero. Damage is not repaired in the air. If Phase 69 is done, it is repaired during turnaround, which then takes longer.

## Part B — the swarm's side

1. A jet knows its own damage and bids accordingly: a disabled weapon is not offered, and flight times and fuel use the lower speed.
2. If a jet can no longer deliver on its contract, it reports that and releases it. With a broken radio it cannot, so its manager must notice through missed heartbeats.
3. A damaged jet goes home when nothing it can still do is open. Below a set share of hit points it goes home anyway, unless it is already on its run-in.
4. With Phase 79 or 80 done, a jet without weapons can offer to relay or search.

## Part C — display

The roster shows disabled systems. The 3D model trails smoke. The debrief lists what was damaged and when.

## Tests

* A disabled weapon is never offered and never released.
* A slower jet gets a later arrival time in its bid.
* A contractor whose weapon is disabled releases the contract, and another jet takes it.
* A jet with a broken radio is replaced after missed heartbeats.
* Same seed, same damage. With the setting off, golden summaries are unchanged.

## Acceptance criteria

1. Sweep on CONTESTED and NIGHTMARE: no damage effects, damage effects without Part B, and with Part B.
2. Part B recovers part of the lost solve rate, with an interval clear of zero. If damage hardly changes the solve rate at all, say so and keep Part B small.
3. No contract stays with a jet that cannot fulfil it for longer than the heartbeat limit.

## Non-goals

* No damage to single parts, no fire or fuel leaks, no pilot.
* No system damage for enemy units.
