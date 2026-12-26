# Phase 89 — Learning Environment (optional)

> **Status: UNDECIDED.** Decide after Phase 68. Build it only if somebody intends to train agents with it; as an unused interface it is only maintenance.
>
> **LLM implementation prompt:** Assume Phases 0–68 and 90 are complete. Read `wraithnet/bridge.py`, `wraithnet/allocators.py` and the `Observation` and `ActionIntent` schemas. This phase builds an interface. It does not have to produce a good learned policy.

## Goal

Others can train agents on WraithNet through a standard multi-agent interface, and compare them with the existing swarm.

## Why

* The simulator is seeded, runs without a window and has baselines (`cnp`, `greedy_nearest`, `central_oracle`). That is most of what a learning environment needs.
* Doc 23 and doc 33 left learned agents out because the missions themselves were often unwinnable. Phases 66 and 67 are meant to remove that reason.
* Training on the old missions would teach an agent to fail well. That is why this must not come earlier.

## Part A — the environment

1. A module `wraithnet/env.py` with a PettingZoo `ParallelEnv`: all living jets act on each tick.
2. PettingZoo and its dependencies are an optional install (`pip install .[learn]` or a separate requirements file). The simulator must run without them.
3. The bridge mixes stepping and negotiation today. Split out the part that advances one tick with given intents, and let both the bridge and the environment use it. Do not write a second simulation loop.

## Part B — what an agent decides

Start with the smaller problem: **which target to take**, not how to fly.

* **Action:** one of the known targets, or none. Existing behaviours do the flying, the release and the defence.
* **Observation:** what the jet knows itself, as fixed-size arrays with a mask: own state, the N nearest known targets, the N nearest known threats, the last known positions of other jets. No ground truth.
* **Action mask:** targets this jet cannot deliver a weapon to are not allowed.
* **Reward:** shared by the team. Hit points destroyed, a bonus for solving, a penalty per lost jet. Write down why each part has its weight.

A learned policy can then be plugged in like an allocator, and compared in the same sweep.

## Part C — proof that it works

One example script that trains a small policy on TRAINING missions with a common library. It is an example, kept outside the package.

## Tests

* PettingZoo's own API test passes.
* The same seed and actions give the same run.
* A policy that copies `greedy_nearest` reaches the same solve rate as that allocator, within noise. This shows that the interface loses nothing important.
* A masked action raises an error.
* Without the optional packages, the rest of the program and the test suite run.

## Acceptance criteria

1. The tests above pass.
2. Steps per second are reported for 1 and 12 parallel environments.
3. The example policy beats `random` on TRAINING on seeds that it was not trained on, with an interval clear of zero.
4. A README section shows how to use it in at most 20 lines of code.

## Non-goals

* No claim that a learned swarm is better than CNP.
* No learned flying, no self-play, no language models as agents, and no hosted service.
