# Reactive Air Defence Report

Phase 71. Design: [doc 42](42_Reactive_Enemy_Air_Defence_Design.md). Matrix: `experiments/reactive_v1.json`, 100 seeds, `results/reactive_v1f`. Baseline is the Phase 68 swarm with every `reactive_sam` flag off.

Reproduce:

```
python -m wraithnet.experiment --matrix experiments/reactive_v1.json --workers 12 --keep-traces none --out results/reactive_v1f
```

## Solve rate and jets lost

| Preset | baseline solved | emission | move | warn | all three | baseline jets lost | emission | move | warn | all three |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TRAINING | 100 | 100 | 100 | 100 | 100 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| STANDARD | 93 | 94 | 93 | 93 | 95 | 0.06 | 0.05 | 0.03 | 0.06 | 0.03 |
| CONTESTED | 41 | 27 | 39 | 41 | 39 | 0.31 | 0.40 | 0.35 | 0.31 | 0.26 |
| NIGHTMARE | 21 | 25 | 25 | 21 | 26 | 0.69 | 0.98 | 0.56 | 0.69 | 0.73 |

Paired against baseline:

* Emission makes CONTESTED harder: solve −14 [−23, −5]. On NIGHTMARE, solve +4 [0, +9] and jets lost +0.29 [+0.10, +0.47].
* Shoot-and-move: CONTESTED −2 [−7, +3]. NIGHTMARE solve +4 [+1, +8].
* The warning network matches the baseline solve rate on every preset.
* All three together: CONTESTED −2 [−11, +7]; NIGHTMARE solve +5 [+1, +10].

The mission gets harder on CONTESTED under emission control. It does not get harder on every preset, and with all three on NIGHTMARE solves more often than the baseline.

## Tick cap

Baseline, emission alone, and the warning network alone have no tick-cap runs. Shoot-and-move leaves 1 STANDARD and 3 CONTESTED runs at the cap. All three together leave 1 CONTESTED and 3 NIGHTMARE runs at the cap. Emission control does not add tick-cap runs.

## Threat switches

Remeasured on the all-three cell, paired, Phase 68 rule in [doc 38](38_Switch_Rejudge_Decision_Rule.md):

| Switch | Result | Decision |
|---|---|---|
| `THREAT_MEMORY` | CONTESTED jets lost +0.08 [+0.01, +0.16] against the all-three cell. Solve intervals contain zero. | Keep off. Worse on CONTESTED jets lost. |
| `ROUTE_EXPOSURE` | Solve and jets-lost intervals contain zero against the memory cell. | Keep off. No measurable difference. |
| `ROUTE_PLANNING` | Solve and jets-lost intervals contain zero against the exposure cell, and against the all-three cell. | Keep off. No measurable difference. |

None of the three is turned on. They are not deleted in this change. Phase 72 adds enemy aircraft, which is another threat that moves.

## What the swarm does

A silent SAM stays in threat memory with confidence falling by 0.05 per tick. An AGM-88 contractor waits 12 ticks, then releases the contract. A moved site is hunted at its last known position, and a jet may bid on it again after the site has moved.
