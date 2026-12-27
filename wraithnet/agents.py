"""Agent async runtime: one coroutine loop per jet.

Phase 2: generic message-receive loop with a trivial handler (store + count).
Phase 3 replaces `handle_message` with the full CNP state machine (CFP/BID/
ACCEPT/REJECT handling, utility function, bidding). Keep `run()`'s loop
structure (receive -> dispatch to handle_message -> repeat) unchanged so
Phase 3 is a pure extension, not a rewrite.
Phase 6: weapon-suitability-aware bidding and STRIKE weapon_type.
Phase 7: world_view memory, DATALINK_CONTACT sharing, direct-sensing STRIKE rule.
Phase 21: catalog-driven bidding; rotate-to-bear before striking a narrow-arc weapon.
Phase 22: bingo-fuel RTB role; fly home, ignore new contracts.
Phase 39: basic flare/notch reactions to inbound IR/radar threats.
Phase 53: upright-before-release attitude; cruise/RTB pitch bias.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable

from wraithnet import config
from wraithnet.bid_schemas import AwardContext, BidProposal, ThreatContact
from wraithnet.bid_utility import (
    build_bid_proposals,
    contact_rank,
    merge_threat_contacts,
    proposal_damage_milli,
    select_winning_bids,
)
from wraithnet.threat_picture import (
    inbound_contacts,
    gun_contacts,
    materially_changed,
    nearby_guns,
    site_contacts,
)
from wraithnet.altitude_tactics import climb_rate, pitch_lag_ticks, transit_altitude
from wraithnet.behaviours import BEHAVIOURS, Situation
from wraithnet.broker import MessageBroker
from wraithnet.config import BROADCAST_ID
from wraithnet.geometry import angular_distance, bearing_to
from wraithnet.routing import RoutePlanner, planner_for
from wraithnet.tour import best_insertion
from wraithnet.weapons_release import attack_altitude, release_reachable
from wraithnet.schemas import ActionIntent, InboundThreat, Message, Observation, TargetInfo

MAX_CFP_ROUNDS = 5  # defensive cap so a manager can't re-broadcast forever


def stable_id(*parts: object) -> str:
    """Deterministic 32-char hex ID from stable parts (not UUIDs)."""
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _threat_contacts_from_observation(obs: Observation) -> list[ThreatContact]:
    """Build typed contacts from inbound + gun threats (no hidden world leak)."""
    return inbound_contacts(obs) + gun_contacts(obs)


def compute_bid_proposals(
    observation: Observation,
    target: TargetInfo,
    hp_needed: int | None = None,
    threat_contacts: list[ThreatContact] | None = None,
    context_hash: str = "",
    remembered: Sequence[ThreatContact] = (),
    tour: Sequence[tuple[float, float]] = (),
) -> list[BidProposal]:
    """All legal weapon proposals for this bidder (Phase 45).

    ``remembered`` is the bidder's own threat memory; it sets the transit
    altitude (guns it was told about), while pricing uses ``threat_contacts``.
    ``tour`` is the bidder's queued targets in order (Phase 64): the bid is the
    marginal cost of inserting this one, and none if the tour no longer fits the fuel.
    """
    contacts = threat_contacts if threat_contacts is not None else _threat_contacts_from_observation(
        observation
    )
    planner = route_planner(observation, contacts)
    if tour:
        slot, _extra = best_insertion(
            observation.current_position, tour, tuple(target.position),
            observation.home_base, first=1,
        )
        stops = [*tour[:slot], tuple(target.position), *tour[slot:]]
        if not tour_fuel_ok(observation, stops, planner):
            return []
    elif config.ROUTE_PLANNING and not tour_fuel_ok(
        observation, [tuple(target.position)], planner
    ):
        return []
    ask = target.hp_remaining if hp_needed is None else hp_needed
    guns = (
        nearby_guns(observation, [*contacts, *remembered])
        if config.THREAT_MEMORY
        else ()
    )
    frame = config.JET_FRAME_CATALOG.get(observation.frame_type)
    cooldown = int(getattr(frame, "flare_cooldown_ticks", 2) or 2) if frame else 2
    proposals = build_bid_proposals(
        bidder_id=observation.agent_id,
        position=observation.current_position,
        altitude=float(observation.current_altitude),
        heading_deg=float(observation.current_heading),
        velocity=float(observation.current_speed),
        # Unguided weapons whose release ceiling terrain keeps the jet above
        # cannot be delivered here; never offer them.
        payload={
            str(k): int(v)
            for k, v in observation.payload.items()
            if release_reachable(config.WEAPON_CATALOG[k], target.min_overflight_altitude)
        },
        target_id=target.target_id,
        target_type=str(target.target_type),
        target_position=tuple(target.position),
        hp_needed=int(ask),
        flares_remaining=int(observation.flares_remaining),
        flare_capacity=int(observation.flare_capacity),
        flare_cooldown_remaining=int(observation.flare_cooldown_remaining),
        frame_flare_cooldown_ticks=cooldown,
        has_rwr=bool(observation.radar_warning_receiver),
        notch_hold_progress=int(observation.notch_hold_progress),
        notch_hold_ticks=int(observation.notch_hold_ticks),
        hp=int(observation.hp),
        hp_max=int(observation.hp_max),
        threat_contacts=contacts,
        context_hash=context_hash or "",
        map_diagonal=float(observation.map_diagonal),
        planned_altitude=transit_altitude(
            observation, list(observation.known_targets), guns
        ),
        home_position=tuple(observation.home_base),
        tour=tour,
        planner=planner,
    )
    if config.WEAPON_RESERVATION:
        proposals = _reserve_scarce_weapons(observation, target, proposals)
    return proposals


def _reserve_scarce_weapons(
    observation: Observation,
    target: TargetInfo,
    proposals: list,
) -> list:
    """Hold back a weapon that is the only one able to kill some other target."""
    if not proposals:
        return proposals
    reserved: set[str] = set()
    for other in observation.known_targets:
        if other.target_id == target.target_id or other.hp_remaining <= 0:
            continue
        able = [
            weapon
            for weapon, count in observation.payload.items()
            if count > 0
            and config.WEAPON_CATALOG[weapon].suitability.get(other.target_type, 0.0) > 0
            and release_reachable(
                config.WEAPON_CATALOG[weapon], other.min_overflight_altitude
            )
        ]
        if len(set(able)) == 1:
            reserved.add(able[0])
    if not reserved:
        return proposals
    kept = [p for p in proposals if p.weapon_type not in reserved]
    return kept or proposals


def route_planner(
    observation: Observation, contacts: Sequence[ThreatContact]
) -> RoutePlanner | None:
    """The planner for the threats in ``contacts``; None flies the straight line."""
    return planner_for(
        contacts,
        observation.map_extent,
        config.JET_FRAME_CATALOG[observation.frame_type].cruise_altitude,
        observation.altitude_rules.gun_ceiling_margin,
    )


def tour_fuel_ok(
    observation: Observation,
    stops: Sequence[tuple[float, float]],
    planner: RoutePlanner | None = None,
) -> bool:
    """Enough fuel to fly the stops in order and then recover, with the RTB margin.

    With a ``planner`` the legs are the routes it plans, not straight lines."""
    frame = config.JET_FRAME_CATALOG.get(observation.frame_type)
    if frame is None:
        return True
    path = list(zip(
        [observation.current_position, *stops], [*stops, observation.home_base]
    ))
    margin = frame.fuel_burn_per_tick / frame.max_speed * config.RTB_FUEL_SAFETY_MARGIN
    length = sum(math.dist(a, b) for a, b in path)
    # Plan only when a detour could matter: the fuel is within ROUTE_DETOUR_BOUND
    # times what the straight line needs.
    if planner is not None and observation.fuel <= length * margin * config.ROUTE_DETOUR_BOUND:
        length = sum(planner.length(a, b) for a, b in path)
    return observation.fuel > length * margin


@dataclass
class Commitment:
    """One task a jet holds (Phase 64). The head is mirrored in ``committed_*``."""

    target_id: str
    payload: int  # rounds not yet released
    weapon_type: str | None
    manager_id: str | None = None
    contract_id: str | None = None
    rounds: int = 0  # rounds committed at the start
    tick: int = 0
    stock: int = 0
    handovers: int = 0


def compute_bid(
    observation: Observation,
    target: TargetInfo,
    hp_needed: int | None = None,
    threat_contacts: list[ThreatContact] | None = None,
    context_hash: str = "",
) -> tuple[float, int, str] | None:
    """Returns (bid_utility, payload_offered, weapon_type), or None.

    Uses Phase 45 ``build_bid_proposals``. With zero known exposure the leading
    proposal utility matches the legacy scalar formula (PoC-safe).
    """
    proposals = compute_bid_proposals(
        observation,
        target,
        hp_needed=hp_needed,
        threat_contacts=threat_contacts,
        context_hash=context_hash,
    )
    if not proposals:
        return None
    # Legacy preferred the suitable weapon with most ammo; among equal totals
    # build_bid_proposals already sorts (-utility, -ammo, weapon).
    best = proposals[0]
    return float(best.utility.total), int(best.payload_offered), str(best.weapon_type)

class JetAgentRuntime:
    def __init__(self, agent_id: str, broker: MessageBroker) -> None:
        self.agent_id = agent_id
        self.broker = broker
        self.broker.register(agent_id)
        self.received_messages: list[Message] = []
        self._task: asyncio.Task | None = None
        # Phase 37: per-source sequence for deterministic message/contract IDs.
        self._msg_seq: int = 0
        # Set by the bridge (Phase 62 Part E): the logical tick and a sink for
        # negotiation audit events. Never a handle on the world itself.
        self._tick_clock: Callable[[], int] | None = None
        self._negotiation_log: Callable[[dict], None] | None = None
        self._bid_deadline_tick: int | None = None

        self.role: str = "IDLE"
        # Phase 65: the behaviour that flew the last tick, and the situation it
        # was chosen in (tests check that exactly one behaviour applied).
        self.behaviour: str | None = None
        self.situation: Situation | None = None
        # Part B: the route being flown, as (goal, planner, points still to fly),
        # how often one was planned, and the planned way home last priced.
        self._route: tuple[tuple[float, float], RoutePlanner, list] | None = None
        self.route_replans: int = 0
        self._home_distance: tuple[RoutePlanner, tuple[int, int], float] | None = None
        self.rtb_reason: str | None = None
        self.latest_observation: Observation | None = None
        # Phase 71: set by the bridge from the scenario. Off leaves threat
        # memory and AGM-88 contracts as they were.
        self.sam_emission_control: bool = False
        self._silent_since: int | None = None
        # Brief waypoint where this target was first identified. A moved SAM
        # leaves that point empty; the hunt then uses the last known position.
        self._brief_anchor: dict[str, tuple[float, float]] = {}
        # target_id -> (info, last_updated_tick); Phase 7 fog-of-war memory
        self.world_view: dict[str, tuple[TargetInfo, int]] = {}
        # Last info for every target ever seen; never expires (see _hunt_positions).
        self._identified: dict[str, TargetInfo] = {}
        # Briefed hunt waypoints this jet has flown over (decide_intent).
        self._overflown: set[tuple[float, float]] = set()

        # Manager-side state
        self.open_contract_id: str | None = None
        self.managed_target_id: str | None = None
        self._collected_bids: list[Message] = []
        self._cfp_round: int = 0

        # Contractor-side state
        self.committed_target_id: str | None = None
        self.committed_payload: int = 0
        self.committed_weapon_type: str | None = None
        # Tick we entered CONTRACTOR_PENDING; cleared on ACCEPT/REJECT/TTL (Phase 9).
        self.pending_bid_since_tick: int | None = None
        # (target_id, tick, closest distance, committed-weapon stock) at last progress.
        self._progress: tuple[str, int, float, int] | None = None
        # Targets this jet gave up on for lack of progress; it stops bidding on them.
        self._undeliverable: set[str] = set()
        # Stock of the committed weapon at commit; committed_payload counts
        # strike intents, this tells whether any actually left the rail.
        self._commit_stock: int = 0
        # Phase 45: shared RISK_UPDATE context keyed by contract_id so concurrent
        # managers cannot clobber each other's award/bid pricing context.
        self._risk_context_hash: str = ""
        self._risk_contacts: list[ThreatContact] = []
        self._risk_by_contract: dict[str, tuple[str, list[ThreatContact]]] = {}
        # Local negotiation audit (also mirrored onto model when available).
        self.negotiation_events: list[dict] = []

        # Survives past managed_target_id cleanup — who we ACCEPTed for each target
        # (never includes self). Used by notify_contractor_lost (Phase 8).
        self.managed_contracts: dict[str, set[str]] = {}
        # target_id -> (retry_tick, period, knowledge key at back-off time).
        self._cfp_backoff: dict[str, tuple[int, int, tuple]] = {}

        # Phase 62 Part A. Contractor side: who awarded our commitment.
        self.committed_manager_id: str | None = None
        self.committed_contract_id: str | None = None
        self._committed_rounds: int = 0
        self._commit_tick: int = 0
        # Manager side: (target_id, contractor_id) -> tick we last heard of them.
        self._contractor_heard: dict[tuple[str, str], int] = {}
        # Phase 65 Part C: (target_id, peer) -> (their time on target, tick heard), and
        # ticks spent holding, by ("release" | "suppress", target_id).
        self._peer_tot: dict[tuple[str, str], tuple[int, int]] = {}
        self.held_ticks: dict[tuple[str, str], int] = {}
        # Targets whose contractor was lost while we were busy; reopened when idle.
        self._reopen: set[str] = set()
        # Phase 62 Part B: target_id -> (manager_id, contract_id, claim tick, heard tick).
        self.claims: dict[str, tuple[str, str, int, int]] = {}
        # Phase 62 Part D: another jet told us the mission is complete.
        self._mission_complete_heard: bool = False
        # Multi-tick negotiation when the radio has latency (bridge-spawned).
        self._negotiation_task: asyncio.Future | None = None
        self._stopped: bool = False

        # Phase 63 Part A: threat_id -> (contact, tick it was observed), and the
        # contacts this jet last shared on the datalink.
        self.threat_view: dict[str, tuple[ThreatContact, int]] = {}
        self._threat_sent: dict[str, ThreatContact] = {}
        # Part B: HP the auction in progress is for, reservations included.
        self._cfp_raw_hp: int = 0
        # Part C: our open bid, (contract_id, target_id, hp asked, manager, context hash).
        self._pending_bid: tuple[str, str, int, str, str] | None = None
        # Part D: target_id -> tick since which it has gone unserviced, as far as we know.
        self._unserviced_since: dict[str, int] = {}

        # Phase 64. Parts A/B: commitments queued behind the head (which is
        # mirrored in committed_*); the tick our open bid as a contractor went out.
        self._tail: list[Commitment] = []
        self._head_handovers: int = 0
        self._queue_bid_since: int | None = None
        # Part C: our last decommit, per-target decommit ticks, and (manager
        # side) how often each target was handed back to us.
        self._decommit_tick: int | None = None
        self._decommitted_at: dict[str, int] = {}
        self._handovers: dict[str, int] = {}
        # Part D: targets whose deferral behind a covering threat was logged.
        self._deferred: set[str] = set()

    def _knowledge_key(self, target_id: str) -> tuple:
        """What could make a failed auction for target_id succeed next time."""
        obs = self.latest_observation
        entry = self.world_view.get(target_id)
        return (
            entry[0].hp_remaining if entry is not None else None,
            tuple(sorted(obs.payload.items())) if obs is not None else (),
            self.broker.agent_count(),
        )

    def _back_off(self, target_id: str) -> None:
        key = self._knowledge_key(target_id)
        previous = self._cfp_backoff.get(target_id)
        period = config.CFP_RETRY_BACKOFF_TICKS
        if previous is not None and previous[2] == key:
            period = min(previous[1] * 2, config.CFP_RETRY_BACKOFF_MAX_TICKS)
        self._cfp_backoff[target_id] = (
            self._current_logical_tick() + period,
            period,
            key,
        )

    def _backing_off(self, target_id: str) -> bool:
        entry = self._cfp_backoff.get(target_id)
        if entry is None:
            return False
        if entry[2] != self._knowledge_key(target_id):
            del self._cfp_backoff[target_id]
            return False
        return self._current_logical_tick() < entry[0]

    def _record_negotiation(self, event: dict) -> None:
        """Append a negotiation audit event locally and to the bridge's sink."""
        self.negotiation_events.append(event)
        if self._negotiation_log is not None:
            self._negotiation_log(event)

    def _next_stable_id(self, *parts: object) -> str:
        self._msg_seq += 1
        return stable_id(*parts, self._msg_seq)

    def _current_logical_tick(self) -> int:
        if self._tick_clock is not None:
            return int(self._tick_clock())
        if self.latest_observation is not None:
            return int(self.latest_observation.tick)
        return 0

    async def _await_bid_window(self) -> bool:
        """Wait for the CFP bid collection window.

        Yield until the logical clock reaches ``deadline_tick = current_tick +
        BID_TIMEOUT_TICKS``, or until a fixed number of cooperative yields has
        passed while the world tick is frozen mid-negotiation (in-tick CNP).
        There is no wall-clock wait: the window is the same on any machine.

        Returns False if cancelled mid-wait (claim already aborted).
        """
        obs = self.latest_observation
        assert obs is not None
        start_tick = self._current_logical_tick()
        deadline_tick = start_tick + config.BID_TIMEOUT_TICKS
        self._bid_deadline_tick = deadline_tick
        latency = self.broker.latency_ticks
        try:
            if latency > 0:
                # A bid needs a round trip on the radio: wait in world ticks.
                deadline_tick = start_tick + self._bid_window_ticks()
                self._bid_deadline_tick = deadline_tick
                while self._current_logical_tick() < deadline_tick:
                    await self.broker.next_tick()
                for _ in range(3):  # let run() drain the bids delivered this tick
                    await asyncio.sleep(0)
                return True
            yields = 0
            # Extra yields beyond BID_TIMEOUT_TICKS give mailbox drain room
            # when multiple IDLE agents finish scan_and_negotiate concurrently.
            yield_budget = max(config.BID_TIMEOUT_TICKS, 3) * 2
            while self._current_logical_tick() < deadline_tick:
                await asyncio.sleep(0)
                yields += 1
                if yields >= yield_budget:
                    break
            return True
        except asyncio.CancelledError:
            self._abort_open_management()
            return False

    def _bid_window_ticks(self) -> int:
        return max(config.BID_TIMEOUT_TICKS, 2 * self.broker.latency_ticks)

    def set_observation(self, observation: Observation) -> None:
        """Called by test code in this phase, and by the Bridge in Phase 4,
        once per tick, before negotiation/intent logic runs for that tick."""
        self.latest_observation = observation

    def effective_known_targets(self) -> list[TargetInfo]:
        """Direct sensor readings, merged with remembered (datalink/relay) targets
        not currently in direct sensor range. Safe for MOVE/BID decisions;
        NOT safe for deciding whether to STRIKE — see decide_intent()."""
        return [info for info, _tick in self.world_view.values()]

    def refresh_world_view(self) -> list[TargetInfo]:
        """Update world_view from this tick's direct Observation, expire stale
        entries, and return the list of targets whose info is NEW or CHANGED
        since last tick (for share_new_contacts() to broadcast)."""
        obs = self.latest_observation
        assert obs is not None
        changed: list[TargetInfo] = []
        for target in obs.known_targets:  # direct sensor readings only
            previous = self.world_view.get(target.target_id)
            if (
                previous is None
                or previous[0].hp_remaining != target.hp_remaining
                or previous[0].claimed != target.claimed
                or (
                    config.AUCTION_RESERVATIONS
                    and previous[0].unreserved_hp != target.unreserved_hp
                )
            ):
                changed.append(target)
            previous = self.world_view.get(target.target_id)
            self.world_view[target.target_id] = (target, obs.tick)
            self._unserviced_since.setdefault(target.target_id, obs.tick)
            # A silent SAM that comes back into view is worth another AGM-88.
            if (
                self.sam_emission_control
                and target.target_type == "SAM_SITE"
                and (previous is None or previous[1] < obs.tick - 1)
            ):
                self._undeliverable.discard(target.target_id)
        stale_ids = [
            tid
            for tid, (_info, last_tick) in self.world_view.items()
            if obs.tick - last_tick > config.DATALINK_CONTACT_TTL_TICKS
        ]
        for tid in stale_ids:
            del self.world_view[tid]
        return changed

    async def share_new_contacts(self) -> None:
        changed = self.refresh_world_view()
        obs = self.latest_observation
        assert obs is not None
        for target in changed:
            await self.broker.send(
                Message(
                    message_id=self._next_stable_id(
                        self.agent_id, target.target_id, obs.tick, "DATALINK"
                    ),
                    contract_id=None,
                    tick=obs.tick,
                    sender_id=self.agent_id,
                    receiver_id=BROADCAST_ID,
                    message_type="DATALINK_CONTACT",
                    target_id=target.target_id,
                    target_info=target,
                )
            )
        if config.THREAT_MEMORY:
            await self._share_threats()

    # --- Phase 63 Part A: threat memory -----------------------------------

    def _store_threat(self, contact: ThreatContact) -> bool:
        """Keep the greater record per doc 20 §2; True if ``contact`` won."""
        held = self.threat_view.get(contact.threat_id)
        if held is not None and contact_rank(contact) <= contact_rank(held[0]):
            return False
        self.threat_view[contact.threat_id] = (contact, int(contact.observed_tick))
        return True

    def refresh_threat_view(self) -> list[ThreatContact]:
        """Fold this tick's sensed sites into threat_view, drop expired or dead
        ones, and return the direct contacts that are new or moved."""
        obs = self.latest_observation
        assert obs is not None
        self._remember_identified()
        fresh = []
        for contact in site_contacts(obs):
            self._store_threat(contact)
            if materially_changed(self._threat_sent.get(contact.threat_id), contact):
                fresh.append(contact)
        sensed = {c.threat_id for c in site_contacts(obs)}
        for threat_id, (contact, seen) in list(self.threat_view.items()):
            silent = (
                self.sam_emission_control
                and contact.kind == "SAM_SITE"
                and threat_id not in sensed
                and not self._believed_dead(threat_id)
            )
            if silent:
                faded = max(0.0, contact.confidence - 0.05)
                if faded <= 0.0:
                    del self.threat_view[threat_id]
                    self._threat_sent.pop(threat_id, None)
                else:
                    self.threat_view[threat_id] = (
                        contact.model_copy(update={"confidence": faded}),
                        seen,
                    )
                continue
            if obs.tick - seen > config.DATALINK_CONTACT_TTL_TICKS or self._believed_dead(
                threat_id
            ):
                del self.threat_view[threat_id]
                self._threat_sent.pop(threat_id, None)
        return [c for c in fresh if c.threat_id in self.threat_view]

    async def _share_threats(self) -> None:
        obs = self.latest_observation
        assert obs is not None
        for contact in self.refresh_threat_view():
            self._threat_sent[contact.threat_id] = contact
            await self.broker.send(
                Message(
                    message_id=self._next_stable_id(
                        self.agent_id, contact.threat_id, obs.tick, "DATALINK_THREAT"
                    ),
                    contract_id=None,
                    tick=obs.tick,
                    sender_id=self.agent_id,
                    receiver_id=BROADCAST_ID,
                    message_type="DATALINK_THREAT",
                    target_id=contact.threat_id,
                    threat_contacts=[contact.model_dump()],
                )
            )

    def _on_datalink_threat(self, message: Message) -> None:
        contact = ThreatContact.model_validate(message.threat_contacts[0])
        if (
            contact.observer_id == self.agent_id
            or self._believed_dead(contact.threat_id)
            or self._current_logical_tick() - contact.observed_tick
            > config.DATALINK_CONTACT_TTL_TICKS
        ):
            return
        self._store_threat(
            contact.model_copy(
                update={
                    "source": "DATALINK",
                    "confidence": contact.confidence
                    * config.THREAT_DATALINK_CONFIDENCE_FACTOR,
                }
            )
        )

    def remembered_threats(self) -> list[ThreatContact]:
        return [c for _id, (c, _tick) in sorted(self.threat_view.items())]

    def known_threat_contacts(self) -> list[ThreatContact]:
        """What this jet prices bids against: inbound missiles plus, with threat
        memory on, every standing threat it remembers or was told about."""
        obs = self.latest_observation
        assert obs is not None
        if not config.THREAT_MEMORY:
            return _threat_contacts_from_observation(obs)
        return merge_threat_contacts(
            [*inbound_contacts(obs), *self.remembered_threats()]
        )

    async def run(self) -> None:
        """Main loop: forever receive and dispatch. Cancel the wrapping Task to stop."""
        while True:
            message = await self.broker.receive(self.agent_id)
            await self.handle_message(message)

    async def handle_message(self, message: Message) -> None:
        self.received_messages.append(message)
        if message.message_type == "DATALINK_CONTACT":
            existing = self.world_view.get(message.target_id)
            if existing is None or existing[1] <= message.tick:
                assert message.target_info is not None
                self.world_view[message.target_id] = (message.target_info, message.tick)
                self._unserviced_since.setdefault(message.target_id, message.tick)
            return
        if message.message_type == "DATALINK_THREAT":
            if config.THREAT_MEMORY:
                self._on_datalink_threat(message)
            return
        if message.message_type == "RISK_UPDATE":
            contacts = [
                ThreatContact.model_validate(c) for c in (message.threat_contacts or [])
            ]
            context_hash = message.context_hash or ""
            if message.contract_id:
                self._risk_by_contract[message.contract_id] = (context_hash, contacts)
            # Refresh active fields only for our open management contract or when idle
            # (about to bid); never let another manager's update clobber ours mid-award.
            if message.contract_id == self.open_contract_id or self.role == "IDLE":
                self._risk_context_hash = context_hash
                self._risk_contacts = contacts
            if (
                config.RISK_NORMALISATION_ROUND
                and self.role == "CONTRACTOR_PENDING"
                and self._pending_bid is not None
                and message.contract_id == self._pending_bid[0]
                and context_hash != self._pending_bid[4]
            ):
                await self._reprice(context_hash, contacts)
            return
        if message.message_type == "CLAIM":
            self._on_claim(message)
            return
        if message.message_type == "RELEASE":
            self._on_release(message)
            return
        if message.message_type == "HEARTBEAT":
            if message.time_on_target is not None and message.peer_id is not None:
                self._peer_tot[(message.target_id, message.peer_id)] = (
                    message.time_on_target, message.tick
                )
                return
            if message.time_on_target is not None:
                for peer in sorted(
                    self.managed_contracts.get(message.target_id, set()) - {message.sender_id}
                ):
                    self._post(
                        "HEARTBEAT",
                        message.target_id,
                        receiver_id=peer,
                        contract_id=message.contract_id,
                        time_on_target=message.time_on_target,
                        peer_id=message.sender_id,
                    )
            key = (message.target_id, message.sender_id)
            if key in self._contractor_heard:
                self._contractor_heard[key] = message.tick
            return
        if message.message_type == "REPORT":
            self._on_report(message)
            return
        if message.message_type == "MISSION_COMPLETE":
            self._mission_complete_heard = True
            return
        if message.message_type == "CFP":
            await self._maybe_bid(message)
        elif (
            message.message_type == "BID"
            and self.managed_target_id is not None
            and message.target_id == self.managed_target_id
        ):
            self._collected_bids.append(message)
        elif message.message_type == "ACCEPT" and (
            self.role == "CONTRACTOR_PENDING"
            or (self.role == "CONTRACTOR" and self._queue_bid_since is not None)
        ):
            self._commit(
                message.target_id,
                message.payload_offered or 0,
                message.weapon_type,
                manager_id=message.sender_id,
                contract_id=message.contract_id,
                handovers=message.handovers,
            )
        elif message.message_type == "REJECT" and self.role == "CONTRACTOR_PENDING":
            self.role = "IDLE"
            self.pending_bid_since_tick = None
        elif message.message_type == "REJECT" and self._queue_bid_since is not None:
            self._queue_bid_since = None

    def start(self) -> asyncio.Task:
        self._task = asyncio.create_task(self.run())
        return self._task

    def stop(self) -> None:
        self._stopped = True  # a jet out of play transmits nothing more
        if self._task is not None:
            self._task.cancel()
        if self._negotiation_task is not None:
            self._negotiation_task.cancel()

    # --- Phase 64: commitments, managing and precedence -------------------

    def _commitments(self) -> list[Commitment]:
        """Head first, then the queue behind it."""
        if self.committed_target_id is None:
            return []
        head = Commitment(
            self.committed_target_id, self.committed_payload, self.committed_weapon_type,
            self.committed_manager_id, self.committed_contract_id, self._committed_rounds,
            self._commit_tick, self._commit_stock, self._head_handovers,
        )
        return [head, *self._tail]

    def _load(self, c: Commitment) -> None:
        self.committed_target_id = c.target_id
        self.committed_payload = c.payload
        self.committed_weapon_type = c.weapon_type
        self.committed_manager_id = c.manager_id
        self.committed_contract_id = c.contract_id
        self._committed_rounds = c.rounds
        self._commit_tick = c.tick
        self._commit_stock = c.stock
        self._head_handovers = c.handovers

    def _advance(self) -> None:
        """The head is over and its fields cleared: the next one takes over, or we idle."""
        self._progress = None
        if self._tail:
            self._load(self._tail.pop(0))
            if self.latest_observation is not None:
                self._commit_stock = self.latest_observation.payload.get(
                    self.committed_weapon_type or "", 0
                )
        else:
            self.role = "IDLE"

    def _stop_of(self, c: Commitment) -> tuple[float, float]:
        info = self._identified.get(c.target_id)
        if info is None and self.latest_observation is not None:
            return tuple(self.latest_observation.current_position)
        return tuple(info.position) if info is not None else (0.0, 0.0)

    def _tour_stops(self) -> list[tuple[float, float]]:
        self._remember_identified()
        return [self._stop_of(c) for c in self._commitments()]

    def _bid_view(self, obs: Observation) -> Observation:
        """The observation with rounds held by the queue taken out of the payload."""
        held: dict[str, int] = {}
        for c in self._commitments():
            if c.weapon_type is not None:
                held[c.weapon_type] = held.get(c.weapon_type, 0) + c.payload
        if not held:
            return obs
        net = {w: n - held.get(w, 0) for w, n in obs.payload.items() if n > held.get(w, 0)}
        return obs.model_copy(update={"payload": net})

    def _proposals(self, obs: Observation, target: TargetInfo, **kwargs) -> list[BidProposal]:
        """This jet's proposals: net of queued rounds, priced by insertion, less any penalty."""
        tour: Sequence[tuple[float, float]] = ()
        if config.MULTI_TASK_COMMITMENT and self.committed_target_id is not None:
            obs, tour = self._bid_view(obs), self._tour_stops()
        proposals = compute_bid_proposals(obs, target, tour=tour, **kwargs)
        age = self._current_logical_tick() - (self._decommit_tick or 0)
        if config.DECOMMITMENT and self._decommit_tick is not None and 0 < age <= config.DECOMMIT_PENALTY_TICKS:
            # Every proposal drops by the same amount, so the order holds.
            proposals = [
                p.model_copy(
                    update={
                        "utility": p.utility.model_copy(
                            update={"total": p.utility.total - config.DECOMMIT_PENALTY}
                        )
                    }
                )
                for p in proposals
            ]
        return proposals

    def _has_room(self) -> bool:
        return len(self._commitments()) < config.MAX_COMMITMENTS_PER_JET

    def _can_bid(self) -> bool:
        if self.role == "IDLE":
            return True
        return (
            config.MULTI_TASK_COMMITMENT
            and self.role == "CONTRACTOR"
            and self._queue_bid_since is None
        )

    def _may_manage(self) -> bool:
        """Free to open an auction. A manager of one auction runs one at a time."""
        if not config.MANAGER_NOT_A_ROLE:
            return self.role == "IDLE"
        if self.managed_target_id is not None:
            return False
        if self.role == "IDLE":
            return True
        return (
            config.MULTI_TASK_COMMITMENT
            and self.role == "CONTRACTOR"
            and self._queue_bid_since is None
            and self._has_room()
        )

    def may_negotiate(self) -> bool:
        """Whether the bridge should run this jet's scan this tick."""
        if self.role == "TURNAROUND":
            return False
        return self.role == "IDLE" or (self.role == "CONTRACTOR" and self._may_manage())

    def begin_sortie(self) -> None:
        """Reset after turnaround. A new payload can change what is deliverable."""
        self.role = "IDLE"
        self.rtb_reason = None
        self.committed_target_id = None
        self.committed_weapon_type = None
        self.committed_payload = 0
        self.committed_manager_id = None
        self.committed_contract_id = None
        self.pending_bid_since_tick = None
        self._undeliverable.clear()
        self._queue_bid_since = None
        self.managed_target_id = None
        self.open_contract_id = None

    def _can_take_task_now(self) -> bool:
        """Whether an award this jet wins as manager can be flown by it."""
        if not config.MANAGER_NOT_A_ROLE or self.role == "IDLE":
            return True
        return (
            config.MULTI_TASK_COMMITMENT
            and self.role == "CONTRACTOR"
            and self._queue_bid_since is None
            and self._has_room()
        )

    def _enter_management(self) -> None:
        if not config.MANAGER_NOT_A_ROLE:
            self.role = "MANAGER"

    def _site_threats(self) -> list[ThreatContact]:
        """Live SAM sites and corvettes this jet knows of, as known envelopes."""
        obs = self.latest_observation
        assert obs is not None
        contacts = merge_threat_contacts(
            [*site_contacts(obs, self.effective_known_targets()), *self.remembered_threats()]
        )
        return [
            c
            for c in contacts
            if c.kind == "SAM_SITE"
            and c.engagement_range is not None
            and not self._believed_dead(c.threat_id)
        ]

    def _covering(self, target: TargetInfo, sites: list[ThreatContact]) -> list[ThreatContact]:
        return [
            c
            for c in sites
            if c.threat_id != target.target_id
            and math.dist(c.position, target.position) <= float(c.engagement_range or 0.0)
        ]

    def _precedence_defers(
        self, target: TargetInfo, covering: list[ThreatContact], obs: Observation
    ) -> bool:
        """Soft precedence: wait for a threat nobody has taken yet, for a while,
        unless a standoff weapon reaches the target from outside its envelope."""
        waited = obs.tick - self._unserviced_since.get(target.target_id, obs.tick)
        pending = [c for c in covering if not self._is_claimed(c.threat_id)]
        if not pending or waited >= config.PRECEDENCE_DEFER_TICKS:
            return False
        for weapon_type, count in obs.payload.items():
            weapon = config.WEAPON_CATALOG.get(weapon_type)
            if (
                count > 0
                and weapon is not None
                and weapon.suitability.get(target.target_type, 0.0) > 0.0
                and all(weapon.range * 0.5 > float(c.engagement_range or 0.0) for c in pending)
            ):
                return False
        if target.target_id not in self._deferred:
            self._deferred.add(target.target_id)
            self._record_negotiation(
                {
                    "event": "precedence_defer",
                    "tick": obs.tick,
                    "target_id": target.target_id,
                    "covered_by": sorted(c.threat_id for c in pending),
                }
            )
        return True

    def _enqueue(self, c: Commitment) -> None:
        """Insert behind the head at the cheapest place in the tour."""
        obs = self.latest_observation
        info = self._identified.get(c.target_id)
        if obs is None or info is None:
            self._tail.append(c)
            return
        slot, _extra = best_insertion(
            obs.current_position, self._tour_stops(), tuple(info.position), obs.home_base, first=1
        )
        self._tail.insert(slot - 1, c)

    def _post_report(self, c: Commitment, status: str, reason: str) -> None:
        if (
            config.RADIO_CONTRACT_LIFECYCLE
            and c.manager_id is not None
            and c.manager_id != self.agent_id
        ):
            self._post(
                "REPORT",
                c.target_id,
                receiver_id=c.manager_id,
                contract_id=c.contract_id or "unknown",
                status=status,
                reason=reason,
                rounds_expended=max(0, c.rounds - c.payload),
            )

    def _drop(self, c: Commitment, status: str, reason: str) -> None:
        """Report and remove one commitment, the head included."""
        self._post_report(c, status, reason)
        if c.target_id == self.committed_target_id:
            self.committed_manager_id = None
            self.committed_contract_id = None
            self.committed_target_id = None
            self.committed_weapon_type = None
            self.committed_payload = 0
            self._advance()
        else:
            self._tail = [t for t in self._tail if t.target_id != c.target_id]

    def _prune_for_fuel(self, obs: Observation) -> None:
        """Hand back the last queued task while the tour no longer fits the fuel."""
        while self._tail and not tour_fuel_ok(obs, self._tour_stops(), self._planner(obs)):
            c = self._tail[-1]
            self._record_negotiation(
                {
                    "event": "queue_pruned",
                    "tick": obs.tick,
                    "target_id": c.target_id,
                    "contractor_id": self.agent_id,
                    "reason": "FUEL",
                }
            )
            self._drop(c, "ABORTED", "FUEL")

    def _decommit_for(
        self,
        obs: Observation,
        target: TargetInfo,
        hp_needed: int,
        contacts: list[ThreatContact],
        context_hash: str,
    ) -> bool:
        """Part C: hand back the held task this CFP beats by the most, if by more
        than DECOMMIT_MARGIN. False if nothing was handed back."""
        now = obs.tick
        if not (config.DECOMMITMENT and config.RADIO_CONTRACT_LIFECYCLE):
            return False
        if (
            self._decommit_tick is not None
            and now - self._decommit_tick < config.DECOMMIT_COOLDOWN_TICKS
        ):
            return False
        frame = config.JET_FRAME_CATALOG[obs.frame_type]
        remembered = self.remembered_threats()

        def utility(view: Observation, t: TargetInfo, ask: int) -> float | None:
            found = compute_bid_proposals(
                view, t, hp_needed=ask, threat_contacts=contacts,
                context_hash=context_hash, remembered=remembered,
            )
            return float(found[0].utility.total) if found else None

        net = self._bid_view(obs)
        best: tuple[float, str, Commitment] | None = None
        for c in self._commitments():
            info = self._identified.get(c.target_id)
            if (
                c.manager_id in (None, self.agent_id)
                or c.handovers >= config.DECOMMIT_MAX_HANDOVERS
                or info is None
                or info.hp_remaining <= 0
                or c.weapon_type is None
            ):
                continue
            weapon = config.WEAPON_CATALOG[c.weapon_type]
            run_in = weapon.range + frame.max_speed * config.DECOMMIT_RUN_IN_TICKS
            if math.dist(obs.current_position, info.position) <= run_in:
                continue
            held = utility(obs, info, max(1, c.payload))
            freed = {**net.payload, c.weapon_type: net.payload.get(c.weapon_type, 0) + c.payload}
            new = utility(obs.model_copy(update={"payload": freed}), target, hp_needed)
            if held is None or new is None or new - held <= config.DECOMMIT_MARGIN:
                continue
            gain = new - held
            if best is None or (-gain, c.target_id) < (-best[0], best[1]):
                best = (gain, c.target_id, c)
        if best is None:
            return False
        c = best[2]
        self._record_negotiation(
            {
                "event": "decommit",
                "tick": now,
                "target_id": c.target_id,
                "contractor_id": self.agent_id,
                "manager_id": c.manager_id,
                "for_target_id": target.target_id,
                "handovers": c.handovers,
            }
        )
        self._decommit_tick = now
        self._decommitted_at[c.target_id] = now
        self._drop(c, "ABORTED", "DECOMMIT")
        return True

    def _need(self, target: TargetInfo) -> int:
        """HP a CFP for ``target`` must cover: what is left, less rounds in the air.

        Read from the freshest reading this jet has (its own sensor over a
        datalink copy), never from the model.
        """
        if not config.AUCTION_RESERVATIONS:
            return target.hp_remaining
        obs = self.latest_observation
        if obs is not None:
            target = next(
                (t for t in obs.known_targets if t.target_id == target.target_id), target
            )
        if target.unreserved_hp is None:
            return target.hp_remaining
        return min(target.hp_remaining, target.unreserved_hp)

    async def try_become_manager(self, target: TargetInfo) -> bool:
        """Call this when idle and aware of an unclaimed, un-destroyed target.
        Returns True if this agent won the race to manage it."""
        obs = self.latest_observation
        if not self._may_manage() or obs is None or target.hp_remaining <= 0:
            return False
        need = self._need(target)
        if need <= 0:
            return False  # rounds already in the air cover what is left
        contract_id = self._next_stable_id(
            self.agent_id, target.target_id, obs.tick, "CONTRACT"
        )
        if config.RADIO_CLAIMS:
            if not await self._claim_by_message(target.target_id, contract_id, obs.tick):
                return False
        elif not self.broker.try_open_contract(
            target.target_id, contract_id, self.agent_id, obs.tick
        ):
            return False  # someone else already manages this target
        self._enter_management()
        self.open_contract_id = contract_id
        self.managed_target_id = target.target_id
        self._cfp_round = 0
        self._cfp_raw_hp = target.hp_remaining
        await self._broadcast_cfp_and_collect(need)
        return True

    # --- Phase 62 Part B: claims by message -------------------------------

    def _is_claimed(self, target_id: str) -> bool:
        """Does anyone (as far as this jet has heard) manage target_id?"""
        if not config.RADIO_CLAIMS:
            return self.broker.is_claimed(target_id)
        return self._live_claim(target_id) is not None

    def _live_claim(self, target_id: str) -> tuple[str, str, int, int] | None:
        entry = self.claims.get(target_id)
        if entry is None:
            return None
        now = self._current_logical_tick()
        stale = config.CONTRACT_HEARTBEAT_TICKS * config.CONTRACT_HEARTBEAT_MISS_LIMIT
        mine = entry[0] == self.agent_id
        if (
            now - entry[2] > self.broker.claim_ttl_ticks
            or (not mine and now - entry[3] > stale)
            or self._believed_dead(target_id)
        ):
            del self.claims[target_id]
            return None
        return entry

    def _post(self, message_type: str, target_id: str, receiver_id: str = BROADCAST_ID, **fields) -> None:
        if self._stopped:
            return
        tick = self._current_logical_tick()
        self.broker.post(
            Message(
                message_id=self._next_stable_id(
                    self.agent_id, target_id, tick, message_type, receiver_id
                ),
                tick=tick,
                sender_id=self.agent_id,
                receiver_id=receiver_id,
                message_type=message_type,
                target_id=target_id,
                **fields,
            )
        )

    def _announce_claim(self, target_id: str) -> None:
        _mgr, contract_id, claim_tick, _heard = self.claims[target_id]
        self._post("CLAIM", target_id, contract_id=contract_id, claim_tick=claim_tick)

    async def _claim_by_message(self, target_id: str, contract_id: str, tick: int) -> bool:
        """Broadcast a CLAIM, listen for rivals' claims this tick, keep it if we win."""
        await asyncio.sleep(0)  # hear claims already on the air
        if not self._may_manage() or self._live_claim(target_id) is not None:
            return False
        self.claims[target_id] = (self.agent_id, contract_id, tick, tick)
        self._announce_claim(target_id)
        self._enter_management()  # do not bid elsewhere while listening
        for _ in range(3):
            await asyncio.sleep(0)
        if not config.MANAGER_NOT_A_ROLE:
            self.role = "IDLE"
        entry = self.claims.get(target_id)
        return entry is not None and entry[1] == contract_id

    def _on_claim(self, message: Message) -> None:
        target_id = message.target_id
        claim_tick = int(message.claim_tick if message.claim_tick is not None else message.tick)
        rival = (message.sender_id, str(message.contract_id), claim_tick, message.tick)
        current = self._live_claim(target_id)
        if current is not None and current[0] == rival[0]:
            self.claims[target_id] = rival  # a re-announcement: still alive
            return
        if current is None or (rival[2], rival[0]) < (current[2], current[0]):
            self.claims[target_id] = rival
            if current is not None and current[0] == self.agent_id:
                self._lose_claim(target_id)
        elif current[0] == self.agent_id:
            self._announce_claim(target_id)  # we win: tell the rival now

    def _lose_claim(self, target_id: str) -> None:
        """A rival's claim beats ours: stop managing target_id (rule 3)."""
        self._post(
            "RELEASE", target_id, contract_id=self.open_contract_id or "released", reason="CLAIM_LOST"
        )
        self.managed_contracts.pop(target_id, None)
        for key in [k for k in self._contractor_heard if k[0] == target_id]:
            del self._contractor_heard[key]
        self._reopen.discard(target_id)

    def _on_release(self, message: Message) -> None:
        target_id = message.target_id
        entry = self.claims.get(target_id)
        if entry is not None and entry[0] == message.sender_id:
            del self.claims[target_id]
        # A plain release (shortfall unfilled, gave up) leaves awarded work in
        # place; only a manager that lost the claim conflict stands it down.
        held = next(
            (
                c
                for c in self._commitments()
                if c.target_id == target_id and c.manager_id == message.sender_id
            ),
            None,
        )
        if message.reason == "CLAIM_LOST" and self.role == "CONTRACTOR" and held is not None:
            self._record_negotiation(
                {
                    "event": "contract_released",
                    "tick": self._current_logical_tick(),
                    "target_id": target_id,
                    "contractor_id": self.agent_id,
                    "manager_id": message.sender_id,
                }
            )
            if target_id == self.committed_target_id:
                self.committed_target_id = None
                self.committed_weapon_type = None
                self.committed_payload = 0
                self.committed_manager_id = None
                self.committed_contract_id = None
                self._advance()
            else:
                self._tail = [t for t in self._tail if t.target_id != target_id]

    def _release_claim(self, target_id: str) -> None:
        """Give target_id up so anyone may reopen it."""
        if not config.RADIO_CLAIMS:
            self.broker.close_contract(target_id)
            return
        entry = self.claims.get(target_id)
        if entry is not None and entry[0] == self.agent_id:
            del self.claims[target_id]
            self._post("RELEASE", target_id, contract_id=entry[1])

    def _claim_lost_mid_negotiation(self) -> bool:
        if not config.RADIO_CLAIMS or self.managed_target_id is None:
            return False
        entry = self.claims.get(self.managed_target_id)
        return entry is None or entry[0] != self.agent_id

    # --- Phase 62 Part A: contract lifecycle ------------------------------

    def _end_commitment(self, status: str, reason: str) -> None:
        """Tell the manager our commitment ended. Callers clear the fields."""
        if self.committed_target_id is not None:
            self._post_report(self._commitments()[0], status, reason)
        self.committed_manager_id = None
        self.committed_contract_id = None

    def _on_report(self, message: Message) -> None:
        target_id, contractor_id = message.target_id, message.sender_id
        contractors = self.managed_contracts.get(target_id)
        if contractors is None or contractor_id not in contractors:
            return  # not ours, or already written off: late reports are no-ops
        contractors.discard(contractor_id)
        self._contractor_heard.pop((target_id, contractor_id), None)
        self._record_negotiation(
            {
                "event": "report",
                "tick": message.tick,
                "target_id": target_id,
                "contractor_id": contractor_id,
                "status": message.status,
                "reason": message.reason,
                "rounds_expended": message.rounds_expended,
            }
        )
        if message.reason == "DECOMMIT":
            self._handovers[target_id] = self._handovers.get(target_id, 0) + 1
        if message.status != "DONE":
            self._contractor_lost(target_id)

    def _contractor_lost(self, target_id: str) -> None:
        """Re-auction the shortfall now if idle, else let someone else take it."""
        self._remember_identified()
        target = self._identified.get(target_id)
        if target is None or target.hp_remaining <= 0:
            if not self.managed_contracts.get(target_id):
                self.managed_contracts.pop(target_id, None)
            return
        if self._may_manage():
            self._reopen.add(target_id)
        elif not self.managed_contracts.get(target_id):
            self._release_claim(target_id)

    def _time_on_target(self, c: Commitment) -> int | None:
        """The tick we expect to be in release range, for the task we are flying."""
        s = self.situation
        if not config.RELEASE_DECONFLICT or s is None or s.target is None:
            return None
        return s.time_on_target if s.target.target_id == c.target_id else None

    def _lifecycle_tick(self) -> None:
        """Heartbeats out, missed heartbeats in, claim re-announcements."""
        obs = self.latest_observation
        if obs is None:
            return
        now = obs.tick
        period = config.CONTRACT_HEARTBEAT_TICKS
        if config.RADIO_CONTRACT_LIFECYCLE:
            for c in self._commitments() if self.role == "CONTRACTOR" else ():
                if c.manager_id not in (None, self.agent_id) and (now - c.tick) % period == 0:
                    self._post(
                        "HEARTBEAT",
                        c.target_id,
                        receiver_id=str(c.manager_id),
                        contract_id=c.contract_id or "unknown",
                        position=obs.current_position,
                        rounds_committed=c.payload,
                        time_on_target=self._time_on_target(c),
                    )
            limit = period * config.CONTRACT_HEARTBEAT_MISS_LIMIT
            for (target_id, contractor_id), heard in sorted(self._contractor_heard.items()):
                if now - heard <= limit:
                    continue
                del self._contractor_heard[(target_id, contractor_id)]
                contractors = self.managed_contracts.get(target_id)
                if contractors is None or contractor_id not in contractors:
                    continue
                contractors.discard(contractor_id)
                self._record_negotiation(
                    {
                        "event": "heartbeat_lost",
                        "tick": now,
                        "target_id": target_id,
                        "contractor_id": contractor_id,
                    }
                )
                self._contractor_lost(target_id)
        if config.RADIO_CLAIMS:
            for target_id in sorted(self.claims):
                entry = self._live_claim(target_id)
                if entry is not None and entry[0] == self.agent_id and (now - entry[2]) % period == 0 and now != entry[2]:
                    self._announce_claim(target_id)

    def _risk_hash(self, obs: Observation, contacts: list[ThreatContact], *tag: str) -> str:
        return stable_id(
            self.open_contract_id,
            self.managed_target_id,
            obs.tick,
            self._cfp_round,
            "RISK",
            *tag,
            *[c.threat_id for c in contacts],
        )

    async def _publish_risk(
        self, obs: Observation, contacts: list[ThreatContact], context_hash: str
    ) -> None:
        """Phase 45: broadcast the normalized threat set bids are priced against."""
        self._risk_contacts = contacts
        self._risk_context_hash = context_hash
        if self.open_contract_id:
            self._risk_by_contract[self.open_contract_id] = (context_hash, contacts)
        await self.broker.send(
            Message(
                message_id=self._next_stable_id(
                    self.agent_id, self.managed_target_id, obs.tick, "RISK_UPDATE"
                ),
                contract_id=self.open_contract_id,
                tick=obs.tick,
                sender_id=self.agent_id,
                receiver_id=BROADCAST_ID,
                message_type="RISK_UPDATE",
                target_id=self.managed_target_id,
                context_hash=context_hash,
                threat_contacts=[c.model_dump() for c in contacts],
            )
        )

    def _add_self_bid(
        self,
        obs: Observation,
        hp_needed: int,
        contacts: list[ThreatContact],
        context_hash: str,
        tag: str,
    ) -> None:
        """The manager bids on its own auction, priced like any other bidder."""
        self._collected_bids = [b for b in self._collected_bids if b.sender_id != self.agent_id]
        already_committed = (
            self.committed_target_id == self.managed_target_id
            and self.committed_payload > 0
        ) or any(c.target_id == self.managed_target_id for c in self._tail)
        if (
            obs.total_payload_remaining <= 0
            or already_committed
            or not self._can_take_task_now()
        ):
            return
        target = next(
            (
                t
                for t in self.effective_known_targets()
                if t.target_id == self.managed_target_id
            ),
            None,
        )
        if target is None or target.target_id in self._undeliverable:
            return
        proposals = self._proposals(
            obs,
            target,
            hp_needed=hp_needed,
            threat_contacts=contacts,
            context_hash=context_hash,
            remembered=self.remembered_threats(),
        )
        if not proposals:
            return
        best = proposals[0]
        self._collected_bids.append(
            Message(
                message_id=self._next_stable_id(
                    self.agent_id, self.managed_target_id, obs.tick, tag
                ),
                contract_id=self.open_contract_id,
                tick=obs.tick,
                sender_id=self.agent_id,
                receiver_id=self.agent_id,
                message_type="BID",
                target_id=self.managed_target_id,
                payload_offered=best.payload_offered,
                bid_utility=float(best.utility.total),
                weapon_type=best.weapon_type,  # type: ignore[arg-type]
                context_hash=context_hash,
                proposals=[p.model_dump() for p in proposals],
            )
        )
        self._record_negotiation(
            {
                "event": "bid",
                "tick": obs.tick,
                "context_hash": context_hash,
                "contract_id": self.open_contract_id,
                "target_id": self.managed_target_id,
                "bidder_id": self.agent_id,
                "proposal_count": len(proposals),
                "flares_remaining": int(obs.flares_remaining),
                "flare_capacity": int(obs.flare_capacity),
                "best_utility": float(best.utility.total),
                "best_weapon": best.weapon_type,
                "status": "valid",
            }
        )

    async def _normalise(
        self, obs: Observation, hp_needed: int, contacts: list[ThreatContact]
    ) -> bool:
        """Doc 20 §2 steps 2-3: fold in the contacts bidders returned and
        rebroadcast the union. False (no second round) if nobody knew more."""
        known = {c.threat_id for c in contacts}
        extras: list[ThreatContact] = []
        for bid in self._collected_bids:
            if bid.sender_id == self.agent_id:
                continue
            extras += [
                c
                for c in (ThreatContact.model_validate(raw) for raw in bid.threat_contacts)
                if c.threat_id not in known
            ]
        if not extras:
            return False
        union = merge_threat_contacts([*contacts, *extras])
        context_hash = self._risk_hash(obs, union, "NORM")
        await self._publish_risk(obs, union, context_hash)
        self._add_self_bid(obs, hp_needed, union, context_hash, "SELF_REBID")
        self._record_negotiation(
            {
                "event": "normalisation",
                "tick": obs.tick,
                "context_hash": context_hash,
                "contract_id": self.open_contract_id,
                "target_id": self.managed_target_id,
                "added_contact_ids": sorted({c.threat_id for c in extras}),
            }
        )
        return True

    async def _broadcast_cfp_and_collect(self, hp_needed: int) -> None:
        self._cfp_round += 1
        obs = self.latest_observation
        assert obs is not None
        self._collected_bids = []
        contacts = self.known_threat_contacts()
        context_hash = self._risk_hash(obs, contacts)
        await self._publish_risk(obs, contacts, context_hash)
        self._add_self_bid(obs, hp_needed, contacts, context_hash, "SELF_BID")
        # Rounds already in the air are reserved: the CFP asks for the rest.
        raw_hp = self._cfp_raw_hp if config.AUCTION_RESERVATIONS else hp_needed
        cfp = Message(
            message_id=self._next_stable_id(
                self.agent_id, self.managed_target_id, obs.tick, "CFP"
            ),
            contract_id=self.open_contract_id,
            tick=obs.tick,
            sender_id=self.agent_id,
            receiver_id=BROADCAST_ID,
            message_type="CFP",
            target_id=self.managed_target_id,
            hp_remaining=hp_needed,
            raw_hp=raw_hp,
            reserved_hp=max(0, raw_hp - hp_needed),
            context_hash=context_hash,
            threat_contacts=[c.model_dump() for c in contacts],
        )
        await self.broker.send(cfp)
        self._record_negotiation(
            {
                "event": "cfp",
                "tick": obs.tick,
                "context_hash": context_hash,
                "contract_id": self.open_contract_id,
                "target_id": self.managed_target_id,
                "raw_hp": int(raw_hp),
                "unreserved_hp": int(hp_needed),
                "threat_contact_ids": [c.threat_id for c in contacts],
            }
        )
        if not await self._await_bid_window():
            return
        if config.RISK_NORMALISATION_ROUND and await self._normalise(
            obs, hp_needed, contacts
        ):
            if not await self._await_bid_window():
                return
        if self._claim_lost_mid_negotiation():
            await self._abandon_negotiation()
            return
        await self._resolve_contract(hp_needed)

    async def _abandon_negotiation(self) -> None:
        """A rival's claim won while we collected bids: turn every bidder loose."""
        assert self.latest_observation is not None
        for bid in sorted(self._collected_bids, key=lambda b: b.sender_id):
            if bid.sender_id == self.agent_id:
                continue
            await self.broker.send(
                Message(
                    message_id=self._next_stable_id(
                        self.agent_id, self.managed_target_id, self.latest_observation.tick,
                        "REJECT", bid.sender_id,
                    ),
                    contract_id=self.open_contract_id,
                    tick=self.latest_observation.tick,
                    sender_id=self.agent_id,
                    receiver_id=bid.sender_id,
                    message_type="REJECT",
                    target_id=self.managed_target_id,
                )
            )
        self._record_negotiation(
            {
                "event": "claim_lost",
                "tick": self.latest_observation.tick,
                "contract_id": self.open_contract_id,
                "target_id": self.managed_target_id,
            }
        )
        self._collected_bids = []
        self.open_contract_id = None
        self.managed_target_id = None
        if self.role == "MANAGER":
            self.role = "IDLE"

    def _abort_open_management(self) -> None:
        """Release a mid-negotiation claim if the tick wait cancels us."""
        if self.managed_target_id is not None:
            self._release_claim(self.managed_target_id)
            self.open_contract_id = None
            self.managed_target_id = None
        if self.role == "MANAGER":
            self.role = "IDLE"

    async def _resolve_contract(self, hp_needed: int) -> None:
        assert self.latest_observation is not None
        context_hash = self._risk_context_hash or ""
        if self.open_contract_id and self.open_contract_id in self._risk_by_contract:
            context_hash = self._risk_by_contract[self.open_contract_id][0]
        # One bid per bidder: the one priced against the final context if it sent
        # one (a rebid), whatever order the radio delivered them in.
        latest: dict[str, Message] = {}
        for bid in sorted(self._collected_bids, key=lambda b: b.message_id):
            held = latest.get(bid.sender_id)
            if held is None or (bid.context_hash == context_hash) >= (
                held.context_hash == context_hash
            ):
                latest[bid.sender_id] = bid
        collected = [latest[sender] for sender in sorted(latest)]
        proposals = [
            BidProposal.model_validate(raw) for bid in collected for raw in bid.proposals
        ]
        if not self._can_take_task_now():
            # Busy with a task of our own by now: our standing self-bid cannot win.
            proposals = [p for p in proposals if p.bidder_id != self.agent_id]
        raw_hp = self._cfp_raw_hp if config.AUCTION_RESERVATIONS else int(hp_needed)
        award = select_winning_bids(
            proposals,
            AwardContext(
                target_id=str(self.managed_target_id),
                raw_hp=raw_hp,
                reserved_hp=max(0, raw_hp - int(hp_needed)),
                unreserved_hp=int(hp_needed),
                context_hash=context_hash,
                current_tick=int(self.latest_observation.tick),
            ),
        )
        accepted_by_bidder = {p.bidder_id: p for p in award.accepted}
        winner_ids = set(accepted_by_bidder.keys())
        covered_milli = sum(proposal_damage_milli(p) for p in award.accepted)
        need_milli = max(0, int(hp_needed)) * 1000
        if covered_milli >= need_milli:
            remaining = 0
        else:
            remaining = int(math.ceil((need_milli - covered_milli) / 1000.0))

        if not collected:
            # Another round this tick would hear the same silence.
            self._release_claim(self.managed_target_id)
            self._record_negotiation(
                {
                    "event": "no_bids",
                    "tick": self.latest_observation.tick,
                    "context_hash": context_hash,
                    "contract_id": self.open_contract_id,
                    "target_id": self.managed_target_id,
                    "remaining_hp": remaining,
                }
            )
            self._back_off(self.managed_target_id)
            self.open_contract_id = None
            self.managed_target_id = None
            if self.role == "MANAGER":
                self.role = "IDLE"
            return

        if award.accepted:
            self._unserviced_since[self.managed_target_id] = self.latest_observation.tick
            self._record_negotiation(
                {
                    "event": "award",
                    "tick": self.latest_observation.tick,
                    "context_hash": context_hash,
                    "contract_id": self.open_contract_id,
                    "target_id": self.managed_target_id,
                    "accepted": [
                        {
                            "bidder_id": p.bidder_id,
                            "weapon_type": p.weapon_type,
                            "payload_offered": p.payload_offered,
                            "expected_damage_milli": proposal_damage_milli(p),
                            "utility": float(p.utility.total),
                            "risk": float(p.risk.combined),
                            "flares_remaining": int(p.bidder_state.flares_remaining),
                            "flare_capacity": int(p.bidder_state.flare_capacity),
                            "flare_readiness": float(p.bidder_state.flare_readiness),
                        }
                        for p in award.accepted
                    ],
                    "reject_reasons": dict(award.reject_reasons),
                    "low_confidence_coverage": bool(award.low_confidence_coverage),
                    "overkill_milli": int(award.overkill_milli),
                    "covered_milli": int(covered_milli),
                    "raw_need_milli": int(need_milli),
                    "award_score": float(award.award_score),
                }
            )
        for bidder_id, reason in sorted(award.reject_reasons.items()):
            self._record_negotiation(
                {
                    "event": "decline",
                    "tick": self.latest_observation.tick,
                    "context_hash": context_hash,
                    "contract_id": self.open_contract_id,
                    "target_id": self.managed_target_id,
                    "bidder_id": bidder_id,
                    "reason": reason,
                }
            )

        for bid in sorted(
            collected, key=lambda b: (-(b.bid_utility or 0.0), b.sender_id)
        ):
            winner = accepted_by_bidder.get(bid.sender_id)
            if bid.sender_id == self.agent_id:
                if winner is not None:
                    self._commit(
                        self.managed_target_id,
                        winner.payload_offered,
                        winner.weapon_type,
                        manager_id=self.agent_id,
                        contract_id=self.open_contract_id,
                        handovers=self._handovers.get(self.managed_target_id, 0),
                    )
                continue
            decision = "ACCEPT" if winner is not None else "REJECT"
            if decision == "ACCEPT":
                self.managed_contracts.setdefault(self.managed_target_id, set()).add(
                    bid.sender_id
                )
                if config.RADIO_CONTRACT_LIFECYCLE:
                    # The first heartbeat leaves a latency after the ACCEPT lands.
                    self._contractor_heard[(self.managed_target_id, bid.sender_id)] = (
                        self.latest_observation.tick + self.broker.latency_ticks
                    )
            await self.broker.send(
                Message(
                    message_id=self._next_stable_id(
                        self.agent_id,
                        self.managed_target_id,
                        self.latest_observation.tick,
                        decision,
                        bid.sender_id,
                    ),
                    contract_id=self.open_contract_id,
                    tick=self.latest_observation.tick,
                    sender_id=self.agent_id,
                    receiver_id=bid.sender_id,
                    message_type=decision,
                    target_id=self.managed_target_id,
                    payload_offered=winner.payload_offered if winner is not None else None,
                    weapon_type=winner.weapon_type if winner is not None else None,  # type: ignore[arg-type]
                    handovers=self._handovers.get(self.managed_target_id, 0),
                )
            )

        if remaining > 0 and self._cfp_round < MAX_CFP_ROUNDS:
            await self._broadcast_cfp_and_collect(remaining)
            return

        if remaining > 0:
            self._release_claim(self.managed_target_id)
            self._record_negotiation(
                {
                    "event": "reservation_release",
                    "tick": self.latest_observation.tick,
                    "context_hash": context_hash,
                    "contract_id": self.open_contract_id,
                    "target_id": self.managed_target_id,
                    "reason": "UNCOVERED_SHORTFALL",
                    "remaining_hp": remaining,
                }
            )
            self._back_off(self.managed_target_id)
        self.open_contract_id = None
        self.managed_target_id = None
        if self.role == "MANAGER":
            self.role = "IDLE"

    async def _maybe_bid(self, cfp: Message) -> None:
        obs = self.latest_observation
        if obs is None or not self._can_bid():
            return
        queued = self.role == "CONTRACTOR"  # a bid for a longer queue
        if queued and not self._has_room() and not config.DECOMMITMENT:
            return
        if not queued and obs.total_payload_remaining <= 0:
            return
        if cfp.hp_remaining is None or cfp.hp_remaining <= 0:
            return
        if cfp.target_id in self._undeliverable:
            return
        if any(c.target_id == cfp.target_id for c in self._commitments()):
            return
        if (
            cfp.target_id in self._decommitted_at
            and obs.tick - self._decommitted_at[cfp.target_id] < config.DECOMMIT_COOLDOWN_TICKS
        ):
            return
        target = next(
            (t for t in self.effective_known_targets() if t.target_id == cfp.target_id),
            None,
        )
        if target is None or target.hp_remaining <= 0:
            return
        contacts = list(self._risk_contacts)
        context_hash = self._risk_context_hash or ""
        if cfp.contract_id and cfp.contract_id in self._risk_by_contract:
            context_hash, contacts = self._risk_by_contract[cfp.contract_id]
        if cfp.threat_contacts:
            contacts = [
                ThreatContact.model_validate(c) for c in cfp.threat_contacts
            ]
            context_hash = cfp.context_hash or context_hash
        if cfp.contract_id:
            self._risk_by_contract[cfp.contract_id] = (context_hash, contacts)
        known = {c.threat_id for c in contacts}
        # Doc 20 §2 step 2: tell the manager what its CFP lacked.
        extras = (
            [c for c in self.remembered_threats() if c.threat_id not in known]
            if config.RISK_NORMALISATION_ROUND
            else []
        )
        if queued and not (
            self._has_room()
            and self._proposals(
                obs, target, hp_needed=int(cfp.hp_remaining), threat_contacts=contacts,
                context_hash=context_hash, remembered=self.remembered_threats(),
            )
        ):
            # No room or no free rounds: a clearly better task may displace a held one.
            if not self._decommit_for(obs, target, int(cfp.hp_remaining), contacts, context_hash):
                return
            queued = self.role == "CONTRACTOR"
        # Claim the role before the first await so a second CFP cannot also win us.
        if queued:
            self._queue_bid_since = obs.tick
        else:
            self.role = "CONTRACTOR_PENDING"
            self.pending_bid_since_tick = obs.tick
        self._pending_bid = (
            str(cfp.contract_id), cfp.target_id, int(cfp.hp_remaining),
            cfp.sender_id, context_hash,
        )
        if not await self._send_bid(
            cfp.contract_id, target, int(cfp.hp_remaining), cfp.sender_id,
            contacts, context_hash, "BID", extras,
        ):
            if queued:
                self._queue_bid_since = None
            else:
                self.role = "IDLE"
                self.pending_bid_since_tick = None

    async def _send_bid(
        self,
        contract_id: str | None,
        target: TargetInfo,
        hp_needed: int,
        manager_id: str,
        contacts: list[ThreatContact],
        context_hash: str,
        tag: str,
        extras: list[ThreatContact],
    ) -> bool:
        obs = self.latest_observation
        assert obs is not None
        proposals = self._proposals(
            obs,
            target,
            hp_needed=hp_needed,
            threat_contacts=contacts,
            context_hash=context_hash,
            remembered=self.remembered_threats(),
        )
        if not proposals:
            return False
        best = proposals[0]
        covered_by = (
            sorted(c.threat_id for c in self._covering(target, self._site_threats()))
            if config.TASK_PRECEDENCE
            else []
        )
        await self.broker.send(
            Message(
                message_id=self._next_stable_id(
                    self.agent_id, target.target_id, obs.tick, tag
                ),
                contract_id=contract_id,
                tick=obs.tick,
                sender_id=self.agent_id,
                receiver_id=manager_id,
                message_type="BID",
                target_id=target.target_id,
                payload_offered=best.payload_offered,
                bid_utility=float(best.utility.total),
                weapon_type=best.weapon_type,  # type: ignore[arg-type]
                context_hash=context_hash,
                threat_contacts=[c.model_dump() for c in extras],
                proposals=[p.model_dump() for p in proposals],
                covered_by=covered_by,
            )
        )
        event = {
            "event": "bid",
            "tick": obs.tick,
            "context_hash": context_hash,
            "contract_id": contract_id,
            "target_id": target.target_id,
            "bidder_id": self.agent_id,
            "proposal_count": len(proposals),
            "flares_remaining": int(obs.flares_remaining),
            "flare_capacity": int(obs.flare_capacity),
            "best_utility": float(best.utility.total),
            "best_weapon": best.weapon_type,
            "status": "valid",
        }
        if covered_by:
            event["covered_by"] = covered_by
        self._record_negotiation(event)
        return True

    async def _reprice(self, context_hash: str, contacts: list[ThreatContact]) -> None:
        """Doc 20 §2 step 4: the manager rebroadcast the union; bid again once."""
        assert self._pending_bid is not None
        contract_id, target_id, hp_needed, manager_id, _old = self._pending_bid
        target = next(
            (t for t in self.effective_known_targets() if t.target_id == target_id), None
        )
        if target is None or target.hp_remaining <= 0:
            return
        self._pending_bid = (contract_id, target_id, hp_needed, manager_id, context_hash)
        await self._send_bid(
            contract_id, target, hp_needed, manager_id, contacts, context_hash, "REBID", []
        )

    def _commit(
        self,
        target_id: str,
        payload_offered: int,
        weapon_type: str | None,
        *,
        manager_id: str | None = None,
        contract_id: str | None = None,
        handovers: int = 0,
    ) -> None:
        obs = self.latest_observation
        if config.MULTI_TASK_COMMITMENT and self.committed_target_id is not None:
            self._queue_bid_since = None
            self._enqueue(
                Commitment(
                    target_id, payload_offered, weapon_type, manager_id, contract_id,
                    payload_offered, obs.tick if obs is not None else 0,
                    obs.payload.get(weapon_type or "", 0) if obs is not None else 0,
                    handovers,
                )
            )
            return
        self._head_handovers = handovers
        self.role = "CONTRACTOR"
        self.committed_target_id = target_id
        self.committed_payload = payload_offered
        self.committed_weapon_type = weapon_type
        self.pending_bid_since_tick = None
        self.committed_manager_id = manager_id
        self.committed_contract_id = contract_id
        self._committed_rounds = payload_offered
        obs = self.latest_observation
        self._commit_tick = obs.tick if obs is not None else 0
        self._commit_stock = obs.payload.get(weapon_type or "", 0) if obs is not None else 0

    def check_pending_bid_timeout(self) -> None:
        """Self-heal a CONTRACTOR_PENDING bid that's been waiting too long for a
        decision — the only realistic cause is ACCEPT/REJECT dropped by jamming.
        Mirrors CONTRACT_CLAIM_TTL_TICKS (Phase 9 Part D)."""
        obs = self.latest_observation
        queued = self._queue_bid_since is not None and self.role == "CONTRACTOR"
        if not queued and (
            self.role != "CONTRACTOR_PENDING" or self.pending_bid_since_tick is None
        ):
            return
        since = self._queue_bid_since if queued else self.pending_bid_since_tick
        # With latency, the decision arrives a whole bid window plus a hop later.
        ttl = config.CONTRACTOR_PENDING_TTL_TICKS
        if self.broker.latency_ticks > 0:
            ttl += self._bid_window_ticks() + self.broker.latency_ticks
            if config.RISK_NORMALISATION_ROUND:
                ttl += self._bid_window_ticks()
        if obs is not None and obs.tick - since > ttl:
            if queued:
                self._queue_bid_since = None
            else:
                self.role = "IDLE"
                self.pending_bid_since_tick = None

    def check_contract_progress(self) -> None:
        """Drop a commitment that is going nowhere (Phase 59 watchdog).

        Progress is a new closest approach to the target or a weapon of the
        committed type actually leaving the rail; ``committed_payload`` is not
        evidence, since it counts down even when the world refuses a release.
        """
        self._lifecycle_tick()
        obs = self.latest_observation
        if self._tail and obs is not None:
            self._prune_for_fuel(obs)
        self._remember_identified()
        target = self._identified.get(self.committed_target_id or "")
        if self.role != "CONTRACTOR" or obs is None or target is None:
            self._progress = None
            return
        distance = math.dist(obs.current_position, target.position)
        stock = obs.payload.get(self.committed_weapon_type or "", 0)
        last = self._progress
        if (
            last is None
            or last[0] != self.committed_target_id
            or distance < last[2]
            or stock < last[3]
        ):
            self._progress = (self.committed_target_id, obs.tick, distance, stock)
            return
        if obs.tick - last[1] < config.CONTRACT_PROGRESS_TTL_TICKS:
            return
        target_id = self.committed_target_id
        # Registry mode closes the manager's claim too; with Part B only our own.
        self._release_claim(target_id)
        self._record_negotiation(
            {
                "event": "contract_abandoned",
                "tick": obs.tick,
                "target_id": target_id,
                "contractor_id": self.agent_id,
                "weapon_type": self.committed_weapon_type,
                "reason": "NO_PROGRESS",
            }
        )
        self._end_commitment("ABORTED", "NO_PROGRESS")
        self.committed_target_id = None
        self.committed_weapon_type = None
        self.committed_payload = 0
        self._advance()
        # ponytail: permanent per jet; forget it on a payload change if one ever matters.
        self._undeliverable.add(target_id)

    async def notify_contractor_lost(self, contractor_id: str, target_id: str) -> None:
        """Called by the Bridge when a jet this agent accepted as a contractor
        for target_id has just been destroyed. Re-opens bidding for whatever
        shortfall remains, reusing the existing re-negotiation machinery."""
        contractors = self.managed_contracts.get(target_id)
        if contractors is None or contractor_id not in contractors:
            return  # not our contract, or already handled
        contractors.discard(contractor_id)

        target = next(
            (t for t in self.effective_known_targets() if t.target_id == target_id),
            None,
        )
        if target is None or target.hp_remaining <= 0:
            self.managed_contracts.pop(target_id, None)
            return  # target already destroyed — nothing to re-task

        if not self._may_manage():
            return  # busy; do not force-interrupt (Phase 8 scope)
        if self._need(target) <= 0:
            return  # rounds already in the air cover what is left

        self._enter_management()
        self.managed_target_id = target_id
        obs = self.latest_observation
        tick = obs.tick if obs is not None else 0
        self.open_contract_id = self._next_stable_id(
            self.agent_id, target_id, tick, "REOPEN"
        )
        self._cfp_round = 0
        self._cfp_raw_hp = target.hp_remaining
        await self._broadcast_cfp_and_collect(self._need(target))

    def begin_rtb(self, reason: str = "BINGO") -> None:
        """Called once, the tick bingo fuel is first crossed. Idempotent — a
        second call is a no-op so the Bridge cannot double-abort a claim."""
        if self.role == "RTB":
            return
        if self.role == "MANAGER" or self.managed_target_id is not None:
            self._abort_open_management()
        for c in self._tail:
            self._post_report(c, "ABORTED", f"RTB_{reason}")
        self._tail = []
        self._queue_bid_since = None
        if self.committed_target_id is not None:
            self._end_commitment("ABORTED", f"RTB_{reason}")
        if (
            reason == "MISSION_COMPLETE"
            and config.RADIO_MISSION_BY_KNOWLEDGE
            and not self._mission_complete_heard
        ):
            self._post("MISSION_COMPLETE", "MISSION")
        self.role = "RTB"
        self.rtb_reason = reason
        self.committed_target_id = None
        self.committed_weapon_type = None

    def _can_deliver(self, obs: Observation, target: TargetInfo) -> bool:
        return (
            target.target_id not in self._undeliverable
            and compute_bid(obs, target) is not None
        )

    def _can_damage_a_known_target(self, obs: Observation) -> bool:
        return any(
            t.hp_remaining > 0 and self._can_deliver(obs, t)
            for t in self.effective_known_targets()
        )

    def _hunt_positions(self, obs: Observation) -> list[tuple[float, float]]:
        """Briefed subjects worth flying to. Unidentified ones first (they may
        be ones we can hit; known ones are auctioned wherever we are), else
        identified ones within reach of our weapons."""
        return self._hunt(obs)[0]

    def _remember_identified(self) -> None:
        # Identification outlives world_view's TTL: a target's type does not
        # change, and forgetting it makes the hunt flip between two waypoints.
        for target_id, (info, _tick) in self.world_view.items():
            previous = self._identified.get(target_id)
            # A launcher that drove away is a new shot, not a dead contract.
            if previous is not None and math.dist(previous.position, info.position) >= 1.0:
                self._undeliverable.discard(target_id)
            self._identified[target_id] = info

    def _hunt(self, obs: Observation) -> tuple[list[tuple[float, float]], bool]:
        """(_hunt_positions, whether they are still unidentified)."""
        self._remember_identified()
        live = [t for t in self._identified.values() if t.hp_remaining > 0]
        unidentified, reachable = [], []
        for target_id, info in self._identified.items():
            if target_id in self._brief_anchor or info.hp_remaining <= 0:
                continue
            for xy in self._briefed_seek(obs):
                if math.dist(xy, info.position) <= 1.0:
                    self._brief_anchor[target_id] = xy
                    break
        for xy in self._briefed_seek(obs):
            known = [t for t in live if math.dist(xy, t.position) <= 1.0]
            if not known:
                # The briefed site moved; search its last known position instead.
                moved = next(
                    (
                        t
                        for t in live
                        if self._brief_anchor.get(t.target_id) == xy
                        and math.dist(xy, t.position) > 1.0
                    ),
                    None,
                )
                if moved is not None:
                    unidentified.append(moved.position)
                    continue
                unidentified.append(xy)
            elif any(self._can_deliver(obs, t) for t in known):
                reachable.append(xy)
        return (unidentified, True) if unidentified else (reachable, False)

    def winchester(self) -> bool:
        """Uncommitted, and nothing aboard can hurt any target known alive."""
        obs = self.latest_observation
        if obs is None or self.role != "IDLE" or self.committed_target_id is not None:
            return False
        if obs.total_payload_remaining <= 0:
            return True
        if self._hunt_positions(obs) or self._can_damage_a_known_target(obs):
            return False
        # Every briefed subject is identified and out of reach, or (no brief)
        # every target we know of is.
        return bool(self._briefed_seek(obs)) or any(
            t.hp_remaining > 0 for t in self.effective_known_targets()
        )

    # --- Phase 62 Part D: mission complete by knowledge -------------------

    def _believed_dead(self, subject_id: str) -> bool:
        info = self._identified.get(subject_id)
        if info is None:
            entry = self.world_view.get(subject_id)
            info = entry[0] if entry is not None else None
        return info is not None and info.hp_remaining <= 0

    def _briefed_seek(self, obs: Observation) -> list[tuple[float, float]]:
        """Brief waypoints for subjects this jet does not know to be dead.

        Without Part D the world already dropped the dead ones (ground truth).
        """
        if not obs.briefed_subject_ids:
            return obs.briefed_seek_positions
        return [
            xy
            for sid, xy in zip(obs.briefed_subject_ids, obs.briefed_seek_positions)
            if not self._believed_dead(sid)
        ]

    def mission_complete(self) -> bool:
        """Every briefed DESTROY subject is dead as far as we know, or we were told."""
        obs = self.latest_observation
        if not config.RADIO_MISSION_BY_KNOWLEDGE or obs is None or self.role == "RTB":
            return False
        if self._mission_complete_heard:
            return True
        self._remember_identified()
        return bool(obs.briefed_subject_ids) and not self._briefed_seek(obs)

    def cancel_winchester(self) -> bool:
        """A winchester RTB turns back when a target it can damage shows up."""
        obs = self.latest_observation
        if (
            obs is None
            or self.role != "RTB"
            or self.rtb_reason != "WINCHESTER"
            or not self._can_damage_a_known_target(obs)
        ):
            return False
        self.role = "IDLE"
        self.rtb_reason = None
        return True

    def _planner(self, obs: Observation) -> RoutePlanner | None:
        """The route planner for what this jet knows of the threats, if routing is on."""
        if not config.ROUTE_PLANNING:
            return None
        return route_planner(obs, self.known_threat_contacts())

    def steer(
        self, obs: Observation, goal: tuple[float, float]
    ) -> tuple[tuple[float, float], bool]:
        """(point to fly at, whether that is ``goal`` itself) on the way to ``goal``:
        the next waypoint of a route around known threats. A route is re-planned
        when the goal moves or the threat picture changes, not every tick."""
        planner = self._planner(obs)
        if planner is None:
            self._route = None
            return goal, True
        route = self._route
        if route is None or route[1] is not planner or math.dist(route[0], goal) >= 1.0:
            route = self._route = (goal, planner, planner.waypoints(obs.current_position, goal))
            self.route_replans += 1
        points = route[2]
        frame = config.JET_FRAME_CATALOG[obs.frame_type]
        turn_radius = frame.max_speed / math.radians(frame.turn_rate_deg_per_tick)
        reach = max(frame.max_speed, 0.5 * turn_radius)
        # A waypoint inside the turning circle and off the nose cannot be reached by
        # turning (the jet would orbit it): count it as passed.
        while len(points) > 1:
            distance = math.dist(obs.current_position, points[0])
            behind = distance <= 2.0 * turn_radius and angular_distance(
                obs.current_heading, bearing_to(obs.current_position, points[0])
            ) > 90.0
            if distance > reach and not behind:
                break
            points.pop(0)
        return points[0], len(points) == 1

    def _distance_home(self, obs: Observation) -> float:
        """Straight line home, or the length of the route planned around known threats."""
        planner = self._planner(obs)
        if planner is None:
            return math.dist(obs.current_position, obs.home_base)
        cell = (
            int(obs.current_position[0] // planner.cell),
            int(obs.current_position[1] // planner.cell),
        )
        held = self._home_distance
        if held is None or held[0] is not planner or held[1] != cell:
            length = planner.length(obs.current_position, obs.home_base)
            held = self._home_distance = (planner, cell, length)
        return held[2]

    def bingo_fuel_reached(self) -> bool:
        obs = self.latest_observation
        if obs is None or self.role == "RTB":
            return False
        frame = config.JET_FRAME_CATALOG[obs.frame_type]
        per_unit = frame.fuel_burn_per_tick / frame.max_speed * config.RTB_FUEL_SAFETY_MARGIN
        straight = math.dist(obs.current_position, obs.home_base)
        if obs.fuel <= straight * per_unit:
            return True
        # Plan the way home only when a detour could matter (see tour_fuel_ok).
        home_only = (
            obs.fuel <= straight * per_unit * config.ROUTE_DETOUR_BOUND
            and obs.fuel <= self._distance_home(obs) * per_unit
        )
        if not home_only and obs.fuel > straight * per_unit:
            return False
        # Phase 69 Part C: stay if one more known target still fits with the trip home.
        for target in self.effective_known_targets():
            if target.hp_remaining <= 0 or not self._can_deliver(obs, target):
                continue
            if tour_fuel_ok(obs, [tuple(target.position)], self._planner(obs)):
                return False
        return True

    def _select_defensive_threat(
        self, obs: Observation
    ) -> InboundThreat | None:
        """Deterministic priority: shortest ETTI, then defendable guidance, then id."""
        threats = list(obs.inbound_threats)
        if not threats:
            return None

        def _can_defend(t: InboundThreat) -> bool:
            if t.guidance == "INFRARED":
                return obs.flares_remaining > 0 and obs.flare_cooldown_remaining <= 0
            if t.guidance == "RADAR":
                return obs.radar_warning_receiver
            return False

        threats.sort(
            key=lambda t: (
                float(t.estimated_time_to_impact),
                0 if _can_defend(t) else 1,
                t.missile_id,
            )
        )
        return threats[0]

    def _cruise_altitude(self, obs: Observation) -> float:
        """Transit/egress altitude (tactical band, see ``transit_altitude``)."""
        guns = (
            nearby_guns(obs, self.remembered_threats()) if config.THREAT_MEMORY else ()
        )
        return transit_altitude(obs, self.effective_known_targets(), guns)

    def _run_in_altitude(
        self, obs: Observation, weapon: config.WeaponSpec, distance: float
    ) -> float:
        """Stay at transit, then descend just in time to release at the target."""
        transit = self._cruise_altitude(obs)
        attack = attack_altitude(weapon, transit)
        if attack >= transit:
            return transit
        frame = config.JET_FRAME_CATALOG[obs.frame_type]
        # Flown descent: nose over, then sink at the pitch-limited rate.
        descent_ticks = math.ceil(
            max(0.0, obs.current_altitude - attack) / climb_rate(frame)
        ) + pitch_lag_ticks(frame)
        start = weapon.range + frame.max_speed * (descent_ticks + 2)
        return attack if distance <= start else transit

    def _with_defense(self, intent: ActionIntent, obs: Observation) -> ActionIntent:
        """Attach FLARE/NOTCH alongside the primary task intent when threatened.

        Low-fuel / RTB jets still defend before continuing home. Strike
        fighters/interceptors whose evasion already nullifies SAM_RADAR
        damage skip notching so PoC routes stay near-optimal; bombers and
        low-evasion frames still notch imminent radar threats.

        Phase 53: when NOTCH is active, keep pitch level and do not command
        an explicit roll — yaw + speed remain the Phase 39 notch authority.
        """
        threat = self._select_defensive_threat(obs)
        if threat is None:
            return intent
        data = intent.model_dump()
        if (
            threat.guidance == "INFRARED"
            and obs.flares_remaining > 0
            and obs.flare_cooldown_remaining <= 0
        ):
            data["countermeasure_action"] = "FLARE"
            data["defensive_threat_id"] = threat.missile_id
        if threat.guidance == "RADAR" and obs.radar_warning_receiver:
            evasion = config.JET_FRAME_CATALOG[obs.frame_type].evasion_bonus
            sam_damage = config.WEAPON_CATALOG["SAM_RADAR"].damage_per_hit
            needs_notch = evasion < sam_damage and threat.estimated_time_to_impact <= 3.0
            if needs_notch:
                data["maneuver_defense"] = "NOTCH"
                data["defensive_threat_id"] = threat.missile_id
                data["desired_heading"] = (threat.estimated_bearing + 90.0) % 360.0
                data["desired_pitch_deg"] = 0.0
                data["desired_roll_deg"] = None
        return ActionIntent(**data)

    def _hold_silent_agm88(self, obs: Observation, target: TargetInfo) -> bool:
        """True while an AGM-88 contractor should keep waiting for a silent SAM."""
        sensed = any(t.target_id == target.target_id for t in obs.known_targets)
        if (
            not self.sam_emission_control
            or self.committed_weapon_type != "AGM88"
            or target.target_type != "SAM_SITE"
            or sensed
        ):
            self._silent_since = None
            return True
        if self._silent_since is None:
            self._silent_since = obs.tick
        return obs.tick - self._silent_since < 12

    def _live_commitment(self, obs: Observation) -> TargetInfo | None:
        """The target of the head commitment, ending those that cannot go on
        (and moving to the next) until one can or none is left."""
        while self.committed_target_id is not None:
            # The contact can expire from world_view on the way in; keep flying to
            # where it was (the strike itself still needs a direct sensor contact).
            self._remember_identified()
            target = next(
                (
                    t
                    for t in self.effective_known_targets()
                    if t.target_id == self.committed_target_id
                ),
                self._identified.get(self.committed_target_id),
            )
            if not (
                target is None
                or target.hp_remaining <= 0
                or self.committed_payload <= 0
                or self.committed_weapon_type is None
                or not release_reachable(
                    config.WEAPON_CATALOG[self.committed_weapon_type],
                    target.min_overflight_altitude,
                )
            ):
                if self._hold_silent_agm88(obs, target):
                    return target
                self._release_claim(target.target_id)
                self._end_commitment("ABORTED", "SILENT_RADAR")
                self.committed_target_id = None
                self.committed_weapon_type = None
                self.committed_payload = 0
                self._advance()
                continue
            self._silent_since = None
            if (
                target is not None
                and target.hp_remaining > 0
                and self.committed_weapon_type is not None
                and (
                    self.committed_payload > 0
                    or obs.payload.get(self.committed_weapon_type, 0) >= self._commit_stock
                )
            ):
                # The overflight floor rose above the release ceiling mid-run,
                # or every strike was refused by the world.
                self._undeliverable.add(target.target_id)
                self._release_claim(target.target_id)
                self._end_commitment("FAILED", "RELEASE_UNREACHABLE")
            elif target is not None and target.hp_remaining <= 0:
                self._end_commitment("DONE", "TARGET_DESTROYED")
            else:
                self._end_commitment("FAILED", "ROUNDS_EXPENDED")
            self.committed_target_id = None
            self.committed_weapon_type = None
            self._advance()
        return None

    def decide_intent(self) -> ActionIntent:
        """Pure function of current state + latest_observation. Phase 4's
        Bridge calls this once per tick per agent to get its next ActionIntent.

        Phase 65: the first applicable behaviour (``wraithnet.behaviours``)
        flies the tick; defence rides on top of whichever it was."""
        obs = self.latest_observation
        assert obs is not None
        target = None if self.role == "RTB" else self._live_commitment(obs)
        self.situation = Situation(self, obs, self._cruise_altitude(obs), target)
        behaviour = next(b for b in BEHAVIOURS if b.applies(self.situation))
        self.behaviour = behaviour.name
        return self._with_defense(behaviour.intent(self.situation), obs)

    def _open_order(self, target: TargetInfo) -> tuple:
        """Required first, then objective priority, oldest unserviced, target id."""
        return (
            not target.objective_required,
            -target.objective_priority,
            self._unserviced_since.get(target.target_id, 0),
            target.target_id,
        )

    async def scan_and_negotiate(self) -> None:
        """Call once per tick when IDLE: look for an unclaimed, live target and
        try to manage it.

        Deliberate deviation from Phase 6 Part D.5: jets carrying payload but
        nothing suitable for a target skip it here (a JDAM-only jet must not
        burn the full multi-round CFP timeout on a MOBILE_RADAR). Zero-payload
        jets may still become pure coordinators (see tie-break tests). Agents
        with the wrong weapon type cannot coordinate via this scan path —
        ``try_become_manager`` itself stays unfiltered for direct callers.

        Uses ``effective_known_targets()`` so Fog-of-War memory/relay contacts
        count as awareness for management and bidding decisions.
        """
        if not self._may_manage() or self.latest_observation is None:
            return
        obs = self.latest_observation
        view = self._bid_view(obs) if self.committed_target_id is not None else obs
        if self._reopen:
            self._remember_identified()
        for target_id in sorted(self._reopen):
            target = self._identified.get(target_id)
            if target is None or target.hp_remaining <= 0:
                self._reopen.discard(target_id)
                continue
            claim = self._live_claim(target_id) if config.RADIO_CLAIMS else None
            if claim is not None and claim[0] != self.agent_id:
                self._reopen.discard(target_id)
                continue  # someone else took it over meanwhile
            need = self._need(target)
            if need <= 0:
                continue  # in-flight rounds cover it; stay queued in case they miss
            self._reopen.discard(target_id)
            self._enter_management()
            self.managed_target_id = target_id
            self.open_contract_id = self._next_stable_id(
                self.agent_id, target_id, obs.tick, "REOPEN"
            )
            if config.RADIO_CLAIMS and claim is None:
                self.claims[target_id] = (self.agent_id, self.open_contract_id, obs.tick, obs.tick)
                self._announce_claim(target_id)
            self._cfp_round = 0
            self._cfp_raw_hp = target.hp_remaining
            await self._broadcast_cfp_and_collect(need)
            return
        targets = self.effective_known_targets()
        if config.TARGET_ORDERING:
            targets = sorted(targets, key=self._open_order)
        covering: dict[str, list[ThreatContact]] = {}
        if config.TASK_PRECEDENCE:
            sites = self._site_threats()
            covering = {t.target_id: self._covering(t, sites) for t in targets}
            # Stable: uncovered targets first, the rest of the order as it was.
            targets = sorted(targets, key=lambda t: bool(covering[t.target_id]))
        held = {c.target_id for c in self._commitments()}
        for target in targets:
            if target.hp_remaining <= 0 or target.target_id in held:
                continue
            if covering.get(target.target_id) and self._precedence_defers(
                target, covering[target.target_id], obs
            ):
                continue
            # Live claim check: Observation.claimed is a tick-start snapshot and
            # can be stale when multiple IDLE agents scan concurrently.
            if target.claimed or self._is_claimed(target.target_id):
                continue
            if target.target_id in self._undeliverable or self._backing_off(
                target.target_id
            ):
                continue
            if (
                view.total_payload_remaining > 0
                and compute_bid(view, target) is None
            ):
                continue
            won = await self.try_become_manager(target)
            if won:
                return
