"""
Facility-kill Monte Carlo (keep/remove only).

Kill facility at rate f:
  • remove all of its DELIVERED → READY_* process edges
  • drop it from BOM supply options
  • do NOT alter any edge weights

GPU is buildable iff every required BOM node still has ≥1 living facility.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graph_scope import ProcessEdge, ScopedGraph, SupplyOption


@dataclass
class ShockState:
    """dead facilities ⟺ those facilities' process edges are removed."""

    dead_facilities: set[str]
    removed_process_edges: list[ProcessEdge]


@dataclass
class TrialResult:
    buildable: bool
    n_failed_facilities: int = 0
    n_removed_process_edges: int = 0
    n_nodes_partially_hit: int = 0
    spof_facilities: list[str] = field(default_factory=list)
    uncovered_node: str | None = None


def _facilities_on_node(opts: list[SupplyOption]) -> set[str]:
    return {fid for opt in opts for fid in opt.facility_ids}


def _option_alive(opt: SupplyOption, dead: set[str]) -> bool:
    return any(fid not in dead for fid in opt.facility_ids)


def apply_shocks(
    scoped: ScopedGraph, f_rate: float, rng: np.random.Generator
) -> ShockState:
    dead = {fid for fid in scoped.all_facilities if rng.random() < f_rate}
    removed = [
        edge
        for fid in dead
        for edge in scoped.process_edges_by_facility.get(fid, [])
    ]
    return ShockState(dead_facilities=dead, removed_process_edges=removed)


def residual_spofs(scoped: ScopedGraph, dead: set[str]) -> list[str]:
    """Facilities that are the unique remaining cover for ≥1 required node."""
    spofs: set[str] = set()
    for opts in scoped.options_by_node.values():
        if not opts:
            continue
        live = [fid for fid in _facilities_on_node(opts) if fid not in dead]
        if len(live) == 1:
            spofs.add(live[0])
    return sorted(spofs)


def run_trial(
    scoped: ScopedGraph, f_rate: float, rng: np.random.Generator
) -> TrialResult:
    shock = apply_shocks(scoped, f_rate, rng)
    dead = shock.dead_facilities
    partially_hit = 0

    for nid, opts in scoped.options_by_node.items():
        if not opts:
            continue  # no suppliers in data → treat as always available
        if not any(_option_alive(o, dead) for o in opts):
            return TrialResult(
                buildable=False,
                n_failed_facilities=len(dead),
                n_removed_process_edges=len(shock.removed_process_edges),
                uncovered_node=nid,
            )
        facs = _facilities_on_node(opts)
        if len(facs - dead) < len(facs):
            partially_hit += 1

    return TrialResult(
        buildable=True,
        n_failed_facilities=len(dead),
        n_removed_process_edges=len(shock.removed_process_edges),
        n_nodes_partially_hit=partially_hit,
        spof_facilities=residual_spofs(scoped, dead),
    )


def _top(counter: Counter[str], n: int = 25) -> list[tuple[str, int]]:
    return sorted(counter.items(), key=lambda x: (-x[1], x[0]))[:n]


def run_monte_carlo(
    scoped: ScopedGraph,
    f_rate: float,
    n_trials: int,
    seed: int = 0,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    buildable_flags: list[bool] = []
    partial_hits: list[int] = []
    edges_removed: list[int] = []
    spof_counts: Counter[str] = Counter()
    uncovered_counts: Counter[str] = Counter()
    residual_spof_trials = 0

    for _ in range(n_trials):
        trial = run_trial(scoped, f_rate, rng)
        buildable_flags.append(trial.buildable)
        edges_removed.append(trial.n_removed_process_edges)
        if not trial.buildable:
            if trial.uncovered_node:
                uncovered_counts[trial.uncovered_node] += 1
            continue
        partial_hits.append(trial.n_nodes_partially_hit)
        residual_spof_trials += bool(trial.spof_facilities)
        spof_counts.update(trial.spof_facilities)

    p = float(np.mean(buildable_flags)) if buildable_flags else 0.0
    n_build = int(sum(buildable_flags))
    return {
        "f_rate": f_rate,
        "n_trials": n_trials,
        "seed": seed,
        "kill_mode": "remove_process_edges_only",
        "baseline_lead_time_days": scoped.metadata.get("baseline_lead_time_days"),
        "n_process_edges_total": len(scoped.process_edges),
        "p_buildable": p,
        "p_buildable_se": (
            float(np.sqrt(p * (1.0 - p) / n_trials)) if n_trials else None
        ),
        "n_buildable": n_build,
        "mean_nodes_partially_hit": (
            float(np.mean(partial_hits)) if partial_hits else None
        ),
        "mean_process_edges_removed": (
            float(np.mean(edges_removed)) if edges_removed else None
        ),
        "residual_spof_rate_among_buildable": (
            residual_spof_trials / n_build if n_build else None
        ),
        "top_spof_facilities": _top(spof_counts),
        "top_uncovered_nodes": _top(uncovered_counts),
    }
