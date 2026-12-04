# Report 27 — Radio-True Coordination (Phase 62)

**Matrix:** `experiments/radio_v1.json`. 15 cells × 4 presets × seeds 0–99 = 6,000 runs, 1000-tick cap, 0 errors. Rerun with `python -m wraithnet.experiment --matrix experiments/radio_v1.json --workers 12 --keep-traces none`; the full table lands in `results/radio_v1/table.md`.

## Result

With every Phase 62 part on and a perfect radio (zero latency, no loss, unlimited range), the swarm solves as often as the Phase 60 baseline: the per-seed difference is +0 pp on TRAINING, +3 pp on STANDARD, −1 pp on CONTESTED and +2 pp on NIGHTMARE, and every 95 % interval contains zero. The cost is radio traffic: about twice as many messages (STANDARD 60 → 121 per run), mostly claim re-announcements and heartbeats.

Rounds fired per HP destroyed stays at 1.00 in every cell. Re-auctioning on REPORT FAILED or a missed heartbeat therefore does not cause measurable over-assignment.

Degrading the link costs little. At four ticks of latency STANDARD drops 3 pp (interval −12 to +6), and missions take about 9 % longer. Losing 40 % of all deliveries leaves the solve rate unchanged. Every jet sees targets with its own sensors and most tasks go to one jet, so a lost CFP or ACCEPT just retries on a later tick.

## Solved % (Δ vs baseline, per-seed mean, 95 % bootstrap interval)

| cell | TRAINING | STANDARD | CONTESTED | NIGHTMARE | messages (STANDARD) |
|---|---|---|---|---|---|
| `baseline` (all switches off) | 100 | 80 | 6 | 1 | 60 |
| `A_lifecycle` | 100 (+0) | 80 (+0) | 6 (+0) | 1 (+0) | 70 |
| `B_claims` | 100 (+0) | 83 (+3 [−2, +8]) | 6 (+0) | 2 (+1) | 106 |
| `C_range80_relay` | 100 (+0) | 80 (+0) | 5 (−1) | 2 (+1) | 61 |
| `D_knowledge` | 100 (+0) | 81 (+1) | 5 (−1) | 2 (+1) | 62 |
| `all` (A+B+D, perfect link) | 100 (+0) | 83 (+3 [−3, +9]) | 5 (−1 [−4, +2]) | 3 (+2 [+0, +5]) | 121 |
| `all_range120_relay` | 100 | 83 (+3) | 6 (+0) | 3 (+2) | 120 |
| `all_range80_relay` | 100 | 84 (+4) | 6 (+0) | 4 (+3) | 122 |
| `all_range40_relay` | 100 | 79 (−1 [−7, +5]) | 8 (+2) | 3 (+2) | 118 |
| `all_latency1` | 100 | 84 (+4) | 8 (+2) | 3 (+2) | 110 |
| `all_latency2` | 100 | 80 (+0) | 9 (+3) | 3 (+2) | 114 |
| `all_latency4` | 100 | 77 (−3 [−12, +6]) | 6 (+0) | 4 (+3) | 123 |
| `all_loss05` | 100 | 87 (+7 [+0, +14]) | 6 (+0) | 2 (+1) | 118 |
| `all_loss20` | 100 | 81 (+1) | 8 (+2) | 2 (+1) | 110 |
| `all_loss40` | 100 | 80 (+0 [−10, +10]) | 10 (+4) | 2 (+1) | 106 |

TRAINING median solve time rises from 90 ticks (baseline) to 100 at 40-unit range and 112 at four ticks of latency. No cell loses more jets than baseline outside the bootstrap noise.

## How often the new machinery fired (mean per run, all presets)

| cell | REPORT received | heartbeat lost | claim conflict lost | contractor stood down |
|---|---|---|---|---|
| `A_lifecycle` | 1.65 | 0.64 | – | – |
| `B_claims` | – | – | 0.01 | 0.01 |
| `all` | 2.31 | 0.92 | 0.00 | 0.01 |
| `all_range40_relay` | 1.11 | 2.33 | 0.00 | 0.06 |
| `all_latency4` | 0.72 | 0.63 | 7.20 | 0.01 |
| `all_loss40` | 0.19 | 0.79 | 0.05 | 0.01 |

A missed heartbeat is now how a manager learns that a contractor was shot down. With latency, claim conflicts become common (7 per run at four ticks), because two jets can claim the same target before either hears the other. Almost all of these conflicts resolve before an award, so contractors are rarely stood down.

## Notes

- The STANDARD +7 pp at 5 % loss is the only interval that excludes zero, and only just. Among 56 cell–preset comparisons, one that marginal is expected by chance. No mechanism links light loss to more solves.
- Link checks and jamming are judged when a message is sent, not when it arrives (`ponytail:` note in `broker.py`).
- The legacy broker registry and the bridge's loss notification remain for runs with the switches off. The equivalence fixture and the golden summary are unchanged apart from the new empty `radio_events` field.
