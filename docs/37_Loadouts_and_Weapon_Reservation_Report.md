# Loadouts and Weapon Reservation Report

Phase 67 result. Matrices: `experiments/loadouts_v1.json`, `experiments/reserve_v1.json`, `experiments/reservation_v1.json`.

Reproduce:

```
python -m wraithnet.experiment --matrix experiments/loadouts_v1.json --workers 12 --keep-traces none --out results/loadouts_v1b
python -m wraithnet.experiment --matrix experiments/reservation_v1.json --workers 12 --keep-traces none --out results/reservation_v1
```

## Part A — rosters

Radars and SAM sites prefer the AGM-88. Some AGM-65s stay on the roster. Leftover slots follow unmet demand. High targets get a weapon that can be released there. Generator version 7.

Reserve factors were swept at 1.05, 1.2, 1.35, 1.6 and 2.0 on 20 CONTESTED and NIGHTMARE seeds, roster size free. 2.0 was the only cell that put CONTESTED in 30–60% and moved NIGHTMARE toward 20–40%. CONTESTED now allows 16 jets and NIGHTMARE 18, because reserve 2.0 with the old caps failed to generate NIGHTMARE seed 43.

A fixed-size sweep was not the deciding run: the free-size 2.0 cell already landed in the target bands.

Default sweep, 100 seeds, four presets:

| Preset | Phase 66 solved | Phase 67 solved | NO_USABLE_WEAPON (66 → 67) |
|---|---:|---:|---|
| TRAINING | 100 | 100 | — |
| STANDARD | 81 | 93 | 15 → 3 |
| CONTESTED | 8 | 41 | 17 → 10 |
| NIGHTMARE | 5 | 21 | 7 → 8 |

CONTESTED and NIGHTMARE solve rates rose with room to spare. `NO_USABLE_WEAPON` fell on STANDARD and CONTESTED and did not fall on NIGHTMARE. Seeds 0–99 generated on every preset.

### Why AGM-88 plus reserve 2.0 looked worse in doc 33

The throwaway mix spent AGM-88 slots on radars and SAMs and left bunkers short, and the AGM-88 hits with probability 0.9 against 1.0 for the AGM-65. The packer now keeps AGM-65s for bunkers and high ground, and reserve 2.0 is judged on that roster. On this generator the combination is the new default, not a regression.

## Part B — reservation

`WEAPON_RESERVATION` stays default off.

| Preset | Off solved | On solved |
|---|---:|---:|
| TRAINING | 100 | 100 |
| STANDARD | 93 | 92 |
| CONTESTED | 41 | 41 |
| NIGHTMARE | 21 | 22 |

On 20 seeds per STANDARD/CONTESTED/NIGHTMARE, off-role AGM-65 shots were 517 with the switch off and 510 with it on. That is not a halving. Criterion 2 is not met. The unit tests still hold: a jet with a JDAM and an AGM-65 offers the JDAM at a SAM while a radar lives, and an AGM-65-only jet still bids.
