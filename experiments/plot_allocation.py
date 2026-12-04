"""Static plots for docs/26_Allocation_Experiment_Report.md.

    pip install -r requirements-analysis.txt
    python experiments/plot_allocation.py

Reads results/allocation_v1 and results/weights_v1 (run the matrices first)
and writes PNGs to docs/assets/allocation_v1/.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from wraithnet.experiment import RUNS_FILE, load_matrix, read_rows  # noqa: E402
from wraithnet.experiment_stats import (  # noqa: E402
    _hp_fraction,
    _mean,
    _per_seed,
    _solved,
    bootstrap_ci,
    paired_differences,
)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets" / "allocation_v1"


def _groups(name: str) -> tuple[dict, dict]:
    spec = load_matrix(ROOT / "experiments" / f"{name}.json")
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in read_rows(ROOT / "results" / name / RUNS_FILE):
        if r["outcome"] != "ERROR":
            groups.setdefault((r["cell"], r["preset"]), []).append(r)
    return spec, groups


def _errorbar(ax, x, ci, **kw):
    point, low, high = (v * 100 for v in ci)
    ax.errorbar(x, point, yerr=[[point - low], [high - point]], fmt="o", capsize=3, **kw)


def _per_preset(ax_title, spec, groups, cells, value, ylabel, path, figsize=None):
    presets = list(dict.fromkeys(p for c in spec["cells"] for p in c["presets"]))
    figsize = figsize or (3.2 * len(presets), 3.6)
    fig, axes = plt.subplots(1, len(presets), figsize=figsize, sharey=True)
    for ax, preset in zip(axes, presets):
        for i, cell in enumerate(cells):
            ci = value(cell, preset)
            if ci:
                _errorbar(ax, i, ci, color="C3" if cell.startswith("cnp") else "C0")
        ax.axhline(0, color="grey", lw=0.6)
        ax.set_title(preset)
        ax.set_xticks(range(len(cells)), cells, rotation=60, ha="right", fontsize=8)
    axes[0].set_ylabel(ylabel)
    fig.suptitle(ax_title)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def allocation_plots() -> None:
    spec, groups = _groups("allocation_v1")
    allocators = [c["cell"] for c in spec["cells"] if "jammer_count" not in c["params"]]

    def solved(cell, preset):
        rows = groups.get((cell, preset), [])
        return bootstrap_ci([_solved(r) for r in rows], _mean) if rows else None

    def delta(cell, preset):
        if cell == spec["baseline_cell"]:
            return None
        diffs = paired_differences(
            _per_seed(groups.get((cell, preset), []), _solved),
            _per_seed(groups.get((spec["baseline_cell"], preset), []), _solved),
        )
        return bootstrap_ci(diffs, _mean) if diffs else None

    _per_preset(
        "Missions solved (mean, 95% bootstrap CI)", spec, groups, allocators, solved,
        "solved %", OUT / "solved_by_allocator.png",
    )
    _per_preset(
        f"Paired difference in solve rate vs {spec['baseline_cell']}", spec, groups,
        allocators, delta, "Δ solved (pp)", OUT / "solved_vs_greedy.png",
    )

    sweep = [c for c in spec["cells"] if "jammer_count" in c["params"]]
    presets = list(dict.fromkeys(p for c in sweep for p in c["presets"]))
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.4))
    for preset in presets:
        xs = [c["params"]["jammer_count"] for c in sweep]
        for ax, metric in zip(axes, (_solved, _hp_fraction)):
            cis = [bootstrap_ci([metric(r) for r in groups[(c["cell"], preset)]], _mean) for c in sweep]
            ax.errorbar(
                xs, [ci[0] * 100 for ci in cis],
                yerr=[[(ci[0] - ci[1]) * 100 for ci in cis], [(ci[2] - ci[0]) * 100 for ci in cis]],
                marker="o", capsize=3, label=preset,
            )
    axes[0].set_ylabel("solved %")
    axes[1].set_ylabel("hostile HP destroyed %")
    for ax in axes:
        ax.set_xlabel("jammers")
    axes[0].legend(fontsize=8)
    fig.suptitle("CNP under jamming (mean, 95% bootstrap CI)")
    fig.tight_layout()
    fig.savefig(OUT / "cnp_jammer_sweep.png", dpi=120)
    plt.close(fig)


def weight_plot() -> None:
    spec, groups = _groups("weights_v1")
    base = spec["baseline_cell"]
    cells = [c["cell"] for c in spec["cells"] if c["cell"] != base]

    def delta(cell, preset):
        diffs = paired_differences(
            _per_seed(groups.get((cell, preset), []), _solved),
            _per_seed(groups.get((base, preset), []), _solved),
        )
        return bootstrap_ci(diffs, _mean) if diffs else None

    _per_preset(
        "Weight sensitivity: paired Δ solve rate vs default weights", spec, groups,
        cells, delta, "Δ solved (pp)", OUT / "weight_sensitivity.png", figsize=(11, 5.5),
    )


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    allocation_plots()
    if (ROOT / "results" / "weights_v1" / RUNS_FILE).exists():
        weight_plot()
    print(f"wrote {sorted(p.name for p in OUT.glob('*.png'))}")
