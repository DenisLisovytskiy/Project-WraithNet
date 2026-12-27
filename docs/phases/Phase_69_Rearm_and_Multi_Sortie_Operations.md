# Phase 69 — Rearm & Multi-Sortie Operations

> **Status: DONE (2026-12-27).** Optional `base_supplies`, turnaround, reload from stock. Sweep in [report 40](../40_Rearm_and_Multi_Sortie_Report.md): CONTESTED 39 → 70, NIGHTMARE 21 → 58 with supplies on. Fuel capacities 180 / 540 / 720 so BINGO binds.

> **LLM implementation prompt:** Assume Phases 0–68 are complete. Read `docs/33_Failure_Analysis_and_Phases_66_75_Roadmap.md` §3, `_try_recover_jet` and `_remove_jet` in `wraithnet/world.py`, and `winchester()` / `begin_rtb` in `wraithnet/agents.py` before coding. Everything here is opt-in per scenario. A scenario without base supplies must behave exactly as before.

## Goal

A jet that lands can refuel, rearm and fly again, so a mission is a campaign of sorties instead of one pass.

## Why

* `_try_recover_jet` removes a landing jet from play for good. A swarm that runs out of the right weapon has lost, even with every jet safe at base.
* In failed runs, every recorded return to base was WINCHESTER. Rearming addresses exactly that case.
* Fuel never binds: the median jet finishes with about 96% of its fuel. The BINGO logic, the fuel gate on bids and the airframe differences have no effect on results today.

## Part A — the base

1. Add optional `base_supplies` to the scenario schema: weapon counts, `turnaround_ticks`, and the number of jets that can be serviced at once. Absent means today's behaviour.
2. A landed jet gets the state `TURNAROUND` instead of being removed. It cannot bid, be targeted, or relay radio messages.
3. After `turnaround_ticks` it takes off with full fuel and a new payload drawn from the base stock.
4. Keep the invariant that `all_jet_ids()` equals `_initial_jet_ids`. A jet in turnaround is alive, not an outcome.
5. The mission ends as unsolved when no jet is airborne, none is in turnaround, and the stock holds nothing usable against the remaining targets.

## Part B — choosing the reload

The landing jet knows which targets were alive when it last heard from the swarm. It loads for those using the Phase 67 packing rules, limited by the stock. Two jets in turnaround must not both load for the same single target: the second sees what the first has taken.

Reset the per-jet `_undeliverable` marks on takeoff, because a new payload can change what is deliverable.

## Part C — make fuel matter

1. Measure ticks flown per sortie on the Phase 67 rosters.
2. Set fuel capacity so that a long CONTESTED or NIGHTMARE sortie can reach BINGO. Keep the ratios between airframes.
3. A jet compares going home now with staying for one more target, using the existing bid utility. Add no new planner.

Part C changes every scenario, so it lands separately from A and B with its own sweep.

## Part D — display

The roster shows `TURNAROUND` with the ticks remaining. The debrief shows sorties per jet and stock used.

## Tests

* A jet lands empty, rearms and later destroys a target.
* With one service slot and two landed jets, the second waits.
* An empty stock ends the mission instead of running to the tick cap.
* A scenario without `base_supplies` matches its golden summary.
* A jet in turnaround receives no radio messages and wins no contract.

## Acceptance criteria

1. Existing scenarios are unchanged with Parts A and B merged.
2. Sweep, base supplies on vs off with the same starting rosters: `NO_USABLE_WEAPON` failures fall on CONTESTED and NIGHTMARE. Report ticks to solve as well, because it is expected to rise.
3. After Part C, some jets return on BINGO on CONTESTED and NIGHTMARE, and no jet runs out of fuel in the air because of the change.
4. No new runs that end at the tick cap.

## Non-goals

* No tankers or aerial refuelling, no runway damage, no attacks on the base.
* No pilot fatigue or maintenance model.
