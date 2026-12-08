# Multi-Task Commitment Report

Phase 64 result. Design: [doc 29](29_Task_Allocation_Beyond_Single_Contract_Design_Document.md). Matrix: `experiments/multitask_v1.json`. Raw runs: `results/multitask_v1/runs.jsonl`, table: `results/multitask_v1/table.md` (the `results/` folder is gitignored, so rerun the command below to regenerate).

Reproduce: `python -m wraithnet.experiment --matrix experiments/multitask_v1.json --workers 12 --keep-traces none --out results/multitask_v1`

## Setup

100 seeds (0-99) per preset, four presets (TRAINING, STANDARD, CONTESTED, NIGHTMARE), 1000 tick cap, eight cells, 3,200 runs. Intervals are 95% percentile bootstrap (2,000 resamples). The sweep was not reduced.

| cell | switches on (on top of the Phase 63 swarm) | compared with |
|---|---|---|
| `baseline` | none | |
| `life` | `RADIO_CONTRACT_LIFECYCLE` | `baseline` |
| `A_queue` | `MULTI_TASK_COMMITMENT` | `baseline` |
| `E_manager` | queue + `MANAGER_NOT_A_ROLE` | `baseline` |
| `D_precedence` | `TASK_PRECEDENCE` | `baseline` |
| `A_life` | queue + lifecycle | `life` |
| `C_decommit` | queue + lifecycle + `DECOMMITMENT` | `A_life` |
| `all` | every switch | `baseline` |

Decommitment needs the lifecycle channel, so its cell is judged against the queue with the lifecycle on, not against `baseline`.

## Results: `all` against `baseline`

| preset | solved % | ticks (solved, median) | distance | jets lost | HP destroyed % |
|---|---|---|---|---|---|
| TRAINING | 100 vs 100 | 90 vs 90 | 1056 vs 1048 | 0.00 vs 0.00 | 100 vs 100 |
| STANDARD | 78 vs 80 | 202 vs 190 | 2031 vs 1885 | 0.16 vs 0.07 | 96 vs 95 |
| CONTESTED | 11 vs 6 | 399 vs 406 | 3837 vs 3708 | 0.97 vs 0.92 | 75 vs 76 |
| NIGHTMARE | 6 vs 1 | 508 vs 449 | 7983 vs 7650 | 1.24 vs 1.57 | 77 vs 73 |

Solve-rate difference in points (interval): STANDARD -2 [-10, +5], CONTESTED +5 [0, +10], NIGHTMARE +5 [+1, +10]. Messages rise a lot: NIGHTMARE 1776 vs 482.

## Acceptance criterion 2: not met

The criterion asks for fewer ticks, less distance, solve rate not lower and fewer jets lost, all against single-contract mode.

* **Median ticks down:** no. Ticks are equal on TRAINING, up on STANDARD and NIGHTMARE, and down by 7 on CONTESTED (the intervals overlap). Note that the median is over solved runs, and the solved set changes between cells, so this comparison is weak where few runs are solved.
* **Total distance down:** no. Distance is higher in every preset, because insertion bids chain stops and a jet flies further per mission.
* **Solve rate not lower:** mixed. Higher on CONTESTED and NIGHTMARE (the NIGHTMARE and CONTESTED intervals just exclude or touch zero), 2 points lower on STANDARD (interval spans zero).
* **Jets lost not higher:** no on STANDARD (0.16 vs 0.07, intervals touch), yes on NIGHTMARE (1.24 vs 1.57, interval overlaps).

The queue spends fuel on more stops and exposes a jet to several contracts at once. A dead jet strands its whole queue, which is why jets lost rises on STANDARD. The queue gives more solves where the baseline is nearly at zero, but does not make missions shorter or cheaper.

## Per switch

| switch | effect |
|---|---|
| Queue (`A_queue`, `A_life`) | STANDARD -2 pp solved (interval spans zero), NIGHTMARE +2 to +3 pp. Jets lost fall on NIGHTMARE (1.33 vs 1.57) and rise on STANDARD. |
| Manager not a role (`E_manager`) | The one cell with a clear solve gain on CONTESTED: +6 pp [+1, +12]. Messages double on NIGHTMARE (1117 vs 482), since every idle jet may now run an auction. |
| Precedence (`D_precedence`) | STANDARD +3 pp [0, +6], CONTESTED +2 pp, no change in distance or messages. It is the cheapest switch and the only one that is not worse on any metric. |
| Decommitment (`C_decommit`) | CONTESTED +3 pp [0, +7] and fewer jets lost (0.76 vs 0.83), NIGHTMARE -1 pp (noise). STANDARD and TRAINING have no decommits. |

## Acceptance criterion 3: decommits bounded

Decommits per mission (from `radio_events.decommit`), mean and maximum:

| preset | `C_decommit` | `all` |
|---|---|---|
| STANDARD | 0.00, max 0 | 0.05, max 2 |
| CONTESTED | 0.51, max 3 | 1.21, max 6 |
| NIGHTMARE | 1.76, max 7 | 6.03, max 17 |

No task changes hands more than N = 2 times: the manager counts hand-overs per target and the contractor refuses to decommit a task whose count has reached `DECOMMIT_MAX_HANDOVERS` (doc 29 §3). This is enforced by construction and covered by a unit test. The sweep did not log per-target hand-over counts, so the bound is shown by the test and not measured in the runs. The NIGHTMARE maximum of 17 spreads over many targets and many jets.

## Acceptance criterion 4: order independence

`tests/test_multi_task_commitment.py::test_outcome_does_not_depend_on_the_order_messages_reach_their_receivers` reverses the broker's receiver order and compares run summaries with every switch on, on three presets and seeds. All three pass.

## Reductions against the phase doc

* Decommit triggers are only "a CFP that beats a held task by a margin". Exposure and defensive-abort triggers are not built.
* The manager defers one award per auction and does not compare award sets; each jet runs one open auction at a time (doc 29 §8).
* Rule 1 of the precedence part is soft: a covered target waits at most `PRECEDENCE_DEFER_TICKS` for its covering SAM.
* Tick rate against `main` was not measured on a quiet machine. With every switch off the code paths are unchanged apart from a few attribute reads, and the quick lane and golden summaries are unchanged.

## Conclusion

Phase 64 is a mechanism, not a win. It lets one jet hold several contracts, hand one off, and respect SAM-before-target order, and it behaves deterministically. On the Phase 57 sweep it raises the solve rate where the swarm almost never solved the mission (CONTESTED, NIGHTMARE), but it does not shorten missions or save distance, and on STANDARD it is slightly worse. Every switch defaults off. The two switches with the clearest, cheapest signal are `TASK_PRECEDENCE` and `MANAGER_NOT_A_ROLE` (the second costs extra messages). The roadmap note on bundle consensus (CBBA) stands: insertion bids did not claim obvious missing value on STANDARD.
