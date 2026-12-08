# Design Document: Task Allocation Beyond the Single Contract

> This document is the source of truth for [Phase 64](phases/Phase_64_Multi_Task_Commitment_Decommitment_and_Precedence.md). The phase doc names it `27_…`; numbers 27 and 28 are taken by reports, so it is 29. It extends the contract net of [doc 20](20_Risk_Aware_CNP_Negotiation_Design_Document.md) and builds on the radio contract lifecycle ([report 27](27_Radio_Coordination_Report.md)) and the shared threat picture ([report 28](28_Threat_Picture_Report.md)). Every part is a switch in `config.py`, off by default; with all of them off the swarm is the Phase 63 swarm.

## 0. Problem

A jet holds one commitment (`committed_target_id`, `committed_payload`, `committed_weapon_type`) and one role.

* It plans one strike at a time. After a win it flies, goes `IDLE`, and bids again from wherever it ended. A bid is priced as if its task started at the jet's current position, which is false for every task after the first.
* A commitment cannot be given back. `_maybe_bid` returns unless the jet is `IDLE`, so a jet two minutes from a low-value bunker ignores the SAM that has begun killing its wingmen.
* Nothing orders targets. The brief says which are required; nothing says that the SAM covering a bunker should die first.
* A manager cannot bid. With radio latency the auction takes several ticks, and the jet is out of play for all of them.

## 1. Commitment state (Part A)

The commitment is an ordered list. The head stays in the three `committed_*` fields, so `decide_intent` and the rest of `agents.py` read it as before; the commitments behind it are in `_tail`, a list of `Commitment` records (target, rounds, weapon, manager, contract, start tick, stock, handovers). `_commitments()` returns head then tail.

* `decide_intent` flies the head. When the head ends (target dead, rounds spent, unreachable, released, no progress), `_advance()` loads the first record of the tail and the jet stays `CONTRACTOR`; with an empty tail the jet goes `IDLE`. With the switch off the tail is always empty and nothing changes.
* The tail is capped by `MAX_COMMITMENTS_PER_JET` (3), head included.
* **Rounds.** Offers are priced on the payload less the rounds held anywhere in the queue (`_bid_view`). This is the Phase 45 Part F rule, now across a list.
* **Lifecycle.** A `HEARTBEAT` goes out for every commitment, not only the head, or the manager of a queued task would declare the contractor lost. A `REPORT` goes out when a queued task is dropped. On RTB every queued task is reported `ABORTED`.
* **Fuel.** A bid is refused when the whole tour (current position, every queued target in order, home) no longer fits the fuel with the RTB safety margin. Each tick the last queued task is handed back (`REPORT ABORTED`, reason `FUEL`) while the tour does not fit.
* The world, the broker and the observation do not change. `Message` gains `handovers` (on `ACCEPT`) and `covered_by` (on `BID`), both defaulted.

## 2. Bids priced by insertion (Part B)

A contractor may bid while it has room in the queue, uncommitted suitable rounds and fuel. This is the sequential single-item auction with a cheapest-insertion heuristic; no new message type.

For a new target the bidder finds the slot behind the head that adds the least flown distance to *position → queued targets → home* (`tour.best_insertion`). The head is not displaced, because it is being flown.

* `distance_score` is the extra distance of that slot, not the distance from the current position.
* Route exposure (Phase 63 Part A2) is sampled along the changed path: from the stop before the slot to the release gate, then on to the stop after it (or home).
* The cost of an insertion can be less than the distance to the target, when the target lies near the route; the bid is then *higher*. The marginal cost is lower; the utility, which falls with cost, rises.
* On acceptance the jet inserts the commitment at the best slot again, since the queue may have moved since the bid.

Not built: bundle bidding and consensus (CBBA). Doc 23 §7 names it as the next step if the sweep shows insertion bids leave value unclaimed.

## 3. Leveled decommitment (Part C)

A contractor may give back a held task when a CFP arrives that it clearly prefers. It needs `RADIO_CONTRACT_LIFECYCLE` (the manager learns by `REPORT ABORTED`) and `DECOMMITMENT`.

* **Trigger.** The CFP cannot be bid on as it stands (queue full, or no free rounds for it). For each held task the jet compares the best utility of the CFP with the rounds that task would free, against the held task's own utility from the jet's current position. The pair with the largest gain is taken if the gain exceeds `DECOMMIT_MARGIN`.
* **Mechanism.** `REPORT ABORTED` with reason `DECOMMIT` goes to the manager, which re-auctions through the Phase 62 path (`_contractor_lost`). The jet bids on the new CFP in the same step. For `DECOMMIT_PENALTY_TICKS` afterwards every bid it makes is lower by `DECOMMIT_PENALTY`, and it will not bid on the task it dropped for `DECOMMIT_COOLDOWN_TICKS`.
* **Guards.** None inside the run-in (distance within the weapon's range plus `DECOMMIT_RUN_IN_TICKS` ticks of flight). At most one per jet per `DECOMMIT_COOLDOWN_TICKS`. Only a task whose manager is another jet. **A task handed back `DECOMMIT_MAX_HANDOVERS` = 2 times is never handed back again.** The manager counts the hand-backs per target and sends the count on `ACCEPT`, so the next holder knows.
* **Measure.** Decommits per mission are the `decommit` events, counted in the summary's `radio_events`. A task changing hands more than twice is impossible by the guard and is tested.

Reduced: the phase doc also lists a fuel or exposure threshold and a defensive abort as triggers. Fuel is the tour check of §1. Exposure and defensive abort are not built; the reduction is stated in report 30.

## 4. Precedence between targets (Part D)

Target T is *covered by* a known threat S when T lies inside S's engagement envelope and S is another live SAM site or corvette (`threat_picture.site_contacts` over the jet's known targets, plus its threat memory).

* The scan order gains a first term: uncovered targets before covered ones, then the Phase 63 order.
* A BID on a covered target lists the covering threat ids (`covered_by`) and the audit event repeats them.
* **Soft rule.** A jet does not open a covered target while some covering threat is unclaimed, for at most `PRECEDENCE_DEFER_TICKS` since it first heard of the target. It opens at once if a covering threat is already claimed, or if it holds a weapon suitable for the target whose release gate (half range) is outside every pending envelope. The Phase 63 exposure term prices any other covered strike. The first deferral per target is logged (`precedence_defer`).

Reduced: the phase doc also has the manager prefer an award set in which the covering threat has an earlier time on target. The manager does not compare award sets; it defers the opening instead.

## 5. Manager is not a role (Part E)

With `MANAGER_NOT_A_ROLE` the flying role is never `MANAGER`. Whether a jet is running an auction is `managed_target_id is not None`; the per-contract record is `managed_contracts` as before.

* A jet in `IDLE` or `CONTRACTOR` with room (the latter only with Part A) may open an auction, and may bid while its auction runs.
* One open auction per jet at a time. Several concurrent auctions would need the manager fields (`managed_target_id`, `open_contract_id`, collected bids, round) to become a per-contract record; that is left out.
* A manager may win its own auction only if it can still fly the award: when it has since taken another task, its standing self-bid is dropped before the award, so no award goes to a jet that cannot fly it.
* The bridge asks `may_negotiate()` instead of reading `role`.

## 6. Determinism

Nothing here reads the clock or an unordered container. Insertion ties go to the earlier slot; decommit candidates tie-break on target id; targets and contacts are sorted by id. The in-tick order of message delivery is covered by a test that shuffles it.

## 7. Testing

Pure: `best_insertion` and `tour_length`. Agent: tour against nearest-first from scratch; marginal cost of a second bid; rounds across the queue; decommit (higher-value CFP mid-transit, run-in guard, cooldown, penalty in the next bid, hand-over cap); precedence (SAM before the bunker, standoff exception, timeout); a manager that wins another contract in the same tick; heartbeats for queued tasks; fuel pruning; switches off reproduce the existing equivalence and golden fixtures.

Judged by the Phase 57 runner: `experiments/multitask_v1.json`, report 30.

## 8. Non-goals

No CBBA or bundle consensus, no central optimiser, no formation or escort behaviour (Phase 65).
