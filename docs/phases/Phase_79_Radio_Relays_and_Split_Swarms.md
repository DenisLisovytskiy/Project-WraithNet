# Phase 79 — Radio Relays & Split Swarms

> **LLM implementation prompt:** Assume Phases 0–68 and 77 are complete. First read the Phase 77 report on acceptance criterion 3. If radio range still makes no difference there, stop and report that instead of coding. Then read `wraithnet/broker.py` and `docs/27_Radio_Coordination_Report.md`.

## Goal

A swarm that loses contact keeps working as separate groups, repairs the link when that is worth it, and agrees on one picture when the groups meet again.

## Why

* Radio range and a single relay hop already exist. Neither changed results, because every jet knew every target position anyway (doc 34 §1.1).
* After Phase 77, what a jet knows depends on what it saw and heard.
* Report 26 found that jamming had no measurable effect. Real splits would give jammers a purpose.

## Part A — measure splits

Record per tick how many separate groups the radio network forms, how large they are and how long a split lasts. Add these to the run record. Show the links and groups in the viewer.

## Part B — more than one hop

1. Messages may pass through several jets, up to `RADIO_MAX_HOPS`. One hop stays the default.
2. Each hop costs one tick when latency is on. A jet forwards a given message once.
3. `broker.py` checks the link when a message is sent. For multi-hop messages, check each hop when it happens.

## Part C — relay as a task

Behind the switch `RELAY_TASKS`, default off:

1. A jet that notices it has lost contact with part of the swarm can announce a `RELAY` contract: hold a position that reconnects both sides.
2. The value depends on what the link is worth: open contracts whose manager and contractor are separated, and subjects not yet found.
3. Jets with few useful weapons left are the cheapest relays, and bids should show that. This gives an empty jet something better to do than go home.
4. A relay task ends when the groups are connected without it, or after a time limit.

## Part D — meeting again

When two groups reconnect they exchange what they know:

* a target one side saw destroyed is destroyed;
* for everything else the newer observation wins;
* if both sides have a contract for the same target, the existing claim rule decides, and the losing contractor stands down unless its weapon is already in the air.

Send only what the other side can be missing, not the whole history.

## Tests

* Three jets in a line, the outer two out of range: a message arrives through the middle one, and stops when it leaves.
* Messages do not circulate forever in a ring of jets.
* Two groups attack the same target while separated. After reconnecting only one continues.
* A destroyed target is not attacked again by the group that did not see it die.
* Unlimited range behaves exactly as before.

## Acceptance criteria

1. Sweep over range 20, 40 and 80, with and without a jammer, with one hop, several hops, and several hops plus relay tasks, using the Phase 77 default briefing error.
2. Relay tasks shorten splits, and improve solve rate or ticks on at least one preset with an interval clear of zero.
3. Rounds fired per hit point destroyed does not rise: splits must not cause double attacks.
4. The report repeats the jamming question from report 26.

## Non-goals

* No routing tables or real radio protocol. No bandwidth model.
* No election of a leader per group.
