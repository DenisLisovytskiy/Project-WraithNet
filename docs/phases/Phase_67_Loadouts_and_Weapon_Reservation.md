# Phase 67 — Loadouts & Weapon Reservation

> **Status: DONE (2026-12-27).** AGM-88 preference, leftover-slot fill from unmet demand, CONTESTED/NIGHTMARE reserve 2.0. Sweep in [report 37](../37_Loadouts_and_Weapon_Reservation_Report.md): CONTESTED 8 → 41, NIGHTMARE 5 → 21. `WEAPON_RESERVATION` is built and defaults off: it did not halve off-role AGM-65 shots, and STANDARD solved 93 → 92.

> **LLM implementation prompt:** Assume Phases 0–66 are complete. Read `docs/33_Failure_Analysis_and_Phases_66_75_Roadmap.md` §1.3 and §2, then `_pack_payloads_for_demand` and `_auto_balanced_roster` in `wraithnet/scenario_generator.py`. Part A changes generated scenarios and needs a `GENERATOR_VERSION` bump. Part B changes agent behaviour and goes behind a `config.py` switch. Judge them separately.

## Goal

Generated jets carry a sensible mix of weapons, and the swarm keeps the weapon only it can use for the target only that weapon can kill.

## Why

* No scenario in the 300-mission baseline carries an AGM-88, although the README lists it as the radar and SAM hunter. `_WEAPON_PREFERENCE` puts the AGM-65 first for radars and the JDAM first for SAM sites, and the packer takes the first one that fits.
* Preferring the AGM-88 for radars and SAM sites raised STANDARD by 11 points [+2, +21] and cut jets lost on CONTESTED by 0.26 and on NIGHTMARE by 0.40.
* Raising the reserve factor to 2.0 with up to 16 jets took CONTESTED from 6 to 40 solved and NIGHTMARE from 1 to 40.
* 19–44% of AGM-65s went to targets other than radars. On STANDARD, in 91 of those 92 shots a JDAM was still available, 65 times on the shooter itself.

## Part A — rosters

1. Prefer the AGM-88 for `SAM_SITE` and `MOBILE_RADAR`, but keep some AGM-65s for radars. The AGM-88 needs an emitting target.
2. Fill leftover slots according to unmet demand. Today `fill_order` starts with the JDAM, which costs one slot, so every spare slot becomes a JDAM.
3. For targets above the JDAM ceiling (Phase 66), pack a weapon that can be released there.
4. Choose new reserve factors per preset from a sweep of 1.05, 1.2, 1.35, 1.6 and 2.0. Run it twice, once with the roster size fixed and once with it free, because the measurement in doc 33 mixed ammunition with extra jets.
5. Find out why AGM-88 plus reserve 2.0 did worse than reserve 2.0 alone (29 against 40 on CONTESTED, 7 against 40 on NIGHTMARE). Use the Phase 66 failure causes. Do not ship the combination before this is explained.

NIGHTMARE should stay hard. Aim for a rate that leaves room to tell a good swarm from a bad one, about 30–60% on CONTESTED and 20–40% on NIGHTMARE, not for the highest number.

## Part B — keep scarce weapons for their targets

Behind the switch `WEAPON_RESERVATION`, default off:

1. A bidder does not offer a weapon that is the only type able to kill some other known, living target, if it also has a different weapon that can be released at this one. This is a rule, not another weight: `SCARCE_WEAPON_OFF_ROLE_FACTOR` already halves the score and has not stopped it.
2. `config.SCARCE_WEAPON_ROLES` lists only `MOBILE_RADAR` for the AGM-88, so using one on a SAM site is penalised too. Add `SAM_SITE`.
3. When only another jet has the better weapon, the bidder still bids, with a lower score. It must never leave a target without any bid.

## Tests

* Generated STANDARD and CONTESTED rosters with SAM sites contain at least one AGM-88.
* A roster for targets on high ground contains enough rounds that can be released there.
* A jet with a JDAM and an AGM-65 offers the JDAM for a SAM site while a radar is alive, and the AGM-65 once no radar is left.
* A jet with only an AGM-65 still bids on a SAM site.

## Acceptance criteria

1. Sweep of 100 seeds on 4 presets, Part A: the solve rate on CONTESTED and NIGHTMARE rises with an interval clear of zero, and `NO_USABLE_WEAPON` failures fall.
2. Part B, on the new rosters: off-role AGM-65 shots at least halved where a JDAM could be used, and solve rate not lower.
3. No generation failures over seeds 0–99 on any preset. The throwaway version had 2 on NIGHTMARE.
4. The new baselines are in a report and the README's sample mission numbers are updated.

## Non-goals

* No new weapons and no changes to weapon damage, range or hit probability.
* No loadout optimiser. The packer stays greedy.
