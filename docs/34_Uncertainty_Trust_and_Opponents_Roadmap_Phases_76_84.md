# Uncertainty, Trust & Opponents Roadmap (Phases 76–84)

> **Status:** planned. This continues [doc 33](33_Failure_Analysis_and_Phases_66_75_Roadmap.md), which covers Phases 66–75. The measurements are a snapshot and are not updated; progress is tracked in the Status column of §3.
>
> **Measured on:** `main` at `deff291`, Windows 11, 2026-12-26. Seeds 0–99, 1000-tick cap, with doc 33's reserve cell (reserve factor 2.0, up to 16 jets), because on the default rosters almost every CONTESTED mission fails for lack of ammunition.

## 0. Summary

1. **The swarm never has to look for anything.** `world.py::_briefed_subjects` gives each jet the current position of every required target, on every tick, including moving ships.
2. **So sensing and radio hardly matter.** Cutting sensor range from 65 to 15 and radio range from unlimited to 20 did not clearly change the solve rate.
3. **Phase 77 fixes that first.** Weather, radio relays and scout drones (78–80) are built on it. Without it they would very likely show no effect.
4. **The other phases test different things:** protecting instead of attacking (76), deception (81), trust inside the swarm (82), an equal opponent (83), and finding weaknesses automatically (84).

## 1. Measurements

### 1.1 Sensor range against radio range

Solved out of 100. All three Phase 62 radio switches are on. "Relay" is the existing single hop.

| Preset | Sensor range | Unlimited radio | Range 40, relay | Range 40 | Range 20 |
|---|---:|---:|---:|---:|---:|
| STANDARD | 65 (today) | 90 | 88 | 90 | 92 |
| | 30 | 84 | 86 | 90 | 88 |
| | 15 | 92 | 88 | 90 | 91 |
| CONTESTED | 65 (today) | 46 | 47 | 44 | 49 |
| | 30 | 49 | 45 | 47 | 47 |
| | 15 | 45 | 49 | 42 | 44 |

Of the 18 paired comparisons with unlimited radio, one 95% interval excludes zero (STANDARD, sensor 30, range 40: +6 [+1, +12]). It favours the *worse* radio, and one such result in 18 is expected by chance. Report 27 found the same with full sensor range.

### 1.2 Sensor range against briefing quality

Radio is at its default (perfect). "Error 25" moves each briefed position by up to 25 units on each axis, on a 200-unit map. Each entry is solved out of 100 / median ticks.

| Preset | Sensor range | Exact (today) | Error 25 | Error 50 | No briefing |
|---|---:|---|---|---|---|
| STANDARD | 65 | 89 / 199 | 90 / 216 | 90 / 211 | 89 / 219 |
| | 30 | 85 / 192 | 89 / 222 | 82 / 253 | 81 / 252 |
| | 15 | 90 / 192 | 90 / 232 | 72 / 327 | 82 / 392 |
| CONTESTED | 65 | 40 / 313 | 48 / 535 | 45 / 770 | 48 / 353 |
| | 30 | 45 / 347 | 44 / 682 | 44 / 1000 | 35 / 402 |
| | 15 | 43 / 337 | 40 / 1000 | 41 / 1000 | 26 / 453 |

Reading:

* A poor briefing mainly costs time. The median CONTESTED run reaches the 1000-tick cap with an error of 25 and a sensor range of 15.
* A poor briefing together with short sensors also costs solves: 90 → 72 on STANDARD, and 43 → 26 on CONTESTED without a briefing.
* The swarm has no search behaviour. It flies to the briefed point and holds there.

### 1.3 Limits

* These are point estimates from throwaway scripts. Differences of a few missions are noise.
* Short radio range was **not** tested together with a poor briefing. That radio matters more there is the expectation Phase 79 has to check, not a result.

## 2. What the code has and lacks

| Finding | Where | Phase |
|---|---|---|
| `PROTECT` and `SURVIVE` objectives are evaluated, but no agent reads them and the generator never creates them | `objectives.py`, `agents.py`, `scenario_generator.py` | 76 |
| Enemy tanks can `ADVANCE`, but fire only at other tanks | `tanks.py`, `world.py` | 76 |
| One sensor range for every jet and target; signatures are used only by missile seekers | `config.SENSOR_RADIUS`, `missiles.py` | 77, 78 |
| There is no weather or time of day | – | 78 |
| Radio range, one-hop relay, latency and loss exist | `broker.py` | 79 |
| Each SAM fires at the nearest jet in range, so it can be baited | `world.py::_register_sam_launches` | 81 |
| A newer `DATALINK_CONTACT` replaces what a jet knows, whoever sent it | `agents.py::handle_message` | 82 |
| `JetAgent.faction` always returns `FRIENDLY`; carriers are always friendly and corvettes always enemy | `world.py`, `naval.py` | 83 |
| No test searches for bad scenarios; every sweep uses preset parameters | `experiment.py` | 84 |

## 3. Roadmap

| Phase | Title | Depends on | Why here | Status |
|---|---|---|---|---|
| [76](phases/Phase_76_Defend_Missions.md) | Defend missions | 68 | Half of it already exists in the schema | Planned |
| [77](phases/Phase_77_Uncertain_Briefing_and_Search.md) | Uncertain briefing and search | 68 | Makes sensing and radio matter; 78–80 need it | Planned |
| [78](phases/Phase_78_Weather_and_Night.md) | Weather and night | 77 | Changes how far each jet can see | Planned |
| [79](phases/Phase_79_Radio_Relays_and_Split_Swarms.md) | Radio relays and split swarms | 77 | Only matters when jets know different things | Planned |
| [80](phases/Phase_80_Scout_Drones.md) | Scout drones | 77, 79 | Cheap sensors and natural relays | Planned |
| [81](phases/Phase_81_Decoys.md) | Decoys | 67; better after 71 | Deception on both sides | Planned |
| [82](phases/Phase_82_Faulty_and_Hacked_Jets.md) | Faulty and hacked jets | 68; better after 77 | Tests the claim that there is no central point of failure | Planned |
| [83](phases/Phase_83_Swarm_Against_Swarm.md) | Swarm against swarm | 72 | Needs air-to-air combat | Planned |
| [84](phases/Phase_84_Weak_Spot_Finder.md) | Weak-spot finder | 66 | Can be done any time after 66, and helps every later phase | Planned |

**Suggested order after Phase 68:** 84, 77, 76, 82, then the rest. Phase 84 is small and finds problems in everything after it. Phase 82 is the most original of the set for a project about decentralised coordination.

## 4. Considered and left out

* **Campaign of linked missions.** Phase 69 (rearming) comes first; a campaign would build on it.
* **Commander mode**, with a human giving orders. The live stream is one-way today, and it would change what the project is about.
* **Sound and video export.** Presentation only.

## 5. Reproducing the measurements

The scripts were not kept. For each seed, generate the scenario with `overrides={"friendly_reserve_factor": 2.0, "friendly_count_max": 16}`, and only then set `config.SENSOR_RADIUS`, because the generator reads it too. For §1.1 set `RADIO_CONTRACT_LIFECYCLE`, `RADIO_CLAIMS` and `RADIO_MISSION_BY_KNOWLEDGE`, plus `RADIO_RANGE` and `RADIO_RELAY`. For §1.2 wrap `build_observation` and replace `briefed_seek_positions`, keeping one fixed offset per position. Moving targets therefore got a new offset as they moved; Phase 77 does this properly.
