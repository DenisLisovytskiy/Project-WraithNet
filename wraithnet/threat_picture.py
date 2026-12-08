"""Phase 63: threat contacts a jet can build from what it senses (pure).

Positions come from the observation; engagement range and ceiling come from
the public catalog for the observed type, never from the world's hidden state.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from wraithnet import config
from wraithnet.bid_schemas import ThreatContact
from wraithnet.naval import NAVAL_FRAME_CATALOG
from wraithnet.schemas import Observation, TargetInfo

GUN_KINDS = ("GUN_AAA", "GUN_CIWS")
# A static site is re-sent only when it moves this far (corvettes do).
MATERIAL_MOVE = 5.0
_CORVETTE_RANGE = max(
    NAVAL_FRAME_CATALOG[f].sam_engagement_range
    for f in ("CORVETTE_LIGHT", "CORVETTE_STANDARD")
)


def inbound_contacts(obs: Observation) -> list[ThreatContact]:
    """Missiles already in the air at this jet: short-lived, stamped at its position."""
    contacts: list[ThreatContact] = []
    for threat in obs.inbound_threats:
        guidance = str(getattr(threat, "guidance", "") or "")
        if guidance == "INFRARED":
            kind = "IR_MISSILE"
        elif guidance == "RADAR":
            kind = "RADAR_MISSILE"
        else:
            kind = "UNKNOWN"
        contacts.append(
            ThreatContact(
                threat_id=str(getattr(threat, "missile_id", "") or f"in_{kind}"),
                kind=kind,  # type: ignore[arg-type]
                position=tuple(obs.current_position),
                altitude=float(obs.current_altitude),
                observed_tick=int(obs.tick),
                confidence=1.0,
                source="DIRECT",
                observer_id=obs.agent_id,
                readiness=1.0,
            )
        )
    return contacts


def gun_contacts(obs: Observation) -> list[ThreatContact]:
    return [
        ThreatContact(
            threat_id=str(getattr(gun, "threat_id", getattr(gun, "source_id", "gun"))),
            kind="GUN_AAA",
            position=tuple(getattr(gun, "position", obs.current_position)),
            altitude=0.0,
            altitude_ceiling=getattr(gun, "altitude_ceiling", None),
            engagement_range=getattr(gun, "engagement_range", None),
            observed_tick=int(obs.tick),
            confidence=1.0,
            source="DIRECT",
            observer_id=obs.agent_id,
            readiness=1.0,
        )
        for gun in getattr(obs, "observed_gun_threats", None) or []
    ]


def site_contacts(
    obs: Observation, targets: Sequence[TargetInfo] | None = None
) -> list[ThreatContact]:
    """Standing threats this jet senses now: AAA, live SAM sites and corvettes.

    ``targets`` replaces the direct readings, to include remembered ones.
    """
    contacts = gun_contacts(obs)
    for t in obs.known_targets if targets is None else targets:
        if t.hp_remaining <= 0:
            continue
        if t.target_type == "SAM_SITE":
            reach = config.SAM_ENGAGEMENT_RANGE
        elif t.target_type == "SURFACE_VESSEL":
            reach = _CORVETTE_RANGE
        else:
            continue
        contacts.append(
            ThreatContact(
                threat_id=t.target_id,
                kind="SAM_SITE",
                position=tuple(t.position),
                engagement_range=reach,
                observed_tick=int(obs.tick),
                confidence=1.0,
                source="DIRECT",
                observer_id=obs.agent_id,
                readiness=1.0,
            )
        )
    return contacts


def materially_changed(old: ThreatContact | None, new: ThreatContact) -> bool:
    if old is None:
        return True
    return (
        math.dist(old.position, new.position) >= MATERIAL_MOVE
        or old.altitude_ceiling != new.altitude_ceiling
        or old.engagement_range != new.engagement_range
    )


def nearby_guns(
    obs: Observation, contacts: Iterable[ThreatContact]
) -> Sequence[ThreatContact]:
    """Remembered or shared guns within sensor range, for the transit altitude."""
    return [
        c
        for c in contacts
        if c.kind in GUN_KINDS
        and math.dist(obs.current_position, c.position) <= obs.sensor_radius
    ]
