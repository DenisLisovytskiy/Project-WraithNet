# 26 — Allocation Experiment Report (Phase 61)

**Question.** Is the Contract Net swarm better than a trivial rule? How far is it from a planner that sees everything? What does it lose as the radio gets worse?

**Short answer.** It isn't better. On no preset does CNP beat `greedy_nearest` by a margin the intervals can resolve. On STANDARD, central planners show a ceiling about 17 percentage points above it: 9 of those points are the cost of negotiating instead of planning centrally, and 8 are the cost of fog. On NIGHTMARE, CNP loses more jets than even the random allocator. Jamming, at the levels the generator allows, has no effect we can measure. Most bid weights do nothing at all.

Every number below comes from two commands, run on commit `ab4dd42` (plots from the same rows):

```bash
python -m wraithnet.experiment --matrix experiments/allocation_v1.json   # 4,000 runs
python -m wraithnet.experiment --matrix experiments/weights_v1.json      # 3,400 runs
pip install -r requirements-analysis.txt && python experiments/plot_allocation.py
```

Each writes `results/<name>/runs.jsonl` and `results/<name>/table.md`. The tables below are copied from those files. Runs are deterministic per seed, so a rerun on the same commit reproduces them. Only the bootstrap intervals can shift by a point or so, because rows arrive in a different order.

## Setup

- **Allocators** (`wraithnet/allocators.py`). The baselines replace the CFP round in the bridge. Each tick they assign idle jets and write the result into the same commitment that a CNP award writes. Flying, weapons, sensors, metrics and traces are shared, so differences come from allocation only.

  | name | rule |
  |---|---|
  | `cnp` | the current system (default; byte-identical to Phase 60, checked by the equivalence fixture) |
  | `cnp_legacy_utility` | CNP, but every bid is scored with the pre-Phase-45 scalar utility (weapon fit, payload, distance) |
  | `random` | each idle jet, in id order, takes a seeded-random live target it has a weapon for |
  | `greedy_nearest` | repeatedly assign the closest (jet, target) pair with a suitable weapon |
  | `central_oracle` | ground truth; max-total-utility matching (Hungarian, `max_utility_matching`) with the jets' own bid utility, repeated while targets still need damage |
  | `central_fog` | same solver, restricted to the union of what the jets currently know |

- **Baselines ignore jamming.** They aren't on the radio, so a jammed jet still gets its assignment. The only messages they send are the datalink's sensor sharing, which is why their `messages` column is about half of CNP's. Every baseline result below carries this advantage.
- **Matrix** (`experiments/allocation_v1.json`): TRAINING, STANDARD, CONTESTED and NIGHTMARE presets, seeds 0–99, `max_ticks` 1000. The six allocators make 2,400 runs. The CNP jammer sweep (0, 2, 4 and 8 jammers) adds 1,600 more.
- **Statistics** (`wraithnet/experiment_stats.py`). Rates are means and ticks are medians, each with a 95% percentile bootstrap interval (2,000 resamples). The Δ columns are mean per-seed paired differences against `greedy_nearest`. Each seed produces the same scenario for every allocator, so pairing removes the scenario-to-scenario variance.

### Simplifications in the baselines

- Baselines assign only idle jets and never reassign a jet that is already committed. CNP behaves the same way.
- `random` and `greedy_nearest` use the same fog union as `central_fog`. Only `central_oracle` sees the truth.
- Coverage is counted in expected milli-damage: rounds × damage per hit × base hit probability. A guided round still in flight counts as coverage, so the baselines can briefly over-assign a target.
- The spec lists *overkill*, but it is only defined for CNP awards, so it isn't comparable here. *Rounds per HP destroyed* stands in for it.

## Results

![Solve rate per allocator](assets/allocation_v1/solved_by_allocator.png)

![Paired difference in solve rate vs greedy_nearest](assets/allocation_v1/solved_vs_greedy.png)

### STANDARD (n = 100 per cell)

| cell | solved % | mix S/A/W/T | ticks (solved) | jets lost | HP destroyed % | messages | Δ solved pp vs greedy | Δ HP destroyed pp |
|---|---|---|---|---|---|---|---|---|
| `cnp` | 80 [73, 88] | 80/20/0/0 | 190 [177, 206] | 0.07 [0.02, 0.12] | 95 [94, 97] | 60 [58, 64] | −6 [−13, +1] | **−2 [−3, −1]** |
| `cnp_legacy_utility` | 84 [76, 91] | 84/16/0/0 | 191 [177, 208] | 0.08 [0.03, 0.13] | 96 [94, 97] | 61 [58, 64] | −2 [−9, +5] | −1 [−2, +0] |
| `random` | 85 [78, 92] | 85/15/0/0 | 191 [176, 200] | 0.04 [0.01, 0.08] | 98 [96, 99] | 32 [30, 34] | −1 [−9, +6] | +1 [−1, +2] |
| `greedy_nearest` | 86 [79, 92] | 86/14/0/0 | 186 [170, 198] | 0.08 [0.03, 0.13] | 97 [95, 98] | 31 [29, 34] | – | – |
| `central_oracle` | 97 [93, 100] | 97/3/0/0 | 188 [181, 202] | 0.02 [0.00, 0.05] | 99 [98, 100] | 32 [28, 34] | **+11 [+5, +17]** | **+2 [+1, +3]** |
| `central_fog` | 89 [83, 95] | 89/11/0/0 | 191 [182, 204] | 0.07 [0.02, 0.12] | 97 [96, 99] | 32 [31, 35] | +3 [−2, +8] | +0 [−1, +1] |

### CONTESTED (n = 100 per cell)

| cell | solved % | mix S/A/W/T | ticks (solved) | jets lost | HP destroyed % | messages | Δ solved pp vs greedy | Δ HP destroyed pp |
|---|---|---|---|---|---|---|---|---|
| `cnp` | 6 [2, 11] | 6/94/0/0 | 406 [344, 444] | 0.92 [0.77, 1.07] | 76 [73, 79] | 145 [136, 153] | −3 [−8, +2] | −0 [−3, +2] |
| `cnp_legacy_utility` | 6 [2, 11] | 6/94/0/0 | 406 [344, 444] | 0.94 [0.78, 1.10] | 76 [73, 79] | 145 [134, 153] | −3 [−8, +2] | +0 [−2, +2] |
| `random` | 8 [3, 14] | 8/92/0/0 | 445 [301, 505] | 0.94 [0.78, 1.12] | 76 [73, 79] | 84 [75, 90] | −1 [−7, +5] | −0 [−3, +3] |
| `greedy_nearest` | 9 [4, 15] | 9/91/0/0 | 402 [309, 450] | 0.87 [0.71, 1.04] | 76 [73, 79] | 87 [78, 96] | – | – |
| `central_oracle` | 11 [6, 17] | 11/89/0/0 | 409 [325, 431] | 0.92 [0.76, 1.07] | 76 [74, 79] | 81 [71, 88] | +2 [−4, +8] | +0 [−3, +3] |
| `central_fog` | 8 [3, 14] | 8/92/0/0 | 408 [394, 451] | 0.86 [0.70, 1.02] | 78 [75, 81] | 86 [77, 94] | −1 [−5, +3] | +2 [−1, +4] |

### NIGHTMARE (n = 100 per cell)

| cell | solved % | mix S/A/W/T | ticks (solved) | jets lost | HP destroyed % | messages | Δ solved pp vs greedy | Δ HP destroyed pp |
|---|---|---|---|---|---|---|---|---|
| `cnp` | 1 [0, 3] | 1/99/0/0 | 449 | 1.57 [1.33, 1.80] | 73 [70, 76] | 482 [438, 522] | −1 [−5, +2] | −2 [−4, +0] |
| `cnp_legacy_utility` | 3 [0, 7] | 3/97/0/0 | 547 [449, 622] | 1.61 [1.37, 1.85] | 73 [70, 76] | 485 [434, 524] | +1 [−3, +5] | −2 [−4, +0] |
| `random` | 7 [3, 12] | 7/93/0/0 | 421 [391, 612] | 1.09 [0.89, 1.29] | 78 [75, 81] | 342 [300, 366] | **+5 [+0, +10]** | **+3 [+0, +5]** |
| `greedy_nearest` | 2 [0, 5] | 2/98/0/0 | 461 [437, 485] | 1.44 [1.23, 1.65] | 75 [72, 78] | 326 [283, 354] | – | – |
| `central_oracle` | 8 [3, 14] | 8/92/0/0 | 438 [371, 453] | 1.06 [0.87, 1.26] | 80 [78, 83] | 346 [316, 379] | **+6 [+2, +11]** | **+5 [+3, +8]** |
| `central_fog` | 7 [2, 12] | 7/93/0/0 | 445 [425, 518] | 1.24 [1.01, 1.48] | 77 [74, 80] | 334 [313, 356] | **+5 [+1, +10]** | +2 [−0, +4] |

### TRAINING

All six allocators solve 100 of 100 seeds and lose no jets, so TRAINING can't separate them. The only differences are cost: median ticks run from 90 (`cnp`, `greedy_nearest`, `central_fog`) to 100 (`central_oracle`), and CNP sends 19 messages against the baselines' 8.

### Extra paired comparisons

These come from the same rows (n = 100, mean per-seed difference, 95% bootstrap interval):

| preset | comparison | Δ solved pp | Δ jets lost |
|---|---|---|---|
| STANDARD | `cnp` − `central_fog` (cost of negotiating) | **−9 [−17, −1]** | +0.00 [−0.04, +0.04] |
| STANDARD | `central_fog` − `central_oracle` (cost of fog) | **−8 [−14, −2]** | +0.05 [−0.01, +0.11] |
| STANDARD | `cnp` − `cnp_legacy_utility` | −4 [−9, +0] | −0.01 [−0.03, +0.00] |
| NIGHTMARE | `cnp` − `central_fog` | **−6 [−11, −2]** | **+0.33 [+0.12, +0.56]** |
| NIGHTMARE | `cnp` − `random` | **−6 [−11, −2]** | **+0.48 [+0.26, +0.72]** |
| CONTESTED | `cnp` − `central_fog` | −2 [−7, +2] | +0.06 [−0.07, +0.19] |

## Reading the numbers

**1. Greedy matches CNP on every preset.** No Δ against `greedy_nearest` excludes zero in CNP's favour. On STANDARD, CNP destroys 2 pp less hostile HP than greedy (interval [−3, −1]). This is probably because the CNP bid is dominated by the same distance and weapon-fit terms greedy uses (see point 5), while the claim, timeout and re-auction machinery adds delay.

**2. The negotiation itself costs about 9 pp on STANDARD.** `central_fog` uses the same knowledge the jets have and the same utility they bid with, but solves the assignment jointly. It beats CNP by 9 pp. Sequential, first-come auctions miss globally better pairings. The hand-built test in `tests/test_allocators.py` shows this: the nearest pairing is worth 0.7 and the swap is worth 2.3.

**3. Fog costs about another 8 pp on STANDARD.** The oracle beats `central_fog` by 8 pp [−14, −2]. Better sensing or sharing would help even a perfect planner.

**4. On NIGHTMARE, CNP loses more jets than random.** CNP loses 1.57 jets per mission against 1.09 for random and 1.06 for the oracle, a paired difference of +0.48 [+0.26, +0.72] vs random. Its solve rate (1%) is also 6 pp below random's. The most likely cause is that CNP keeps sending the best bidder at contested targets and re-auctions them after a loss. A random spread puts less weight on the most dangerous target. This is the clearest thing CNP does worse than a baseline.

**5. Risk-aware scoring (Phase 45) almost never runs.** `cnp_legacy_utility` is statistically indistinguishable from `cnp` on every preset. On STANDARD it's slightly ahead (−4 pp [−9, +0] for `cnp`). An instrumented run explains why. On seeds 0–9, only 116 of 2,825 bid proposals on STANDARD (4%) and 121 of 6,008 on CONTESTED (2%) took the risk-aware path. Everything else was scored with no known threat and fell back to the legacy formula. Most bids are made before anyone has seen a SAM.

**6. Jamming has no measurable effect.** Across 0, 2, 4 and 8 jammers, every Δ against the 0-jammer cell has an interval that includes zero, on every preset.

![CNP under jamming](assets/allocation_v1/cnp_jammer_sweep.png)

The jammers are working. An instrumented run on seeds 0–9 with 8 jammers found that 22% (STANDARD) and 18% (CONTESTED) of messages had a jammed sender or receiver. CNP tolerates it because a lost CFP or bid just gets re-issued on a later tick. The intervals are wide (about ±10 pp), so a small effect could still hide in them. Phase 62's radio range, latency and loss are the next sweep axes.

The jammer cells pin `jammer_count`, which the presets otherwise draw per seed. So `cnp_jammers_0` is a different scenario from plain `cnp`, and the sweep pairs only within itself. Three NIGHTMARE seeds (65 at 2 jammers; 30 at 4 and 8) fail scenario generation (`AUTO_BALANCE_CAPACITY`). They appear as `99 (+1 err)` and are excluded.

**7. CONTESTED is decided by something other than allocation.** Every allocator, the oracle included, solves 6–11% and destroys about 76% of hostile HP. The interval for every pair includes zero. Most missions end ABORTED whoever assigns the targets, so the abort and threat logic is the bottleneck there, not the auction.

**8. CNP costs about twice the radio traffic.** It sends 60 vs 31 messages on STANDARD and 482 vs 326 on NIGHTMARE. That cost would be worth paying for decentralisation, but in these numbers it doesn't buy better outcomes.

**9. Rounds per HP destroyed is 1.00 for nearly every cell.** Every jet round fired is one HP, so the metric can't separate the allocators at this granularity.

## Part E — weight sensitivity

`experiments/weights_v1.json` runs CNP on STANDARD and CONTESTED with seeds 0–99. Each weight is moved one at a time to two values via `--config-override` and paired per seed against the default weights.

![Weight sensitivity](assets/allocation_v1/weight_sensitivity.png)

| override | STANDARD Δ solved pp | CONTESTED Δ solved pp | effect |
|---|---|---|---|
| `SCARCE_WEAPON_OFF_ROLE_FACTOR=1` (no scarcity penalty) | **−25 [−34, −17]** | **−5 [−10, −1]** | large; the only weight that matters |
| `SCARCE_WEAPON_OFF_ROLE_FACTOR=0.25` | +0 [+0, +0] | +0 [+0, +0] | none |
| `UTILITY_W1=0` (payload term off) | +0 [+0, +0] | +3 [−1, +8] | not resolvable |
| `UTILITY_W2=0` (distance term off) | +1 [−6, +8] | −2 [−7, +3] | not resolvable |
| `UTILITY_W1=2`, `UTILITY_W2=1` | +0 [+0, +0] | +0 [+0, +0] | none |
| `UTILITY_W_WEAPON=5` / `20` | +0 [+0, +0] | +0 [+0, +0] | none |
| `BID_W_CAPABILITY`, `BID_W_REACH`, `BID_W_SURVIVAL`, `BID_W_RECOVERY` (both values each) | +0 [+0, +0] | +0 [+0, +0] | none |

Removing the scarce-weapon penalty is the only change that moves outcomes. Off-role jets then spend scarce weapons on the wrong targets, and STANDARD drops 25 pp. Halving the penalty changes nothing, so the default (0.5) sits on the safe side of a threshold.

The four risk-aware `BID_W_*` weights and `UTILITY_W_WEAPON` don't change a single outcome at either value. For `BID_W_*`, the reason is point 5: the risk-aware formula prices only 2–4% of bids. For `UTILITY_W_WEAPON`, scaling the weapon term by 0.5× or 2× never flips which bidder wins in these scenarios. These are candidates for removal. Alternatively, for `BID_W_*`, the risk path could be made to fire, which means sharing threats before the first auction. That's a change to when threats are known, not to the weights.

The full per-cell table (n = 100 everywhere, no errors) is `results/weights_v1/table.md` after the command above.

## What this means for Phases 62–65

- CNP has to beat `greedy_nearest` and close the 9 pp gap to `central_fog` on STANDARD before decentralisation can be called an advantage instead of a cost.
- The NIGHTMARE jet-loss gap (+0.48 vs random) is the sharpest failure. Whatever drives repeated sends into the same defended target should be fixed first.
- Each later phase should rerun `experiments/allocation_v1.json` and report its Δ against this report's numbers on the same seeds.
