# Shared Threat Picture Report (Phase 63)

Matrix `experiments/threat_v1.json`: 7 cells × 4 presets (TRAINING, STANDARD, CONTESTED, NIGHTMARE) × seeds 0–99, 1000-tick cap, 2,800 runs, 12 workers, about 6 minutes. Full tables (bootstrap intervals, all columns) are produced by `python -m wraithnet.experiment --matrix experiments/threat_v1.json --workers 12 --keep-traces none` into `results/threat_v1/table.md`. The `baseline` cell is the "before": the Phase 62 swarm with every Phase 63 switch off. The other cells are the "after".

Cells: `A_memory` threat memory and `DATALINK_THREAT`; `A2_route` memory plus route-sampled exposure; `B_reservations` rounds in flight reserved in the CFP and the award; `C_normalisation` memory plus the normalisation round; `D_ordering` required-first target order; `all` every switch.

## Results

Solved % (95 % bootstrap interval) and the mean per-seed difference against `baseline` in percentage points.

| cell | TRAINING | STANDARD | CONTESTED | NIGHTMARE |
|---|---|---|---|---|
| `baseline` | 100 | 80 [72, 88] | 6 [2, 11] | 1 [0, 3] |
| `A_memory` | 100 | 76 (−4 [−10, +1]) | 6 (+0) | 3 (+2 [0, +5]) |
| `A2_route` | 100 | 76 (−4 [−10, +1]) | 6 (+0) | 4 (+3 [0, +7]) |
| `B_reservations` | 100 | 80 (+0) | 6 (+0) | 1 (+0) |
| `C_normalisation` | 100 | 76 (−4 [−10, +1]) | 6 (+0) | 3 (+2 [0, +5]) |
| `D_ordering` | 100 | 83 (+3 [−1, +8]) | 5 (−1 [−6, +3]) | 2 (+1 [0, +3]) |
| `all` | 100 | 81 (+1 [−5, +7]) | 9 (+3 [−2, +8]) | 3 (+2 [0, +5]) |

HP destroyed (%), jets lost per run, and messages per run, baseline → `all`:

| preset | HP destroyed | jets lost | messages |
|---|---|---|---|
| TRAINING | 100 → 100 | 0.00 → 0.00 | 19 → 19 |
| STANDARD | 95 → 96 | 0.07 → 0.04 | 60 → 65 |
| CONTESTED | 76 → 76 | 0.92 → 0.90 | 145 → 160 |
| NIGHTMARE | 73 → 76 (+3 [+1, +4]) | 1.57 → 1.38 | 482 → 575 |

Rounds per HP is 1.00 in every cell and preset. Mean `reservation_overkill_milli` (baseline → `all`): TRAINING 60 → 60, STANDARD 620 → 600, CONTESTED 1707 → 1579, NIGHTMARE 5534 → 5312. `B_reservations` alone: STANDARD 620 → 620, CONTESTED 1707 → 1707, NIGHTMARE 5534 → 5529.

## What the numbers say

* **No switch changes TRAINING.** Every cell is identical, so the information gain is invisible without threats that bids can avoid.
* **Nothing is a clear win or a clear loss.** Most intervals include zero. The one interval that excludes zero is a gain: `all` on NIGHTMARE destroys 3 points more HP (+1 to +4).
* **Threat memory costs about 5 messages per run** (`DATALINK_THREAT`), and in STANDARD its point estimate is −4 points solved (interval −10 to +1). That is within noise, not evidence of harm, but it is also not a gain.
* **Reservations do nothing measurable.** `B_reservations` equals baseline on solved and HP in every preset and cuts overkill by under 1 % in NIGHTMARE. Rounds per HP is already 1.00 at baseline, so the ceiling is reached; the mechanism is correct (unit-tested) but this scenario set does not produce the over-commit it prevents. Acceptance criterion 3 ("overkill goes down") is therefore met only weakly: it falls 4–7 % in the `all` cell on CONTESTED and NIGHTMARE, and the effect is not separable from the other switches.
* **Ordering helps in the easy-to-medium presets and hurts none beyond noise** (+3 points solved in STANDARD, −1 in CONTESTED, both inside the interval). It also lowers jets lost in STANDARD (0.07 → 0.04).
* **Weights were not retuned** (non-goal). Survival is one term of the utility, so a changed price only changes the award when bidders are close. This report did not measure how often that happens.

## Reduced or skipped

* None of the sweep was reduced: 100 seeds, all four presets.
* Doc 20 row `MissileTrackEvent` is not built. It was already struck in `docs/24_Post_Phase_Changes_Record.md` (never created; missile state is on the trace and in `model.missile_events`).
* Part B step 3 ("on a contractor `REPORT` of a non-hit, reduce the reservation"): the world releases the reservation when the round resolves and the manager reads `unreserved_hp` from the observation, so no new message handling was added. The phase doc allows this path ("without Phase 62 … read `unreserved_hp` through the observation").
* Reservations count rounds in flight (world) and, inside one negotiation, rounds just accepted (`_cfp_raw_hp`). A round accepted by a contractor but not yet fired is not visible to a different manager's later CFP.
* `payload_offered`, `weapon_type` and `bid_utility` stay on `BID` because many existing tests build and read them. `proposals` is now required, and the scalar branch and fabricated snapshot are removed.
* Corvettes are modelled as threat kind `SAM_SITE` with the catalog `sam_engagement_range`; their guns are not modelled as separate contacts.
