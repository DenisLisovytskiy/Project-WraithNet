# Coordinated Salvo Report

Phase 70 result. Part A only: simultaneous arrival does not beat spaced arrival, so Parts B was not built.

One corvette, CIWS 40, no SAM, no deck gun. One heavy bomber launches 1–4 AGM-84s. 200 combat seeds per cell. Hits per missile:

| Missiles | Same tick | 1 tick apart | 3 ticks apart | 10 ticks apart |
|---:|---:|---:|---:|---:|
| 1 | 0.135 | 0.135 | 0.135 | 0.135 |
| 2 | 0.445 | 0.448 | 0.455 | 0.438 |
| 3 | 0.577 | 0.592 | 0.595 | 0.560 |
| 4 | 0.649 | 0.646 | 0.655 | 0.625 |

More missiles raise the hit rate, because the gun still fires once per cooldown. Spacing does not change that. An AGM-84 flies at 10 units per tick and the CIWS range is 4, so a missile that survives the first burst is often still inside the envelope on the next tick, when the gun is ready again. Timing the salvo does not take that second shot away.

`SALVO_COORDINATION` was not added.

NIGHTMARE seed 83, default switches: ABORTED at tick 656. With the Phase 65 `all` switches: ABORTED at tick 298. The report 32 tick-cap stall is gone.
