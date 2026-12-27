# Reactive Enemy Air Defence Design

Phase 71. Enemies never read jet roles, contracts, bids, or threat memory. Each decision uses only what that site can sense, what a linked site told it, and the seeded combat RNG.

## Settings

Scenario field `reactive_sam`, all off by default:

| Flag | Default |
|---|---|
| `emission_control` | false |
| `shoot_and_move` | false |
| `warning_network` | false |

## Emission control

A site is `EMITTING` or `SILENT`. It goes silent when an AGM-88 aimed at it is in flight, or on an ambush roll `keyed_unit_float(seed, "SAM_AMBUSH", site_id, tick) < 0.15`. A silent site does not launch, cannot be hit by an AGM-88 as an emitter, and is sensed only inside half `SENSOR_RADIUS`. If it goes silent after an AGM-88 is already flying, the missile's hit chance is multiplied by 0.4. It is not a guaranteed miss.

The site turns back on after 8 silent ticks, or at once if the warning net tells it a jet is in range.

## Shoot and move

After 2 launches the site packs up, picks a land cell within 12 units using the same terrain check as tanks, and drives there at tank speed. It cannot fire while moving. The world position of the SAM target moves with it.

## Warning network

Sites within 40 units share jet ids they currently see. A silent site that hears of a jet inside its own engagement range switches on. Two sites skip a jet another linked site is already engaging this tick. A jammer that covers either site breaks that link.

## Swarm

A remembered threat that is no longer sensed stays in threat memory; its confidence falls by 0.05 per tick and is not deleted for silence alone. A contractor whose AGM-88 target is silent holds for up to 12 ticks, then releases the contract. If a briefed site has moved off its briefed position, the hunt flies to the last known position instead of the spawn point.
