"""Medians, bootstrap intervals and paired differences for experiment rows.

Stdlib only, so a clean checkout can build the table without analysis extras.
"""

from __future__ import annotations

import random
import statistics
from collections import Counter
from typing import Callable, Sequence

Interval = tuple[float, float, float]  # (point estimate, low, high)


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float] = statistics.median,
    *,
    resamples: int = 2000,
    level: float = 0.95,
    seed: int = 0,
) -> Interval | None:
    """Percentile bootstrap interval of ``stat``; None for an empty sample."""
    if not values:
        return None
    rng = random.Random(seed)
    draws = sorted(stat(rng.choices(values, k=len(values))) for _ in range(resamples))
    tail = (1.0 - level) / 2.0
    low = draws[int(tail * (resamples - 1))]
    high = draws[int((1.0 - tail) * (resamples - 1))]
    return stat(values), low, high


def paired_differences(a: dict, b: dict) -> list[float]:
    """``a[k] - b[k]`` for every key both have, in key order."""
    return [a[k] - b[k] for k in sorted(set(a) & set(b))]


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _fmt(ci: Interval | None, scale: float = 1.0, digits: int = 0, signed: bool = False) -> str:
    if ci is None:
        return "–"
    sign = "+" if signed else ""
    point, low, high = (x * scale for x in ci)
    return f"{point:{sign}.{digits}f} [{low:{sign}.{digits}f}, {high:{sign}.{digits}f}]"


def _per_seed(rows: list[dict], metric: Callable[[dict], float]) -> dict[int, float]:
    return {r["generation_seed"]: metric(r) for r in rows}


def _solved(r: dict) -> float:
    return 1.0 if r["outcome"] == "SOLVED" else 0.0


def _hp_fraction(r: dict) -> float:
    return r["hp_destroyed"] / r["hp_total"] if r.get("hp_total") else 0.0


def matrix_report(spec: dict, rows: list[dict]) -> str:
    """Markdown tables, one per preset: every cell, with 95% bootstrap intervals.

    Δ columns pair each cell with its ``baseline`` cell (default: the spec's
    ``baseline_cell``) on the same preset and seed.
    """
    base = spec.get("baseline_cell")
    pair_with = {c["cell"]: c.get("baseline", base) for c in spec["cells"]}
    groups: dict[tuple[str, str], list[dict]] = {}
    errors: Counter[tuple[str, str]] = Counter()
    for r in rows:
        key = (r.get("cell") or r.get("allocator", "cnp"), r["preset"])
        if r["outcome"] == "ERROR":
            errors[key] += 1
        else:
            groups.setdefault(key, []).append(r)
    cells = [c["cell"] for c in spec["cells"]]
    presets = list(dict.fromkeys(p for c in spec["cells"] for p in c["presets"]))
    out = [
        f"# {spec['name']}",
        "",
        spec.get("description", ""),
        "",
        "Cells show the point estimate and a 95% percentile bootstrap interval "
        "(2,000 resamples). Solved and HP destroyed are means over runs; ticks is "
        "the median over solved runs; rounds per HP is the median over runs that "
        "destroyed any HP. Outcome mix is SOLVED / ABORTED / WIPED / TICK_CAP. "
        + (
            "Δ columns are the mean per-seed difference in percentage points "
            "against the cell named in `vs`."
            if base
            else ""
        ),
        "",
    ]
    for preset in presets:
        out += [
            f"## {preset}",
            "",
            "| cell | n | solved % | mix | ticks (solved) | jets lost | HP destroyed % "
            "| rounds / HP | distance | messages"
            + (" | vs | Δ solved pp | Δ HP destroyed pp |" if base else " |"),
            "|---" * (13 if base else 10) + "|",
        ]
        for cell in cells:
            cell_base = pair_with[cell]
            base_rows = groups.get((cell_base, preset), [])
            group = groups.get((cell, preset))
            if not group:
                continue
            mix = Counter(r["outcome"] for r in group)
            solved_ticks = [r["ticks_elapsed"] for r in group if r["outcome"] == "SOLVED"]
            efficiency = [
                r["total_missiles_fired"] / r["hp_destroyed"]
                for r in group
                if r.get("hp_destroyed")
            ]
            n = f"{len(group)}" + (f" (+{errors[(cell, preset)]} err)" if errors[(cell, preset)] else "")
            line = [
                f"`{cell}`",
                n,
                _fmt(bootstrap_ci([_solved(r) for r in group], _mean), 100),
                "/".join(str(mix[o]) for o in ("SOLVED", "ABORTED", "WIPED", "TICK_CAP")),
                _fmt(bootstrap_ci(solved_ticks)),
                _fmt(bootstrap_ci([r["jets_destroyed"] for r in group], _mean), digits=2),
                _fmt(bootstrap_ci([_hp_fraction(r) for r in group], _mean), 100),
                _fmt(bootstrap_ci(efficiency), digits=2),
                _fmt(bootstrap_ci([r["total_distance_traveled"] for r in group])),
                _fmt(bootstrap_ci([r.get("messages_sent", 0) for r in group])),
            ]
            if base:
                line.append(f"`{cell_base}`" if cell_base != cell else "–")
                for metric in (_solved, _hp_fraction):
                    diffs = paired_differences(
                        _per_seed(group, metric), _per_seed(base_rows, metric)
                    )
                    line.append(
                        "–"
                        if cell == cell_base
                        else _fmt(bootstrap_ci(diffs, _mean), 100, signed=True)
                    )
            out.append("| " + " | ".join(line) + " |")
        out.append("")
        cause_counts: Counter[tuple[str, str]] = Counter()
        for cell in cells:
            for r in groups.get((cell, preset), []):
                cause = r.get("failure_cause")
                if cause:
                    cause_counts[(cell, str(cause))] += 1
        if cause_counts:
            causes = sorted({c for _cell, c in cause_counts})
            out += [
                "Failure causes (unsolved runs):",
                "",
                "| cell | " + " | ".join(causes) + " |",
                "|---|" + "---|" * len(causes),
            ]
            for cell in cells:
                if not groups.get((cell, preset)):
                    continue
                out.append(
                    "| `"
                    + cell
                    + "` | "
                    + " | ".join(str(cause_counts[(cell, c)]) for c in causes)
                    + " |"
                )
            out.append("")
    return "\n".join(out)
