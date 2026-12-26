# Phase 74 — Auction Inspector & Run Comparison

> **LLM implementation prompt:** Assume Phases 0–65 are complete. This phase depends on none of 66–73, but needs the seek function from Phase 91 Part A. Read `NegotiationEvent` in `wraithnet/trace_schemas.py`, the negotiation code in `wraithnet/trace_builders.py`, and `viewer3d/hud.py`. It must not change simulation results.

## Goal

A user can click a target or a jet and see why the swarm made its choice, and can put two runs of the same mission side by side.

## Why

* The contract net is the point of this project, and the viewer does not show it. CFPs, bids, awards and declines are recorded on every trace tick, and neither viewer reads them.
* The HUD shows what a jet is doing, but not why it won the contract or why nobody bid on a target.
* Finding the causes in doc 33 needed scripts. Much of it would have been visible in an inspector.

## Part A — complete the trace

`trace_builders.py` drops event kinds outside its fixed list, including `no_bids`, `decommit` and `heartbeat_lost`. Add those that explain an outcome to `NegotiationEvent`. Old trace files must still load. Report the change in trace size.

## Part B — inspector panel (3D viewer)

1. **Select a target:** its auctions in time order, each with the bidders, weapon offered, score, and winner. Auctions without bids are shown with the reasons the jets gave.
2. **Select a jet:** its current contract, its bids so far, and what it won, lost and declined.
3. **Score breakdown:** the parts of a bid's score where the event detail contains them. If it does not, record them in Part A.
4. **Jump to tick:** clicking an auction moves the replay there. The 3D viewer cannot seek today; build Part A of [Phase 91](Phase_91_Timeline_and_Highlights.md) first.
5. **On the map:** while an auction is open, lines from the manager to the bidders, with the winner highlighted.

It works in replay and in live mode. The panel is closed by default.

## Part C — run comparison

1. Open two traces of the same scenario, for example one per allocator or switch setting.
2. One timeline controls both. Show them side by side, or one at a time with a key to swap, whichever is simpler in Panda3D.
3. A summary lists where they differ: solved or not, jets lost, weapons used, ticks, and the first tick at which the assignments differ, with a button to jump there.
4. Refuse to compare traces from different scenarios, with a clear message.

## Tests

* The panel's data model is built from a recorded trace without opening a window.
* A trace from before this phase loads and shows an incomplete inspector without an error.
* A target with no bids shows the reasons.
* The first differing tick is found correctly in two hand-made traces.
* Golden summaries are unchanged.

## Acceptance criteria

1. In a CONTESTED replay, a user can find out in three clicks or fewer why a surviving target was not attacked.
2. The viewer's frame rate with the panel closed is unchanged, and with it open it drops by no more than 10%.
3. Trace files grow by no more than 20%.
4. The README has a screenshot of the inspector.

## Non-goals

* Nothing for the 2D viewer.
* No editing of decisions during a run.
* No web dashboard.
