"""Batch runner: N seeded headless missions, one JSON row per run.

    python -m wraithnet.experiment --preset STANDARD --seeds 0-199 --workers 8 --out results/exp-standard
    python -m wraithnet.experiment --matrix experiments/allocation_v1.json --workers 8

Each run is ``wraithnet.main.run_scenario`` on a generated scenario, in its
own worker process. Rows go to ``<out>/runs.jsonl`` as they finish, so a
killed batch keeps what it had and ``--resume`` continues it. The file loads
with ``pandas.read_json(path, lines=True)``.

A matrix file names presets, seeds and cells (allocator, generation params,
config overrides); it writes ``results/<name>/runs.jsonl`` and ``table.md``.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import shutil
import statistics
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from wraithnet import config
from wraithnet.allocators import ALLOCATOR_NAMES
from wraithnet.experiment_stats import matrix_report
from wraithnet.generation_presets import DIFFICULTY_PRESETS, parameters_for_preset
from wraithnet.main import run_scenario
from wraithnet.metrics import build_run_record, git_commit
from wraithnet.scenario_generator import generate_scenario

RUNS_FILE = "runs.jsonl"


def parse_seeds(spec: str) -> list[int]:
    """``"0-3,7,10-11"`` -> ``[0, 1, 2, 3, 7, 10, 11]`` (order kept, no duplicates)."""
    seeds: list[int] = []
    for part in spec.split(","):
        low, dash, high = part.strip().partition("-")
        first = int(low)
        last = int(high) if dash else first
        if last < first:
            raise ValueError(f"empty seed range: {part!r}")
        seeds.extend(range(first, last + 1))
    return list(dict.fromkeys(seeds))


def parse_assignments(items: list[str]) -> dict[str, object]:
    """``["sam_count=3", "group_style=CLUSTERED"]`` -> typed dict.

    Values are Python literals when they parse as one, otherwise plain strings.
    """
    parsed: dict[str, object] = {}
    for item in items:
        key, eq, raw = item.partition("=")
        if not eq or not key:
            raise ValueError(f"expected NAME=value, got {item!r}")
        try:
            parsed[key] = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            parsed[key] = raw
    return parsed


def apply_config_overrides(overrides: dict[str, object]) -> None:
    """Set ``wraithnet.config`` constants for this process.

    ponytail: only constants read as ``config.NAME`` at call time see the new
    value, and nothing detects an override that had no effect. Not covered:
    names imported by value (``from wraithnet.config import NAME``), constants
    used as Pydantic field defaults (grid size, home base), and constants that
    live outside ``config`` (``agents.MAX_CFP_ROUNDS``). Check that a sweep
    moves the result before trusting a flat line; change the read site to
    ``config.NAME`` if such a constant ever needs sweeping.
    """
    for name, value in overrides.items():
        if not name.isupper() or not hasattr(config, name):
            raise ValueError(f"unknown config constant: {name}")
        current = getattr(config, name)
        if isinstance(current, int) and not isinstance(current, bool):
            ok = type(value) is int  # a float tick count would break range()
        elif _is_number(current):
            ok = _is_number(value)
        elif current is None:  # optional limit, e.g. RADIO_RANGE
            ok = value is None or _is_number(value)
        else:
            ok = isinstance(current, (bool, str)) and type(value) is type(current)
        if not ok:
            raise ValueError(
                f"{name} is {type(current).__name__}, cannot take {value!r}"
            )
        setattr(config, name, value)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _hostile_hp(model) -> tuple[int, int]:
    """(destroyed, total) HP over every enemy subject: targets, tanks, corvettes."""
    pairs = [(t.hp_required, t.hp_remaining) for t in model.targets.values()]
    pairs += [
        (u.hp_max, u.hp)
        for u in [*model.tanks.values(), *model.corvettes.values()]
        if u.faction == "ENEMY"
    ]
    return sum(m - max(0, min(m, h)) for m, h in pairs), sum(m for m, _ in pairs)


def run_one(job: dict) -> dict:
    """Worker: generate and fly one seed. Never raises; failures become ERROR rows."""
    allocator = job.get("allocator", "cnp")
    row_base = {
        "preset": job["preset"],
        "generation_seed": job["seed"],
        "params": job["params"],
        "config_overrides": job["config_overrides"],
        "allocator": allocator,
    }
    if job.get("cell") is not None:
        row_base["cell"] = job["cell"]
    overrides = dict(job["config_overrides"])
    if allocator == "cnp_legacy_utility":
        overrides["BID_UTILITY_LEGACY"] = True
    # Pool workers are reused across jobs; put config back for the next one.
    saved = {name: getattr(config, name) for name in overrides if hasattr(config, name)}
    trace_dir = Path(job["trace_dir"]) if job["trace_dir"] else None
    started = time.perf_counter()
    try:
        apply_config_overrides(overrides)
        generated = generate_scenario(
            parameters_for_preset(
                job["preset"], seed=job["seed"], overrides=job["params"] or None
            )
        )
        bridge = asyncio.run(
            run_scenario(
                generated.scenario,
                output_dir=str(trace_dir) if trace_dir else None,
                max_ticks=job["max_ticks"],
                trace=trace_dir is not None,
                allocator="cnp" if allocator == "cnp_legacy_utility" else allocator,
            )
        )
        record = build_run_record(
            bridge.model,
            max_ticks=job["max_ticks"],
            wall_time_s=time.perf_counter() - started,
            preset=job["preset"],
            generation_seed=job["seed"],
            feasible=generated.feasibility.feasible,
            commit=job["commit"] or "unknown",
            agents=bridge.agents,
        )
        record["messages_sent"] = bridge.broker.messages_sent
        record["hp_destroyed"], record["hp_total"] = _hostile_hp(bridge.model)
    except Exception as exc:  # noqa: BLE001 - one bad seed must not sink the batch
        record = {
            "outcome": "ERROR",
            "error": f"{type(exc).__name__}: {exc}",
            "max_ticks": job["max_ticks"],
            "wall_time_s": round(time.perf_counter() - started, 3),
            "git_commit": job["commit"] or "unknown",
        }
    finally:
        for name, value in saved.items():
            setattr(config, name, value)
    record.update(row_base)
    keep = job["keep_traces"]
    if trace_dir is not None and keep == "failed" and record["outcome"] == "SOLVED":
        shutil.rmtree(trace_dir, ignore_errors=True)
        trace_dir = None
    record["trace_path"] = (
        str(trace_dir / "trace.jsonl")
        if trace_dir is not None and (trace_dir / "trace.jsonl").is_file()
        else None
    )
    return record


def read_rows(path: Path) -> list[dict]:
    """Rows written so far. A last line cut short by a kill is ignored."""
    if not path.is_file():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    rows = []
    for index, line in enumerate(lines):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            if index != len(lines) - 1:
                raise
    return rows


def summary_table(rows: list[dict]) -> str:
    """Short text table: outcome counts, median ticks, losses, targets."""
    outcomes = Counter(str(r.get("outcome")) for r in rows)
    flown = [r for r in rows if r.get("outcome") != "ERROR"]
    lines = [f"runs: {len(rows)}"]
    for name in ("SOLVED", "ABORTED", "WIPED", "TICK_CAP", "ERROR"):
        if outcomes[name]:
            lines.append(f"  {name:<9}{outcomes[name]:>5}")
    if flown:
        lines.append(
            f"median ticks: {statistics.median(r['ticks_elapsed'] for r in flown):g}"
        )
        lines.append(f"jets lost: {sum(r['jets_destroyed'] for r in flown)}")
        lines.append(
            "targets destroyed: "
            f"{sum(r['targets_destroyed'] for r in flown)}"
            f" / {sum(r['total_targets'] for r in flown)}"
        )
        causes = Counter(
            str(r["failure_cause"])
            for r in flown
            if r.get("failure_cause")
        )
        if causes:
            lines.append("failure causes:")
            for name, n in causes.most_common():
                lines.append(f"  {name:<20}{n:>5}")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a batch of seeded headless WraithNet missions."
    )
    parser.add_argument("--preset", choices=sorted(DIFFICULTY_PRESETS))
    parser.add_argument(
        "--seeds", type=parse_seeds, help='e.g. "0-199" or "1,4,10-12"'
    )
    parser.add_argument(
        "--out", help="Output directory for runs.jsonl (matrix default: results/<name>)."
    )
    parser.add_argument(
        "--matrix", help="Matrix JSON (presets x seeds x cells); replaces --preset/--seeds."
    )
    parser.add_argument("--allocator", choices=ALLOCATOR_NAMES, default="cnp")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--max-ticks", type=int, default=1000)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip seeds that already have a row in runs.jsonl.",
    )
    parser.add_argument(
        "--keep-traces",
        choices=("none", "failed", "all"),
        default=None,
        help="Which runs keep their trace.jsonl for replay "
        "(default: failed; none for a matrix).",
    )
    parser.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Generation parameter override (repeatable).",
    )
    parser.add_argument(
        "--config-override",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Set a wraithnet.config constant in every worker (repeatable).",
    )
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.matrix is None and None in (args.preset, args.seeds, args.out):
        parser.error("--preset, --seeds and --out are required without --matrix")
    if args.keep_traces is None:
        args.keep_traces = "none" if args.matrix else "failed"
    try:
        args.params = parse_assignments(args.param)
        args.config_overrides = parse_assignments(args.config_override)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def run_batch(args: argparse.Namespace) -> list[dict]:
    """Run every seed not already done; return all rows now in runs.jsonl."""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs_path = out / RUNS_FILE
    existing = read_rows(runs_path)
    if existing and not args.resume:
        raise SystemExit(
            f"{runs_path} already has {len(existing)} rows; "
            "pass --resume to continue it or choose another --out."
        )
    settings = {
        "preset": args.preset,
        "max_ticks": args.max_ticks,
        "params": args.params,
        "config_overrides": args.config_overrides,
        "allocator": args.allocator,
    }
    for row in existing:
        theirs = {key: row.get(key, settings[key]) for key in settings}
        if theirs != settings:
            raise SystemExit(
                f"{runs_path} holds runs made with other settings ({theirs}); "
                "resume with the same settings or choose another --out."
            )
    # A seed with a row is done, ERROR rows included: fix the cause and use a
    # new --out rather than appending a second row for the same seed.
    done = {r["generation_seed"] for r in existing}
    commit = git_commit()
    jobs = [
        {
            "preset": args.preset,
            "seed": seed,
            "max_ticks": args.max_ticks,
            "params": args.params,
            "config_overrides": args.config_overrides,
            "allocator": args.allocator,
            "keep_traces": args.keep_traces,
            "trace_dir": (
                None
                if args.keep_traces == "none"
                else str(out / "traces" / f"{args.preset}-seed-{seed}")
            ),
            "commit": commit,
        }
        for seed in args.seeds
        if seed not in done
    ]
    return _execute(jobs, out, existing, args.workers, commit)


def load_matrix(path: str | Path) -> dict:
    """Matrix spec with every cell's presets, seeds and settings filled in."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    cells = []
    for cell in spec["cells"]:
        allocator = cell.get("allocator", "cnp")
        if allocator not in ALLOCATOR_NAMES:
            raise ValueError(f"cell {cell['cell']!r}: unknown allocator {allocator!r}")
        cells.append(
            {
                "cell": cell["cell"],
                "allocator": allocator,
                "presets": cell.get("presets", spec["presets"]),
                "seeds": parse_seeds(str(cell.get("seeds", spec["seeds"]))),
                "params": cell.get("params", {}),
                "config_overrides": cell.get("config_overrides", {}),
                "baseline": cell.get("baseline", spec.get("baseline_cell")),
            }
        )
    names = [c["cell"] for c in cells]
    if len(set(names)) != len(names):
        raise ValueError("cell names must be unique")
    return {**spec, "cells": cells}


def run_matrix(args: argparse.Namespace) -> tuple[dict, list[dict]]:
    """Run every (cell, preset, seed) without a row yet; return spec and all rows.

    ponytail: resume trusts the cell name; rename a cell whose settings change.
    """
    spec = load_matrix(args.matrix)
    out = Path(args.out or Path("results") / spec["name"])
    out.mkdir(parents=True, exist_ok=True)
    existing = read_rows(out / RUNS_FILE)
    if existing and not args.resume:
        raise SystemExit(
            f"{out / RUNS_FILE} already has {len(existing)} rows; "
            "pass --resume to continue it or choose another --out."
        )
    done = {(r.get("cell"), r["preset"], r["generation_seed"]) for r in existing}
    commit = git_commit()
    max_ticks = int(spec.get("max_ticks", args.max_ticks))
    jobs = [
        {
            "cell": cell["cell"],
            "preset": preset,
            "seed": seed,
            "max_ticks": max_ticks,
            "params": cell["params"],
            "config_overrides": cell["config_overrides"],
            "allocator": cell["allocator"],
            "keep_traces": args.keep_traces,
            "trace_dir": (
                None
                if args.keep_traces == "none"
                else str(out / "traces" / f"{cell['cell']}-{preset}-seed-{seed}")
            ),
            "commit": commit,
        }
        for cell in spec["cells"]
        for preset in cell["presets"]
        for seed in cell["seeds"]
        if (cell["cell"], preset, seed) not in done
    ]
    rows = _execute(jobs, out, existing, args.workers, commit)
    (out / "table.md").write_text(matrix_report(spec, rows), encoding="utf-8")
    return spec, rows


def _execute(
    jobs: list[dict], out: Path, existing: list[dict], workers: int, commit: str | None
) -> list[dict]:
    runs_path = out / RUNS_FILE
    rows = list(existing)
    if jobs:
        with (
            runs_path.open("a", encoding="utf-8") as handle,
            ProcessPoolExecutor(max_workers=workers) as pool,
        ):
            futures = {pool.submit(run_one, job): job for job in jobs}
            for future in as_completed(futures):
                try:
                    row = future.result()
                except Exception as exc:  # noqa: BLE001 - the worker process died
                    job = futures[future]
                    row = {
                        "outcome": "ERROR",
                        "error": f"{type(exc).__name__}: {exc}",
                        "preset": job["preset"],
                        "generation_seed": job["seed"],
                        "max_ticks": job["max_ticks"],
                        "params": job["params"],
                        "config_overrides": job["config_overrides"],
                        "allocator": job["allocator"],
                        "git_commit": commit or "unknown",
                        "trace_path": None,
                    }
                    if job.get("cell") is not None:
                        row["cell"] = job["cell"]
                handle.write(json.dumps(row, sort_keys=True) + "\n")
                handle.flush()
                rows.append(row)
    traces = out / "traces"
    if traces.is_dir() and not any(traces.iterdir()):
        traces.rmdir()
    return rows


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.matrix:
        spec, rows = run_matrix(args)
        print(matrix_report(spec, rows))
        return
    rows = run_batch(args)
    print(summary_table(rows))
    print(f"rows: {Path(args.out) / RUNS_FILE}")


if __name__ == "__main__":
    main()
