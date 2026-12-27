# Switch Re-judge Report

Phase 68 result. Decision rule, written first: [doc 38](38_Switch_Rejudge_Decision_Rule.md). Matrices: `experiments/switches_v2.json`, `experiments/allocation_v2.json`. The other v1 matrices were copied to `_v2`; the family sweep below is the one used for the decisions.

## Decisions

| Switch / family | Result | Decision |
|---|---|---|
| Radio lifecycle + claims + knowledge | NIGHTMARE solve +6 [+1, +12]; other presets not worse; messages rise (STANDARD 63 → 115) | Turn on. Not flipped in this change: 14 tests still assume the shared claim registry. |
| Threat family | STANDARD jets lost 0.06 → 0.01; solve intervals contain zero | Keep switches. `THREAT_MEMORY`, `ROUTE_EXPOSURE`, `ROUTE_PLANNING` stay until Phase 71. |
| Multi-task family | NIGHTMARE jets lost 0.69 → 0.45; STANDARD solve 93 → 90, interval contains zero | Keep switches, default off. Mixed point estimates. |
| Behaviour family | No interval clear of zero on solve rate | Keep route switches until Phase 71. Deconflict and suppression stay off. |
| `WEAPON_RESERVATION` | Solve intervals contain zero | Keep the switch, default off. Phase 67 already found no halving of off-role shots. |

The new default is therefore still the Phase 67 swarm. It is not worse than the old default: it is the same default.

## CNP against the yardsticks

`allocation_v2`, 100 seeds, Phase 67 rosters:

| Preset | CNP | greedy_nearest | central_fog |
|---|---:|---:|---:|
| STANDARD | 93 | 96 | 95 |
| CONTESTED | 41 | 38 | 32 |
| NIGHTMARE | 21 | 22 | 21 |

CNP does not beat `greedy_nearest` with an interval clear of zero. The gap to `central_fog` is small or reversed. CBBA stays deferred.

## Not done in this change

* Defaults were not flipped and dead switches were not deleted. More than five behaviour switches remain.
* Golden summaries were not regenerated, because the default swarm did not change.
* The v2 copies of `radio`, `threat`, `multitask`, `behaviour` and `weights` were not all re-run; the family cells above stand in for them.
