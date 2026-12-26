# Phase 82 — Faulty & Hacked Jets

> **LLM implementation prompt:** Assume Phases 0–68 are complete; Phase 77 makes false information matter more and should be done first if possible. Read `handle_message`, `_on_claim` and `_on_report` in `wraithnet/agents.py`. Do Part A completely, including its sweep, before designing any defence. The defence should answer measured damage, not imagined damage.

## Goal

Measure how much damage one broken or hostile member can do to the swarm, and limit it without a central authority.

## Why

* The project's central claim is that there is no single point of failure. It has been tested against lost jets and lost messages, never against a member that sends wrong ones.
* Every message is believed. A newer `DATALINK_CONTACT` replaces what a jet knew, whoever sent it. A jet that wins a contract is assumed to try to fulfil it.
* This is a well-known question in multi-agent research, and an unusual one for a simulation of this kind.

## Part A — faults and their damage

A scenario can give a jet one fault, starting at a chosen tick:

| Fault | Behaviour |
|---|---|
| `SILENT` | receives but never sends |
| `BAD_SENSOR` | reports contacts at a wrong position |
| `STUCK_WEAPON` | believes it released, but nothing left the jet |
| `FALSE_CONTACTS` | invents targets and threats |
| `CONTRACT_HOG` | outbids everybody and never delivers |
| `FALSE_CLAIMS` | claims targets so that nobody else opens them |
| `FALSE_DONE` | reports targets as destroyed, or the mission as complete |

The first three are failures, the last four hostile. A hostile jet follows the message schema, so its messages look valid. It cannot forge another jet's sender id.

Run the sweep: each fault, with 1 and 2 affected jets, on STANDARD and CONTESTED. The result is a table of damage per fault, compared with simply losing that jet at the same tick.

## Part B — defence

Behind the switch `PEER_TRUST`, default off, and only for faults that did more damage than losing the jet:

1. Each jet keeps its own trust value for every other jet. There is no shared list and no vote.
2. Trust falls on evidence the jet has itself: a reported target is not there, a contract was not delivered, a target reported dead is alive. It recovers slowly.
3. A manager weights bids by trust. Low trust means that a jet wins only when nobody else can do the task.
4. A contact from a low-trust source needs a second source before it overrides an own observation.
5. A target reported dead by one low-trust jet stays open until someone else has seen it.
6. An honest jet with bad luck must not be shut out for good. Missing with a weapon is not a fault.

## Part C — display

The inspector (Phase 74) or the roster shows which jets are distrusted and by whom. The debrief lists faults next to the tick when the swarm noticed.

## Tests

* One test per fault: it does what the table says, and nothing before its start tick.
* A contract hog loses its bids after repeated failures.
* An honest jet that misses three times still wins contracts.
* Two jets can hold different opinions of a third.
* Without faults and with the switch off, golden summaries are unchanged.

## Acceptance criteria

1. The damage table is in a report. Faults that do no harm are listed as such.
2. With `PEER_TRUST` on, at least half of the solve-rate loss from the worst fault is recovered, with an interval clear of zero.
3. **Cost of distrust:** without any fault, `PEER_TRUST` on is not worse on any preset.
4. No single faulty jet can keep a mission running to the tick cap.

## Non-goals

* No cryptography, message signing or network security. This is about behaviour.
* No Byzantine agreement protocol, and no coordinated group of hostile jets.
