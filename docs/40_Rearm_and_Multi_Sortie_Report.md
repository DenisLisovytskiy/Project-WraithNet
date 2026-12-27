# Rearm and Multi-Sortie Report

Phase 69 result. Matrix: `experiments/rearm_v1.json`. Reproduce:

```
python -m wraithnet.experiment --matrix experiments/rearm_v1.json --workers 8 --keep-traces none --out results/rearm_v1c
```

## Parts A and B

`base_supplies` is optional. Absent, a landing jet still leaves play. Present, the jet sits in `TURNAROUND`, takes a service slot, and takes off with fuel and a reload drawn from the stock. The reload uses the Phase 67 preference order, skips weapons that cannot be released on that target, and does not give two jets the same last round. `_undeliverable` is cleared on takeoff. A jet on the ground is jammed, cannot bid, and is not engaged.

The sweep attaches one extra copy of the starting roster (`base_rearm`). Same seeds, same starting loadouts.

| Preset | Off solved | On solved | NO_USABLE_WEAPON off → on | Ticks to solve off → on |
|---|---:|---:|---|---|
| TRAINING | 100 | 100 | — | 89 → 89 |
| STANDARD | 93 | 100 | 3 → 0 | 169 → 174 |
| CONTESTED | 39 | 70 | 10 → 7 | 264 → 308 |
| NIGHTMARE | 21 | 58 | 7 → 2 | 337 → 386 |

`NO_USABLE_WEAPON` fell on CONTESTED and NIGHTMARE. Ticks to solve rose, as expected. No run ended at the tick cap.

## Part C

Median mission length on the Phase 67 rosters was about 350 ticks on CONTESTED and 320 on NIGHTMARE; a median jet flew far fewer. Capacities are now 180 / 540 / 720 for interceptor / strike fighter / heavy bomber, keeping the old 1 : 3 : 4 ratios. A jet still uses bingo fuel against the trip home, and stays if one more known target fits with that trip (`tour_fuel_ok`).

On the off cell, BINGO returns appeared on CONTESTED and NIGHTMARE. A scan of seeds 0–29 on STANDARD, CONTESTED and NIGHTMARE found no dry-tank loss. The off-cell solve rates after the fuel change are STANDARD 93, CONTESTED 39, NIGHTMARE 21.
