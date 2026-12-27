# Failure Analysis & Next-Phases Roadmap (Phases 66–75)

> **Status:** the measurements below are a snapshot and are not updated. Progress on Phases 66–75 is tracked in the Status column of the table in §4. This document records what was measured, on which code, and why each new phase exists. The phase files in `docs/phases/` are the work orders.
>
> **Measured on:** `main` at `deff291` (Phases 0–65 merged), Windows 11, 2026-12-26. Seeds 0–99 per preset, 1000-tick cap, every Phase 62–65 switch at its default (off) unless a table says otherwise.

## 0. Summary

1. **Phases 0–65 are built, and the last four barely changed the results.** Reports 26, 27, 28, 30 and 32 each compare a coordination idea with the baseline. None raises the solve rate on CONTESTED or NIGHTMARE by much, and in report 26 even the central allocator with perfect information solves only 6–11% of CONTESTED.
2. **The reason is ammunition, not negotiation.** Failed missions mostly end with a target alive and no jet carrying a usable weapon for it.
3. **45 of 100 CONTESTED and 45 of 100 NIGHTMARE missions cannot be finished with the ammunition supplied.** Their targets sit where a bomb cannot be released, and the feasibility check does not know that. The swarm solved none of those 90.
4. **More ammunition and jets is the largest effect measured on this project so far:** CONTESTED 6 → 40 solved, NIGHTMARE 1 → 40.
5. **The anti-radar missile is never carried.** No baseline scenario in the 300 loads an AGM-88.
6. **Fuel does not matter.** The median jet ends its mission with about 96% of its fuel left.

So the order is: make the missions fair and explain each failure (66–67), re-judge the coordination work on them (68), then add new capability (69–73) and tooling (74–75).

## 1. Why missions fail

The baseline reproduces report 26: 80, 6 and 1 missions solved on STANDARD, CONTESTED and NIGHTMARE.

### 1.1 What was still alive

| Preset | Failed | Main survivors, summed over the failed runs |
|---|---:|---|
| STANDARD | 20 | 20 mobile radars with no usable weapon left on the returning jets. 15 of the 20 runs lost no jet |
| CONTESTED | 94 | 97 mobile radars with no usable weapon left; 44 bunkers and 26 SAM sites although enough usable weapons came home; 32 corvettes; 5 enemy tanks. 31 of the 94 runs lost no jet |
| NIGHTMARE | 99 | 192 mobile radars with no usable weapon left; 49 corvettes; 25 enemy tanks |

Every return-to-base reason recorded in a failed run was WINCHESTER (no useful weapon left). None was BINGO (low fuel).

### 1.2 Bombs that cannot be dropped

A JDAM has `max_release_altitude` 15 and a gun pod 10. A jet over high ground cannot fly that low, so it cannot release there. `analyze_feasibility` checks weapon type and fuel reach but not this ceiling.

The table repeats the check's own max-flow test with weapon–target pairs removed where `_min_overflight_altitude` is above the ceiling.

| Preset | Pass today's check | Pass with the ceiling counted | Solved among those that pass | Solved among those that fail |
|---|---:|---:|---:|---:|
| STANDARD | 100 | 100 | 80 | – |
| CONTESTED | 100 | 55 | 6 | 0 of 45 |
| NIGHTMARE | 100 | 55 | 1 | 0 of 45 |

The ceiling explains almost half of the unsolvable missions, not all: 49 CONTESTED and 54 NIGHTMARE missions pass the stricter test and still fail.

### 1.3 AGM-65s spent on other targets

The AGM-65 is the only weapon in the baseline rosters that can kill a mobile radar.

| Preset | AGM-65s fired | At something other than a radar |
|---|---:|---:|
| STANDARD | 490 | 92 (19%) |
| CONTESTED | 1207 | 472 (39%) |
| NIGHTMARE | 2553 | 1120 (44%) |

Why each one was used:

| Reason | STANDARD | CONTESTED | NIGHTMARE |
|---|---:|---:|---:|
| Target above the JDAM ceiling | 0 | 182 | 401 |
| Shooter still had a JDAM that could be released there | 65 | 106 | 254 |
| Another jet still had a JDAM | 26 | 57 | 144 |
| No JDAM left in the swarm | 1 | 17 | 15 |
| Fired at an enemy tank | 0 | 110 | 306 |

The second and third rows are avoidable choices by the swarm. The first is forced. The last is a budgeting gap: when a scenario has friendly tanks, the feasibility check leaves enemy tanks out of the air-ammunition budget, but jets still attack them.

### 1.4 Corvettes

Corvettes shot down 16 of 26 AGM-84s on CONTESTED and 43 of 70 on NIGHTMARE. Removing corvettes from the scenarios raises CONTESTED from 6 to 17 solved and cuts jets lost from 0.92 to 0.37 per mission.

## 2. What-if runs

Each cell changes the scenarios or the switches and nothing else. Solved out of 100, then mean jets lost.

| Cell | STANDARD | CONTESTED | NIGHTMARE |
|---|---|---|---|
| Baseline | 80 / 0.07 | 6 / 0.92 | 1 / 1.57 |
| AGM-88 preferred for radars | 83 / 0.08 | 5 / 0.77 | 2 / 1.38 |
| AGM-88 preferred for radars and SAM sites | 91 / 0.05 | 10 / 0.66 | 2 / 1.16 † |
| No corvettes | 80 / 0.07 | 17 / 0.37 | 3 / 0.75 |
| Reserve factor 2.0, up to 16 jets | 89 / 0.05 | 40 / 0.68 | 40 / 0.97 |
| Five Phase 63–64 switches on ‡ | 83 / 0.07 | 7 / 0.86 | 3 / 1.51 |
| AGM-88 for both + switches | 94 / 0.03 | 12 / 0.42 | 3 / 0.97 † |
| AGM-88 for both + no corvettes | 91 / 0.05 | 18 / 0.23 | 2 / 0.53 |
| AGM-88 for both + reserve 2.0 | 90 / 0.02 | 29 / 0.35 | 7 / 0.85 |

† 2 of the 100 seeds failed to generate. ‡ `TASK_PRECEDENCE`, `TARGET_ORDERING`, `THREAT_MEMORY`, `ROUTE_EXPOSURE`, `MANAGER_NOT_A_ROLE`.

Paired per-seed differences from the baseline, 95% bootstrap interval, for the two cells Phase 67 builds on:

| Cell | Preset | Solved, points | Jets lost |
|---|---|---|---|
| AGM-88 for both | STANDARD | +11 [+2, +21] | −0.02 [−0.08, +0.03] |
| | CONTESTED | +4 [−2, +11] | −0.26 [−0.46, −0.05] |
| | NIGHTMARE | +1 [−2, +5] | −0.40 [−0.61, −0.17] |
| Reserve 2.0, 16 jets | STANDARD | +9 [+2, +16] | −0.02 [−0.07, +0.02] |
| | CONTESTED | +34 [+24, +44] | −0.24 [−0.43, −0.05] |
| | NIGHTMARE | +39 [+30, +49] | −0.60 [−0.82, −0.38] |

### 2.1 Limits of these numbers

* They come from throwaway scripts that patched the generator in memory. Phase 67 has to repeat them with the real change.
* The reserve cell also adds jets (4.5 → 6.1 on CONTESTED, 8.9 → 11.8 on NIGHTMARE), so it does not separate ammunition from aircraft.
* AGM-88 together with reserve 2.0 does *worse* than reserve 2.0 alone on CONTESTED and NIGHTMARE. The cause was not tested. Two candidates: the AGM-88 hits with probability 0.9 and the AGM-65 with 1.0, and an AGM-88 cannot be used on a bunker.
* Only the two cells in the second table have intervals. Differences of a few missions in the other rows may be noise.

## 3. Other findings that shape the phases

| Finding | Where | Phase |
|---|---|---|
| A landing jet is removed from play. There is no rearming | `world.py::_try_recover_jet` | 69 |
| Median fuel left is 97%, 96% and 96% of capacity on the three presets; the lowest jet in 1632 ended at 70% | what-if runs | 69 |
| A corvette's gun makes one attempt per tick, so missiles arriving together should get through. Not tested | `world.py::_try_ciws_intercept_missile` | 70 |
| One run stalls with a jet stuck on `RUN-IN` behind a moving ship (report 32, cell `all`, NIGHTMARE seed 83) | not diagnosed | 70 |
| Each SAM fires alone at the nearest jet in range. SAMs never switch off, move or warn each other | `world.py::_register_sam_launches` | 71 |
| `AIRCRAFT` is a target class and AIM-9X and AMRAAM can hit it, but no enemy aircraft exists | `taxonomy.py`, `config.py` | 72 |
| CFPs, bids and awards are on the trace, and neither viewer reads them | `trace_schemas.py::NegotiationEvent` | 74 |
| No release job, no tags, and no CI check on solve rate | `.github/workflows/tests.yml` | 75 |

## 4. Roadmap

| Phase | Title | Depends on | Why here | Status |
|---|---|---|---|---|
| [66](phases/Phase_66_Honest_Feasibility_and_Failure_Ledger.md) | Honest feasibility and failure ledger | – | Nothing can be judged on missions that cannot be won | Done |
| [67](phases/Phase_67_Loadouts_and_Weapon_Reservation.md) | Loadouts and weapon reservation | 66 | Largest measured effect | Done |
| [68](phases/Phase_68_Re-Judge_and_Consolidate_Switches.md) | Re-judge and consolidate the switches | 67 | The Phase 61–65 verdicts were reached on short-ammunition missions | Partial |
| [69](phases/Phase_69_Rearm_and_Multi_Sortie_Operations.md) | Rearm and multi-sortie operations | 68 | Makes fuel, the base and time matter | Planned |
| [70](phases/Phase_70_Coordinated_Salvo_Against_Ships.md) | Coordinated salvo against ships | 68 | A task one jet often cannot do alone | Done (Part A: no salvo) |
| [71](phases/Phase_71_Reactive_Enemy_Air_Defence.md) | Reactive enemy air defence | 68 | Threat memory and routing need an enemy that changes | Planned |
| [72](phases/Phase_72_Enemy_Aircraft_and_Air_to_Air.md) | Enemy aircraft and air-to-air | 71 | Largest new domain; design document first | Planned |
| [73](phases/Phase_73_Escort_and_Patrol_Roles.md) | Escort and patrol roles | 72 | Needs something to escort against | Planned |
| [74](phases/Phase_74_Auction_Inspector_and_Run_Comparison.md) | Auction inspector and run comparison | 91 (Part A) | The data is already recorded; needs seeking in the 3D viewer | Planned |
| [75](phases/Phase_75_Release_Automation_and_Outcome_Gate.md) | Release automation and outcome gate | 67 | The gate needs the new baseline numbers | Planned |

If only three get built, build 66, 67 and 68. Phase 74 is the best pick for something visible that carries no simulation risk.

## 5. Considered and left out

* **CBBA or another allocation algorithm.** Still deferred. Re-measure the gap between `cnp` and `central_fog` in Phase 68. If it stays small, a better decentralised algorithm has little to win.
* **Learned or LLM-driven agents.** Same reason as doc 23 §7: the current swarm is limited by its missions, and a learned policy would be trained on those.
* **Splitting the large modules** (`viewer3d/editor.py`, `scenario_generator.py`, `world.py`, `agents.py`). Not a phase of its own. Split a file when a phase has to change it heavily.
* **Rewriting the core for speed.** A mission runs in about a second or less and a 100-seed sweep in minutes.
* **Lowering difficulty by removing corvettes or terrain.** That would raise the numbers without improving anything.

## 6. Reproducing the measurements

The what-if scripts were not kept. The baseline is any `baseline` cell of the existing matrices:

```
python -m wraithnet.experiment --matrix experiments/allocation_v1.json --workers 12 --keep-traces none
```

* **AGM-88 cells:** in `scenario_generator._WEAPON_PREFERENCE`, put `AGM88` first for `MOBILE_RADAR`, or for `MOBILE_RADAR` and `SAM_SITE`.
* **Reserve cell:** `parameters_for_preset(preset, seed=s, overrides={"friendly_reserve_factor": 2.0, "friendly_count_max": 16})`.
* **Ceiling test:** take the units and targets `analyze_feasibility` passes to `_max_flow_covers_hp`, drop each target from a unit's `eligible_target_ids` where the model's `_min_overflight_altitude` for that jet is above the weapon's `max_release_altitude`, and run the flow again. Phase 66 turns this into code.
