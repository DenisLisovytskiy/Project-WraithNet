# Phase 75 — Release Automation & Outcome Gate

> **LLM implementation prompt:** Assume Phases 0–67 are complete. Read `.github/workflows/tests.yml`, `packaging/BUILDING.md` and `wraithnet/experiment.py` first. Keep the push and pull-request lane as fast as it is now; the sweep runs nightly. Do not publish a release without the owner's approval.

## Goal

A change that makes the swarm worse fails a check, and a tag produces a tested Windows build.

## Why

* The test suite can be green while the swarm gets worse. The solve rate is known only when somebody runs a sweep by hand.
* There are no git tags, no changelog and no release job. The build and its smoke tests are manual.
* From Phase 67 on there are baseline numbers worth protecting.

## Part A — outcome gate

1. Add a small matrix `experiments/gate.json`: the default configuration, 4 presets, seeds 0–49.
2. Commit the expected per-seed results as a baseline file. `results/` stays ignored.
3. The nightly job runs the matrix and compares it seed by seed with the baseline. It fails when the 95% interval of the paired difference is entirely on the bad side, for solve rate or for jets lost, on any preset.
4. Runs are seeded, so any difference at all means behaviour changed. Report that as a notice, not a failure.
5. A pull request that changes behaviour on purpose updates the baseline file in the same commit, so the review shows the effect.

First check that the same seeds give the same results on the CI machine and on Windows. If they do not, keep a baseline per platform and say so.

## Part B — build check

1. A Windows job builds the PyInstaller package on tags and on demand.
2. `WraithNet.exe` runs one short mission without a window and must exit cleanly with a result file. If the packaged program has no such mode, add one flag that uses the existing headless path.
3. The package is uploaded as a build artifact.

## Part C — release

1. One version number in one place, shown in the launcher and written to each trace.
2. `CHANGELOG.md`, starting with the current state. Do not reconstruct 65 phases of history.
3. A tag `v*` runs the full tests, the gate and the build, then creates a **draft** GitHub release with the package and the changelog section. The owner publishes it.
4. Ask the owner which licence applies. No project licence file was found, and one is needed before others can use the code.

## Tests

* The gate fails on a hand-made results file with a clearly lower solve rate and passes on an identical one.
* A missing seed in the results is a failure, not a pass.
* The version in the launcher matches the package.

## Acceptance criteria

1. A deliberate break, such as making every jet decline every second contract, turns the nightly job red.
2. The push and pull-request lane is not slower.
3. The packaged program completes a mission on a clean CI machine.
4. A test tag creates a draft release with a working download.

## Non-goals

* No macOS or Linux packages, no installer, no code signing, no automatic updates.
* No performance gate. Shared CI machines are too noisy for one.
