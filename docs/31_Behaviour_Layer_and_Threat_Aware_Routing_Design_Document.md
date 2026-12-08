# Design Document: Behaviour Layer and Threat-Aware Routing

> This document is the source of truth for [Phase 65](phases/Phase_65_Behaviour_Layer_and_Threat_Aware_Routing.md). The result is in [report 32](32_Behaviour_Layer_Report.md). It builds on the shared threat picture ([report 28](28_Threat_Picture_Report.md)) and the commitment queue ([doc 29](29_Task_Allocation_Beyond_Single_Contract_Design_Document.md)). Parts B and C are switches in `config.py`, off by default; with them off the swarm is the Phase 64 swarm and the golden summaries do not move.

## 0. Problem

`decide_intent` was one long method. Every new rule meant another `if` in the middle of it, and the only reaction to a threat was `transit_altitude`: fly higher or lower. A jet flew the straight line into a SAM envelope it already knew about, and a jet that was ready to fire did so even when rounds in the air already covered the target.

## 1. Behaviour layer (Part A, a pure refactor)

`wraithnet/behaviours.py` holds `Situation` and one class per behaviour. `Situation` is the jet, its observation and the live commitment, with the geometry (distance, bearing, arc, attitude, brief positions) worked out once, lazily. A behaviour has `name`, `applies(situation)` and `intent(situation)`.

`BEHAVIOURS` is a fixed priority list: `RECOVER`, `RELEASE`, `DECONFLICT`, `LINE-UP`, `STANDOFF`, `RUN-IN`, `SEEK`, `LOITER`, `HOLD`. The `applies` tests exclude each other, so exactly one behaviour applies each tick; the dispatcher takes the first, and a test asserts that the others do not apply. `decide_intent` builds the `Situation`, picks the behaviour, records its name on the agent and passes the intent through `_with_defense`, which stays a modifier (notch and countermeasures act on whatever the behaviour chose).

The behaviour name is `JetFrame.behaviour` on the trace and a short tag in the 3D roster. No behaviour is longer than about 60 lines.

Equivalence: 24 mission summaries (4 presets x seeds 0-5) are identical to those of `main` before the refactor.

## 2. Threat-aware route planning (Part B)

`ROUTE_PLANNING`. The planner is `routing.RoutePlanner`; the agent asks `route_planner()` for the one that fits its threat picture.

* **Graph.** An 8-connected `networkx` lattice over the map. The cell is `ROUTE_CELL_TURN_RADII` (0.75) times the slowest airframe's turn radius.
* **Cost.** An edge costs `length x (1 + ROUTE_RISK_WEIGHT x risk)`. Risk is the hit chance that bids already price (`exposure_from_threat_contacts`: the share of the edge inside an envelope, the kinds combined as independent chances), taken at the cheaper of two altitude layers, low and transit, because the jet may choose its altitude. Envelopes are planned `ROUTE_ENVELOPE_MARGIN` wider than they are. `networkx.astar_path` searches, with the straight distance as heuristic, in a window around the two nodes that is wide enough to go round the widest envelope.
* **Waypoints.** The lattice path is pulled taut to the furthest point reached no dearer than the path, giving a short list. A leg with no risk is `[goal]`, and with `ROUTE_RISK_WEIGHT = 0` every route is the straight line.
* **Threats known.** The input is `known_threat_contacts()`, so what the jet knows by sight, by memory or by datalink is what it plans around. `THREAT_MEMORY` is what brings SAM sites in.
* **Re-planning.** The planner is cached per threat signature (ids, positions, ranges, ceilings; not observation ticks), so the same object serves while the picture holds and nothing is re-planned. A new or moved threat is a new signature and a new plan on the next tick. Edge risk, lattice paths and waypoints are memoised inside a planner.
* **Flying it.** `RECOVER`, `RUN-IN` and `SEEK` steer through `Situation.steer(goal)`, which returns the next waypoint and whether it is the goal. The last leg into the release gate stays straight in: the planner routes to the target, and `RUN-IN` flies the gate geometry only when `steer` returns the goal.
* **Fuel.** The bingo check and the bid fuel check use the planned length to the target and home. The planner is asked only when the fuel is under `ROUTE_DETOUR_BOUND` (2) times what the straight line needs, because a detour round an envelope is never twice as long. A jet whose safe path does not fit its fuel does not bid.
* **Bids.** `build_bid_proposals` takes the planner and prices exposure along the planned legs, so a bidder whose safe route is long pays for it in distance and gains in risk.
* The observation gains `map_extent` (the grid), the only world-side change.

## 3. Cooperation (Part C)

### Release deconfliction in time (`RELEASE_DECONFLICT`)

Needs `RADIO_CONTRACT_LIFECYCLE`. A contractor's `HEARTBEAT` carries `time_on_target`, the tick it expects to be in release range (`obs.tick` plus the flight to the weapon range). `HEARTBEAT` may not be broadcast, so the manager relays it to the other contractors of the target with `peer_id` set to the sender; a contractor keeps the latest for each peer.

The `DECONFLICT` behaviour applies where `RELEASE` would: in range, in arc, attitude legal. It takes the place of `RELEASE` when

* the target's `unreserved_hp` is 0 (rounds in flight already cover it), and
* a peer's `time_on_target` is fresh (within the heartbeat miss window) and is earlier than this jet's, ties broken by agent id, and
* this jet has held fewer than `DECONFLICT_HOLD_TICKS` ticks on this target.

It circles the target at the loiter radius and speed. When a round misses, the target's `unreserved_hp` rises, `RELEASE` applies again and the jet fires. The hold ends at the cap, so a peer that is lost cannot hold a jet for ever.

### Suppression timing (`SUPPRESSION_HOLD`)

Needs `THREAT_MEMORY`. A jet assigned a target inside the envelope of a known SAM (not the SAM it is assigned) waits at the envelope's edge: the `STANDOFF` behaviour applies, in place of `RUN-IN`, while the jet is outside the envelope and within `SUPPRESSION_EDGE_MARGIN` of it. It circles the SAM at the edge. It goes on when the SAM leaves its threat picture (destroyed, or forgotten after its time to live) or after `SUPPRESSION_TIMEOUT_TICKS`.

This is the jet's half of ordering. Phase 64's `TASK_PRECEDENCE` decides who is assigned first; this holds the ones who are assigned a covered target anyway.

## 4. Not built

The phase doc allows two further decommit triggers from Phase 64, an exposure threshold and a defensive abort. They are not built; the route planner reduces the exposure they would react to, and the report says whether the sweep leaves a case for them.

## 5. Measured

`experiments/behaviour_v1.json`, run by the Phase 57 runner. Cells: `baseline` (all off), `threat` (memory and route-priced bids, the picture routing plans over), `B_route`, `life`, `C_deconflict`, `C_suppress`, `all`. Each switch is judged against the cell it depends on. The planning cost is the tick rate on the Phase 60 benchmark, `CONTESTED` seed 3, interleaved with `threat`.
