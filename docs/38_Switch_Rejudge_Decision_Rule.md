# Switch Re-judge Decision Rule

Written before any Phase 68 sweep was run. Do not change this rule after seeing results.

Per switch, using paired 95% intervals on TRAINING, STANDARD, CONTESTED and NIGHTMARE:

| Result | Action |
|---|---|
| Solve rate up or jets lost down on at least one preset, neither worse on any | Turn on by default, remove the switch |
| No measurable difference | Delete the feature, unless a later phase needs it |
| Better on one preset, worse on another | Keep the switch, default off, and write down why |
| Worse | Delete |

Exceptions, already stated in the Phase 68 work order:

* `THREAT_MEMORY`, `ROUTE_EXPOSURE` and `ROUTE_PLANNING` keep their switch until Phase 71 has been measured.
* Radio-true coordination (Phase 62): if it is neutral on outcome, turn it on and report the message cost.

"Worse" means the paired interval for solve rate is entirely below zero, or the paired interval for jets lost is entirely above zero, on any preset. "No measurable difference" means every such interval contains zero.

Matrices are the existing v1 files copied to `_v2`, run on the Phase 67 rosters.
