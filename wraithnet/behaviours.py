"""Phase 65 Part A: what a jet does each tick, as small named behaviours.

``BEHAVIOURS`` is a fixed priority list. Each behaviour decides from a
``Situation`` (the jet and its observation, with the geometry worked out once)
whether it applies and what intent it flies. The ``applies`` tests exclude each
other, so exactly one behaviour applies per tick; the dispatcher in
``JetAgentRuntime.decide_intent`` takes the first and records the overlap.
"""

from __future__ import annotations

import math
from functools import cached_property

from wraithnet import config
from wraithnet.bid_schemas import ThreatContact
from wraithnet.geometry import angular_distance, bearing_to, is_in_firing_arc
from wraithnet.schemas import ActionIntent, Observation, TargetInfo
from wraithnet.weapons_release import (
    needed_attitude_for_release,
    release_attitude_ok,
    weapon_has_attitude_envelope,
)


class Situation:
    """One jet's tick. ``target`` is its live commitment (None when RTB or free)."""

    def __init__(
        self, agent, obs: Observation, cruise_alt: float, target: TargetInfo | None
    ) -> None:
        self.agent = agent
        self.role = agent.role
        self.obs = obs
        self.cruise_alt = cruise_alt
        self.target = target

    def steer(self, goal: tuple[float, float]) -> tuple[tuple[float, float], bool]:
        """Where to fly on the way to ``goal`` (Part B), and whether it is ``goal``."""
        return self.agent.steer(self.obs, goal)

    def intent(self, action_type: str, **fields) -> ActionIntent:
        return ActionIntent(
            agent_id=self.agent.agent_id,
            tick=self.obs.tick,
            action_type=action_type,
            **fields,
        )

    @cached_property
    def frame(self) -> config.JetFrameSpec:
        return config.JET_FRAME_CATALOG[self.obs.frame_type]

    @cached_property
    def turn_radius(self) -> float:
        return self.frame.max_speed / math.radians(self.frame.turn_rate_deg_per_tick)

    # --- free flight: no commitment ---------------------------------------

    @property
    def free(self) -> bool:
        return self.role != "RTB" and self.target is None

    @cached_property
    def waypoints(self) -> list[tuple[float, float]]:
        return self.agent._hunt(self.obs)[0] if self.free else []

    @cached_property
    def nearest(self) -> tuple[float, float]:
        return min(self.waypoints, key=lambda p: math.dist(self.obs.current_position, p))

    @cached_property
    def orbit_radius(self) -> float:
        return config.LOITER_RADIUS_TURN_RADII * self.turn_radius

    @cached_property
    def on_station(self) -> bool:
        """Close to the nearest brief position and free to circle it."""
        agent, obs = self.agent, self.obs
        distance = math.dist(obs.current_position, self.nearest)
        if distance <= self.orbit_radius / config.LOITER_RADIUS_TURN_RADII:
            agent._overflown.add(self.nearest)
        # Terrain can hide a target from the orbit: overfly first, and again
        # whenever a contact is needed to open an auction on it.
        in_contact = any(
            math.dist(self.nearest, info.position) <= 1.0
            for info, _tick in agent.world_view.values()
        )
        needs_contact = any(
            t.hp_remaining > 0
            and math.dist(self.nearest, t.position) <= 1.0
            and agent._can_deliver(obs, t)
            and not agent._is_claimed(t.target_id)
            and not agent._backing_off(t.target_id)
            for t in agent._identified.values()
        )
        return distance <= 1.5 * self.orbit_radius and (
            in_contact or (self.nearest in agent._overflown and not needs_contact)
        )

    # --- committed flight: run-in and release -----------------------------

    @cached_property
    def distance(self) -> float:
        return math.dist(self.obs.current_position, self.target.position)

    @cached_property
    def weapon(self) -> config.WeaponSpec:
        return config.WEAPON_CATALOG[self.agent.committed_weapon_type]

    @cached_property
    def bearing(self) -> float:
        return bearing_to(self.obs.current_position, self.target.position)

    @cached_property
    def run_in_alt(self) -> float:
        return self.agent._run_in_altitude(self.obs, self.weapon, self.distance)

    @cached_property
    def delivery(self):
        """The attitude a gated weapon needs to release, else None."""
        if not weapon_has_attitude_envelope(self.weapon):
            return None
        return needed_attitude_for_release(
            self.weapon, self.obs.current_pitch_deg, self.obs.current_roll_deg
        )

    @cached_property
    def lined_up(self) -> bool:
        """In range of a target it senses now. A memory-only target is never struck."""
        return (
            self.distance <= self.weapon.range
            and any(t.target_id == self.target.target_id for t in self.obs.known_targets)
        )

    @cached_property
    def in_arc(self) -> bool:
        return is_in_firing_arc(
            self.obs.current_heading,
            self.obs.current_position,
            self.target.position,
            self.weapon.firing_arc_deg,
        )

    @cached_property
    def attitude_ok(self) -> bool:
        return release_attitude_ok(
            self.weapon,
            pitch_deg=self.obs.current_pitch_deg,
            roll_deg=self.obs.current_roll_deg,
            altitude=self.obs.current_altitude,
        )[0]

    @property
    def can_release(self) -> bool:
        return self.lined_up and self.in_arc and self.attitude_ok

    # --- cooperation (Phase 65 Part C) -------------------------------------

    @cached_property
    def time_on_target(self) -> int:
        """The tick this jet expects to be in release range."""
        legs = max(0.0, self.distance - self.weapon.range)
        return self.obs.tick + math.ceil(legs / self.frame.max_speed)

    @cached_property
    def defer_release(self) -> bool:
        """Rounds in flight already cover the target and a peer is due on it first."""
        agent, target = self.agent, self.target
        if not config.RELEASE_DECONFLICT or target.unreserved_hp != 0:
            return False
        if agent.held_ticks.get(("release", target.target_id), 0) >= config.DECONFLICT_HOLD_TICKS:
            return False
        fresh = config.CONTRACT_HEARTBEAT_TICKS * config.CONTRACT_HEARTBEAT_MISS_LIMIT
        return any(
            tid == target.target_id
            and self.obs.tick - heard <= fresh
            and (tot, peer) < (self.time_on_target, agent.agent_id)
            for (tid, peer), (tot, heard) in agent._peer_tot.items()
        )

    @cached_property
    def covering_sam(self) -> ThreatContact | None:
        """The nearest live SAM whose envelope covers the target (not the target itself)."""
        if not config.SUPPRESSION_HOLD:
            return None
        pos = self.target.position
        covering = [
            c
            for c in self.agent.known_threat_contacts()
            if c.kind == "SAM_SITE"
            and c.threat_id != self.target.target_id
            and c.engagement_range is not None
            and math.dist(c.position, pos) <= c.engagement_range
        ]
        return min(covering, key=lambda c: math.dist(self.obs.current_position, c.position), default=None)

    @cached_property
    def suppress_hold(self) -> bool:
        """At the edge of the covering SAM's envelope, with its suppression still pending."""
        sam = self.covering_sam
        if sam is None:
            return False
        if self.agent.held_ticks.get(("suppress", self.target.target_id), 0) >= (
            config.SUPPRESSION_TIMEOUT_TICKS
        ):
            return False
        edge = math.dist(self.obs.current_position, sam.position) - sam.engagement_range
        return 0.0 < edge <= config.SUPPRESSION_EDGE_MARGIN

    def orbit(self, centre: tuple[float, float], radius: float) -> float:
        """Heading of a circle round ``centre``, biased inward or outward by the radial error."""
        err = max(-1.0, min(1.0, (math.dist(self.obs.current_position, centre) - radius) / radius))
        return (bearing_to(self.obs.current_position, centre) + 90.0 - 60.0 * err) % 360.0

    def hold(self, kind: str, heading: float) -> ActionIntent:
        key = (kind, self.target.target_id)
        self.agent.held_ticks[key] = self.agent.held_ticks.get(key, 0) + 1
        return self.intent(
            "IDLE",
            desired_heading=heading,
            desired_pitch_deg=0.0,
            desired_altitude=self.run_in_alt,
            speed_fraction=config.LOITER_SPEED_FRACTION,
        )


class Recover:
    """Fly home (RTB). The world eases the final approach itself."""

    name = "RECOVER"

    def applies(self, s: Situation) -> bool:
        return s.role == "RTB"

    def intent(self, s: Situation) -> ActionIntent:
        obs = s.obs
        home, direct = s.steer(obs.home_base)
        bearing = bearing_to(obs.current_position, home)
        error = math.radians((bearing - obs.current_heading + 180.0) % 360.0 - 180.0)
        if direct and math.dist(obs.current_position, home) < 2.0 * s.turn_radius * abs(
            math.sin(error)
        ):
            # Base inside the turning circle: a max-rate turn would orbit it
            # forever, so open the range on the current heading first.
            bearing = obs.current_heading
        # Phase 53: level pitch; altitude eases via Phase 51 recovery override
        # on short final (world forces pitch→0 / RECOVERY_ALTITUDE).
        return s.intent(
            "MOVE",
            target_position=home,
            desired_heading=bearing,
            desired_pitch_deg=0.0,
            desired_altitude=s.cruise_alt,
        )


class Release:
    """In envelope, in arc, attitude legal: fire."""

    name = "RELEASE"

    def applies(self, s: Situation) -> bool:
        return s.target is not None and s.can_release and not s.defer_release

    def intent(self, s: Situation) -> ActionIntent:
        agent, target = s.agent, s.target
        agent.committed_payload -= 1
        # Phase 38: guided weapons emit LAUNCH; direct-fire stays STRIKE.
        fields: dict = {
            "target_id": target.target_id,
            "weapon_type": agent.committed_weapon_type,
            # Keep nose on target while the world advances airspeed.
            "desired_heading": s.bearing,
        }
        if s.delivery is not None:
            fields["desired_pitch_deg"] = s.delivery.desired_pitch_deg
            fields["desired_roll_deg"] = s.delivery.desired_roll_deg
        return s.intent("LAUNCH" if s.weapon.guidance != "NONE" else "STRIKE", **fields)


class Deconflict:
    """Ready to fire, but rounds in flight already cover the target and a peer
    arrives first: circle slowly, and fire once a round misses."""

    name = "DECONFLICT"

    def applies(self, s: Situation) -> bool:
        return s.target is not None and s.can_release and s.defer_release

    def intent(self, s: Situation) -> ActionIntent:
        return s.hold("release", s.orbit(s.target.position, s.orbit_radius))


class LineUp:
    """In range of a sensed target but not yet able to fire: turn to bear and
    fix the delivery attitude. Costs no payload and does not lose the contract."""

    name = "LINE-UP"

    def applies(self, s: Situation) -> bool:
        return s.target is not None and s.lined_up and not s.can_release

    def intent(self, s: Situation) -> ActionIntent:
        fields: dict = {"desired_heading": s.bearing, "desired_altitude": s.run_in_alt}
        if s.in_arc:
            # Phase 53: roll upright / pitch legally before STRIKE/LAUNCH.
            att = s.delivery or needed_attitude_for_release(
                s.weapon, s.obs.current_pitch_deg, s.obs.current_roll_deg
            )
            fields["desired_pitch_deg"] = att.desired_pitch_deg
            fields["desired_roll_deg"] = att.desired_roll_deg
        elif s.delivery is not None:
            fields["desired_pitch_deg"] = s.delivery.desired_pitch_deg
            fields["desired_roll_deg"] = s.delivery.desired_roll_deg
        return s.intent("IDLE", **fields)


class RunIn:
    """Fly to the release gate, just inside weapon range of the target."""

    name = "RUN-IN"

    def applies(self, s: Situation) -> bool:
        return s.target is not None and not s.lined_up and not s.suppress_hold

    def intent(self, s: Situation) -> ActionIntent:
        target, obs = s.target, s.obs
        waypoint, last_leg = s.steer(target.position)
        if not last_leg:
            return s.intent(
                "MOVE",
                target_position=waypoint,
                desired_heading=bearing_to(obs.current_position, waypoint),
                desired_pitch_deg=0.0,
                desired_altitude=s.run_in_alt,
            )
        if s.distance <= 1e-9:
            # Coincident with remembered coords but no live sense — hold the
            # waypoint so the next tick can reacquire without a /0 gate.
            return s.intent(
                "MOVE",
                target_position=target.position,
                desired_heading=s.bearing,
                desired_pitch_deg=0.0,
                desired_altitude=s.run_in_alt,
            )
        # Close on a gate just inside weapon range (not the target centroid):
        # a high max_speed against a short range would otherwise overshoot the
        # envelope in one MOVE and never pickle.
        ux = (obs.current_position[0] - target.position[0]) / s.distance
        uy = (obs.current_position[1] - target.position[1]) / s.distance
        standoff = max(s.weapon.range * 0.5, 1e-3)
        gate = (target.position[0] + ux * standoff, target.position[1] + uy * standoff)
        # A gate well off the nose and inside the turn circle can't be reached
        # by turning — the jet would orbit it forever. Extend straight out to
        # two turn radii, then come back around for a straight-in run.
        heading = s.bearing
        if (
            s.distance < 2.0 * s.turn_radius
            and angular_distance(obs.current_heading, s.bearing) > 90.0
        ):
            heading = obs.current_heading
        # En route: level pitch + cruise altitude (Phase 51 wings-level ease).
        # Leave roll unset so bank-assist can help the turn toward the gate.
        return s.intent(
            "MOVE",
            target_position=gate,
            desired_heading=heading,
            desired_pitch_deg=0.0,
            desired_altitude=s.run_in_alt,
        )


class Standoff:
    """Assigned a target inside a live SAM envelope: wait at its edge for the
    SAM to be suppressed (or the timeout), circling it."""

    name = "STANDOFF"

    def applies(self, s: Situation) -> bool:
        return s.target is not None and not s.lined_up and s.suppress_hold

    def intent(self, s: Situation) -> ActionIntent:
        sam = s.covering_sam
        return s.hold("suppress", s.orbit(sam.position, sam.engagement_range + config.SUPPRESSION_EDGE_MARGIN))


class Seek:
    """Transit to the nearest briefed position until sensors acquire a target."""

    name = "SEEK"

    def applies(self, s: Situation) -> bool:
        return bool(s.waypoints) and not s.on_station

    def intent(self, s: Situation) -> ActionIntent:
        point, _goal = s.steer(s.nearest)
        return s.intent(
            "MOVE",
            target_position=point,
            desired_heading=bearing_to(s.obs.current_position, point),
            desired_pitch_deg=0.0,
            desired_altitude=s.cruise_alt,
        )


class Loiter:
    """Orbit on station: a wide circle tangent to the orbit radius, biased
    inward or outward by the radial error."""

    name = "LOITER"

    def applies(self, s: Situation) -> bool:
        return bool(s.waypoints) and s.on_station

    def intent(self, s: Situation) -> ActionIntent:
        distance = math.dist(s.obs.current_position, s.nearest)
        err = max(-1.0, min(1.0, (distance - s.orbit_radius) / s.orbit_radius))
        bearing = bearing_to(s.obs.current_position, s.nearest)
        return s.intent(
            "IDLE",
            desired_heading=(bearing + 90.0 - 60.0 * err) % 360.0,
            desired_pitch_deg=0.0,
            desired_altitude=s.cruise_alt,
            speed_fraction=config.LOITER_SPEED_FRACTION,
        )


class Hold:
    """Nothing briefed and nothing committed."""

    name = "HOLD"

    def applies(self, s: Situation) -> bool:
        return s.free and not s.waypoints

    def intent(self, s: Situation) -> ActionIntent:
        return s.intent("IDLE", desired_pitch_deg=0.0, desired_altitude=s.cruise_alt)


BEHAVIOURS = (
    Recover(), Release(), Deconflict(), LineUp(), Standoff(), RunIn(), Seek(), Loiter(), Hold()
)
