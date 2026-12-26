# Realism, Scale & Usability Roadmap (Phases 85–93)

> **Status:** planned. This continues [doc 33](33_Failure_Analysis_and_Phases_66_75_Roadmap.md) (Phases 66–75) and [doc 34](34_Uncertainty_Trust_and_Opponents_Roadmap_Phases_76_84.md) (Phases 76–84). The measurements are a snapshot and are not updated; progress is tracked in the Status column of §3.
>
> **Measured on:** `main` at `deff291`, Windows 11, 2026-12-26.

## 0. Summary

1. **Jets fly through each other.** In 57 of 100 CONTESTED and all 100 NIGHTMARE missions, two jets came within 1 unit of each other away from base. Nothing notices.
2. **Damage has no effect until it kills.** 10–21% of jets survive a hit and then fly, see and shoot as if new.
3. **Jets read a target's exact remaining hit points**, so nobody ever has to check whether a strike worked.
4. **Cities are scenery.** 9–14% of targets stand next to a city cell, and hitting one there costs nothing.
5. **The 3D viewer cannot pause, step or jump.** Only the 2D viewer can.
6. **The simulator can run 200 jets**, at about 0.1 s per tick, but the generator stops at 20.

## 1. Measurements

### 1.1 Spacing and damage

Seeds 0–99 on doc 33's reserve cell (reserve factor 2.0, up to 16 jets). Distances are in 3D and count only pairs where both jets are more than 25 units from base.

| Preset | Missions with two jets under 1 unit apart | Under 2 | Under 5 |
|---|---:|---:|---:|
| STANDARD | 6 | 20 | 58 |
| CONTESTED | 57 | 81 | 98 |
| NIGHTMARE | 100 | 100 | 100 |

Close passes are short: under 1 unit is 0.1–0.5% of all pair-ticks. A likely cause is several jets flying to the same briefed point or orbit; this was not checked.

| Preset | Jets | Hit and survived | Destroyed |
|---|---:|---:|---:|
| STANDARD | 302 | 30 (10%) | 5 |
| CONTESTED | 612 | 112 (18%) | 68 |
| NIGHTMARE | 1181 | 251 (21%) | 97 |

### 1.2 Targets near cities

Default rosters, seeds 0–99, targets and SAM sites only. "Next to" includes diagonal neighbours; a cell is 5 units wide.

| Preset | Targets | In a city cell | In or next to one | Missions with at least one |
|---|---:|---:|---:|---:|
| STANDARD | 494 | 0 | 45 (9%) | 36 |
| CONTESTED | 888 | 3 | 113 (13%) | 68 |
| NIGHTMARE | 1324 | 14 | 179 (14%) | 73 |

### 1.3 Swarm size

CONTESTED seeds 0–4 with the roster copied until it has N jets, stopped at 300 ticks. The targets do not grow with the swarm, so this measures cost, not performance.

| Jets | ms per tick | Messages per run |
|---:|---:|---:|
| 10 | 2.6 | 331 |
| 25 | 42.7 | 977 |
| 50 | 50.0 | 2196 |
| 100 | 66.4 | 4717 |
| 200 | 103.6 | 9643 |

Messages grow in line with the number of jets. Time does not: it rises 16-fold from 10 to 25 jets and then only slowly. The cause of that step is not known, and finding it is the first task of Phase 90. These are single runs on a laptop.

## 2. What the code has and lacks

| Finding | Where | Phase |
|---|---|---|
| Separation is checked only when jets are placed at launch | `scenario_generator.py` | 85 |
| A hit lowers `jet.hp` and changes nothing else | `world.py::_apply_platform_damage` | 86 |
| `TargetInfo.hp_remaining` is the true value, also over the radio | `world.py::target_infos` | 87 |
| `CITY` affects movement, sight and drawing, not targeting | `terrain.py` | 88 |
| Agents are driven by the asyncio bridge; there is no step-by-step interface for an outside policy | `bridge.py` | 89 |
| `friendly_count_max` is limited to 20; a tick's negotiation is cut off after 256 scheduling rounds | `generation_schemas.py`, `config.MAX_TICK_NEGOTIATION_YIELDS` | 90 |
| `highlights.py` already finds strikes, losses, jamming and returns per tick | `viewer3d/highlights.py` | 91 |
| `runs.jsonl` has no positions, and matrices keep no traces | `metrics.py`, `experiment.py` | 92 |
| No tutorial or guided mission | – | 93 |

## 3. Roadmap

| Phase | Title | Depends on | Why | Status |
|---|---|---|---|---|
| [85](phases/Phase_85_Jet_Separation_and_Formations.md) | Jet separation and formations | 68 | Visible flaw, clear measurement | Planned |
| [86](phases/Phase_86_Battle_Damage.md) | Battle damage | 68 | Makes jets differ during a mission | Planned |
| [87](phases/Phase_87_Uncertain_Kills.md) | Uncertain kills | 68 | Removes a piece of perfect information | Planned |
| [88](phases/Phase_88_Civilian_Areas.md) | Civilian areas | 67 | The best weapon is not always allowed | Planned |
| [89](phases/Phase_89_Learning_Environment.md) | Learning environment | 68, 90 | **Optional.** Decide after 68 | Undecided |
| [90](phases/Phase_90_Scaling_Study.md) | Scaling study | 68 | Shows where the auction stops working | Planned |
| [91](phases/Phase_91_Timeline_and_Highlights.md) | Timeline and highlights | – | The 3D viewer cannot pause; can be done now | Planned |
| [92](phases/Phase_92_Heatmaps.md) | Heatmaps | 66 | Shows patterns that single runs hide | Planned |
| [93](phases/Phase_93_Guided_Tutorial.md) | Guided tutorial | 74, 91 | Explains the project to newcomers | Planned |

**Suggested order:** 91 can start at any time and gives the quickest visible result; Phase 74 needs its seek function too. After Phase 68: 87, 85, 88, 86, 90. Phase 93 comes last, because a tutorial for a changing program has to be rewritten.

## 4. Left out

* **Pluggable allocation strategies with a public benchmark.** Proposed and not chosen. Phase 89 covers part of the need.

## 5. All planned phases at a glance

Phases 66–93 are 28 phases. They are a menu, not a commitment. The part every other result rests on is 66, 67 and 68; after those, re-read the three roadmaps and drop what the new numbers no longer support.
