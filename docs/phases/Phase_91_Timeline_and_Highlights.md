# Phase 91 — Timeline & Highlights

> **LLM implementation prompt:** Assume Phases 0–65 are complete. This phase depends on none of 66–90. Read `_load_offline_replay` and the playback clock in `viewer3d/app.py`, `viewer3d/motion.py`, and `viewer3d/highlights.py`. It must not change simulation results. Phase 74 uses the seek function from Part A.

## Goal

In a 3D replay, a user can pause, step, change speed, jump to any moment and go straight to the interesting ones.

## Why

* The 3D viewer plays a replay from start to end. It has no pause, step or seek; its playback rate is set only when the program starts.
* The pause, step and restart keys in the README work only in the 2D viewer, and the README does not say so.
* `highlights.py` already works out strikes, losses, jamming and returns for each tick. They are shown once, as they happen.

## Part A — playback control

1. One function `seek(tick)` that sets the whole scene to that moment. Everything that remembers earlier ticks (trails, explosions, wrecks, smooth motion) must be rebuilt or cleared.
2. Pause, step forward and back, restart, and speeds of 0.25×, 0.5×, 1×, 2×, 4× and 8×.
3. Use the same keys as the 2D viewer where they are free. In the 3D viewer the arrow keys already move the editor's map, so check each mode.
4. In live mode, pausing and going back work on the ticks received so far, with a button to return to the live edge.

## Part B — timeline

1. A bar along the bottom with the current tick, the total, and a handle to drag.
2. Coloured marks for: target destroyed, jet lost, first contact with a threat, jet jammed, jet returning. If Phase 74 has added them to the trace, also auctions without bids.
3. When many marks fall together, combine them into one with a number.
4. Pointing at a mark shows what happened. Clicking it jumps there and selects the unit involved.
5. Keys for the next and previous mark.

## Part C — highlight mode

A button that plays only the parts around important marks, a few seconds each, and moves the camera to the unit involved. It reuses the existing chase camera. A jet lost or the last target destroyed ranks above a single strike.

## Tests

* `seek(n)` gives the same scene state as playing from the start to tick n. This is the central test: check positions, visible units and hit points.
* Seeking backwards brings a destroyed target back and removes its wreck.
* Marks are computed from a recorded trace without opening a window.
* 500 marks on a 1000-tick replay are combined and stay readable.
* A trace from before this phase opens.

## Acceptance criteria

1. Jumping to any tick of a 1000-tick NIGHTMARE replay takes under 0.5 s.
2. Dragging the handle stays usable, with at least 15 updates per second.
3. The frame rate during normal playback drops by no more than 5%.
4. The README's control table says which keys work in which viewer, and has a screenshot of the timeline.

## Non-goals

* No changes to the 2D viewer and no video export.
* No editing or branching of a run from a chosen moment.
