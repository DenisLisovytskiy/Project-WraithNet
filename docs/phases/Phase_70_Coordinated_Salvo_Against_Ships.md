# Phase 70 — Coordinated Salvo Against Ships

> **Status: DONE (2026-12-27).** Part A in [report 41](../41_Coordinated_Salvo_Report.md): simultaneous arrival does not beat spaced arrival, so salvo contracts were not built. NIGHTMARE seed 83 finishes before the tick cap.

> **LLM implementation prompt:** Assume Phases 0–68 are complete (69 is not required). Read `_try_ciws_intercept_missile` in `wraithnet/world.py`, the `AGM84` and `CIWS_GUN` entries in `wraithnet/config.py`, and `docs/32_Behaviour_Layer_Report.md` on seed 83. Do Part A first: if it shows that simultaneous arrival does not help, stop and write that down.

## Goal

Several jets time their anti-ship missiles to arrive together, so a corvette's gun cannot stop all of them.

## Why

* Corvettes shot down 16 of 26 AGM-84s on CONTESTED and 43 of 70 on NIGHTMARE.
* 32 corvettes on CONTESTED and 49 on NIGHTMARE were still alive in failed runs. Removing corvettes raised CONTESTED from 6 to 17 solved.
* The gun makes one interception attempt per cooldown and carries 40 rounds. Missiles arriving one at a time meet it fresh each time.
* This is a task that one jet often cannot do alone, which is what a contract net is supposed to be good at.

## Part A — measure the mechanism

A small script or test on one corvette: 1, 2, 3 and 4 AGM-84s, arriving on the same tick or spaced 1, 3 and 10 ticks apart, 200 seeds each. Record hits per missile. Continue only if simultaneous arrival clearly beats spaced arrival.

## Part B — salvo contracts

Behind the switch `SALVO_COORDINATION`, default off:

1. For a `SURFACE_VESSEL`, the manager asks for the number of missiles Part A says are needed, not only for the ship's hit points.
2. Bids for a salvo carry the earliest tick at which the bidder could have a missile on target.
3. The award names a common arrival tick: the latest of the chosen bidders' earliest ticks, plus a small margin.
4. Each contractor works out its launch tick from missile speed and distance, and holds outside the ship's weapon range until then.
5. If a contractor drops out, the others launch when the salvo is still large enough. Otherwise the contract is released and reannounced.
6. If the swarm does not have enough AGM-84s for a full salvo, it fires what it has together.

Reuse the holding behaviour from Phase 65 if Phase 68 kept it.

## Part C — the stuck jet

Diagnose report 32's stall: cell `all`, NIGHTMARE seed 83, a jet on `RUN-IN` behind a moving ship. If the cause still exists after Phase 68, fix it. The release gate should lead the ship's position instead of chasing it. Add the run as a regression test.

## Tests

* Three jets at different distances launch at different ticks and their missiles arrive within one tick of each other.
* Losing one of four contractors does not leave the other three waiting forever.
* One jet with one AGM-84 still attacks.
* A moving ship: missiles still arrive together within the margin.

## Acceptance criteria

1. Part A's table is in the report.
2. Sweep, switch on vs off: a smaller share of AGM-84s intercepted, and more corvettes sunk per AGM-84 fired.
3. Jets lost not higher. Solve rate reported for all presets and not lower on any.
4. Seed 83 finishes before the tick cap.

## Non-goals

* No salvos against SAM sites or bunkers. Consider them only if this works.
* No change to the ship's gun, missiles or movement.
