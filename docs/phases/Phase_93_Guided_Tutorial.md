# Phase 93 — Guided Tutorial

> **LLM implementation prompt:** Assume Phases 0–68, 74 and 91 are complete. Build this late: it describes the program, so every later change to the viewer can break it. Read `launcher/dispatch.py`, the editor's opening screen in `viewer3d/editor.py`, and "How the swarm thinks" in `README.md`.

## Goal

Somebody who opens WraithNet for the first time understands within ten minutes what the swarm is doing and why.

## Why

* The program opens in an editor with many settings. Nothing there says what a contract net is or what to look at.
* The interesting part, jets negotiating, cannot be seen without knowing where to look. Phases 74 and 91 make it visible; this phase points at it.

## Part A — lessons

Four short missions, each a scenario file with a fixed seed and a list of steps:

| Lesson | Shows |
|---|---|
| 1. One target | an announcement, bids, an award, a strike |
| 2. The right weapon | why the nearest jet does not always win |
| 3. A jet is lost | how the swarm notices and gives the task to another jet |
| 4. Change something | the user moves a SAM site in the editor, runs the mission again and compares |

A step has a text of at most two sentences, a tick or an event at which it appears, and optionally something to highlight. Playback pauses at each step.

## Part B — in the program

1. A `TUTORIAL` button on the opening screen. On the first start, one line points to it. It never starts by itself.
2. Next, back and exit at any time.
3. Steps react to what happens in the run ("first award"), not to fixed tick numbers, so that small changes in the simulation do not break them.
4. Lessons are data files. Adding a fifth lesson needs no code.

## Part C — help while working

Short explanations when pointing at a setting in the generator panel: what it does and what a higher value means. Take the texts from the field descriptions in `GenerationParameters`, and fill in missing ones there.

## Tests

* Every lesson runs without a window, and each of its events really occurs. This runs in the normal test lane, so that a change in the simulation that breaks a lesson is noticed at once.
* Every lesson's mission is solved, except where failing is the point.
* Leaving the tutorial at any step returns to a working editor.
* Every setting in the generator panel has an explanation.

## Acceptance criteria

1. Three people who do not know the project do the tutorial. Afterwards each can say in their own words how a target is assigned. Write down where they got stuck and fix it.
2. All four lessons together take at most ten minutes.
3. The packaged program contains the lessons.

## Non-goals

* No voice, no video, no achievements.
* Only in English at first. The texts are in the data files, so a translation is possible later.
