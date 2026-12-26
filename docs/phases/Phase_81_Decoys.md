# Phase 81 — Decoys

> **LLM implementation prompt:** Assume Phases 0–68 are complete; Phase 71 makes the results more interesting but is not required. Read `_register_sam_launches` in `wraithnet/world.py` and the identification code in `wraithnet/agents.py`. Parts A and B are independent and land separately, each behind its own switch or scenario setting, default off.

## Goal

Both sides can deceive: the swarm makes air defences shoot at nothing, and the enemy makes the swarm waste weapons on dummies.

## Why

* A SAM fires at the nearest jet in range whenever its cooldown is over. A cheap decoy flying in front should draw that shot.
* The binding limit in doc 33 is ammunition of the right type. Dummy targets attack exactly that limit, so the swarm has to decide when it is sure enough to shoot.

## Part A — air-launched decoys

1. A new store `DECOY` takes one weapon slot. After launch it flies a straight line at jet speed for a limited time and looks like a jet to enemy radar.
2. SAM sites, corvettes and guns can choose it as a target. A missile fired at a decoy is spent and starts the normal cooldown.
3. Each site has a chance to recognise the decoy, higher at short range. If Phase 71 is done, sites share what they recognised.
4. The swarm uses one when a contract's route is exposed to a known SAM. The jet launches it so that it enters the envelope a few ticks before the jet does.
5. The strike should follow within the site's cooldown. That needs timing between jets: reuse the arrival-tick mechanism from Phase 70 if it exists.

## Part B — enemy dummies

1. Scenarios can contain dummy radars, SAM sites and tanks. They look real at long range and never shoot.
2. Identification gets a confidence that rises with closeness and time in view, and with other jets' reports. A site that fires or emits is real.
3. A dummy is not a required target. Mission end never depends on destroying one.
4. The bid for an uncertain target is lowered by the chance that it is false. Scarce weapons (Phase 67) need higher confidence than common ones.
5. A manager may announce a closer look before a strike. If Phase 80 is done, that is a drone's job.

## Tests

* A SAM with a decoy closer than a jet fires at the decoy, and cannot fire at the jet until its cooldown ends.
* A recognised decoy is ignored.
* A jet that gets close to a dummy recognises it, tells the others, and nobody attacks it.
* A required target is still attacked when confidence stays low: caution must not block the mission.
* No decoys and no dummies: golden summaries unchanged.

## Acceptance criteria

1. Part A sweep on CONTESTED and NIGHTMARE: jets lost per mission falls, with an interval clear of zero. Compare with a cell where the slot holds an ordinary weapon, since that is the real price.
2. Part B sweep with 0, 3 and 6 dummies: weapons spent on dummies, solve rate and ticks, with confidence-based bidding on vs off.
3. With 0 dummies, confidence-based bidding does not lower the solve rate.

## Non-goals

* No towed decoys, chaff corridors or fake radio traffic. Lying inside the swarm is Phase 82.
* No dummy ships or aircraft.
