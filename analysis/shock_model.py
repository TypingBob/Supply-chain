"""Facility Monte Carlo: kill facilities by removing process edges (keep/remove only)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graph_scope import ProcessEdge, ScopedGraph, SupplyOption, critical_path_lead_time


@dataclass
class ShockState:
    """Consistent kill state: dead facilities ⟺ their process edges removed."""

    dead_facilities: set[str]
    removed_process_edges: list[ProcessEdge]

    @property
    def n_dead_facilities(self) -> int:
        return len(self.dead_facilities)

    @property
    def n_removed_process_edges(self) -> int:
        return len(self.removed_process_edges)


@dataclass
class TrialResult:
    buildable: bool
    lead_time: float | None = None
    added_lead_time: float | None = None
    n_failed_facilities: int = 0
    n_removed_process_edges: int = 0
    n_nodes_partially_hit: int = 0
    spof_facilities: list[str] = field(default_factory=list)
    uncovered_node: str | None = None


def _option_alive(opt: SupplyOption, dead_facilities: set[str]) -> bool:
    return any(fid not in dead_facilities for fid in opt.facility_ids)


def alive_options(opts: list[SupplyOption], dead_facilities: set[str]) -> list[SupplyOption]:
    return [o for o in opts if _option_alive(o, dead_facilities)]


def node_facilities(opts: list[SupplyOption]) -> set[str]:
    return {fid for opt in opts for fid in opt.facility_ids}


def apply_shocks(
    scoped: ScopedGraph,
    f_rate: float,
    rng: np.random.Generator,
) -> ShockState:
    """
    Kill facilities independently at rate f (not vendors).

    Kill = remove ALL process edges DELIVERED → READY_TO_SHIP / READY_TO_SENT_OUT
    for that facility. No edge-weight alterations (those belong to edge percolation).
    """
    dead = {fid for fid in scoped.all_facilities if rng.random() < f_rate}
    removed: list[ProcessEdge] = []
    for fid in dead:
        removed.extend(scoped.process_edges_by_facility.get(fid, []))
    return ShockState(dead_facilities=dead, removed_process_edges=removed)


def residual_spofs(scoped: ScopedGraph, dead_facilities: set[str]) -> list[str]:
    """Facilities that uniquely cover ≥1 still-required node."""
    spofs: set[str] = set()
    for opts in scoped.options_by_node.values():
        if not opts:
            continue
        live = [fid for fid in node_facilities(opts) if fid not in dead_facilities]
        if len(live) == 1:
            spofs.add(live[0])
    return sorted(spofs)


def run_trial(
    scoped: ScopedGraph,
    f_rate: float,
    rng: np.random.Generator,
    baseline_lead_time: float,
) -> TrialResult:
    """
    Core trial (facility keep/remove only):
      1) kill facilities ⇒ remove their DELIVERED→READY_* process edges
      2) GPU buildable iff every node keeps ≥1 living facility option
      3) if buildable, lead time uses original process-edge weights (no alter)
    """
    shock = apply_shocks(scoped, f_rate, rng)
    dead = shock.dead_facilities

    partially_hit = 0
    for nid, opts in scoped.options_by_node.items():
        if not opts:
            continue  # data gap: always available
        alive = alive_options(opts, dead)
        if not alive:
            return TrialResult(
                buildable=False,
                n_failed_facilities=shock.n_dead_facilities,
                n_removed_process_edges=shock.n_removed_process_edges,
                uncovered_node=nid,
            )
        if len(node_facilities(opts) - dead) < len(node_facilities(opts)):
            partially_hit += 1

    # Keep/remove only: surviving path still uses original edge weights / node durations.
    lead = baseline_lead_time
    return TrialResult(
        buildable=True,
        lead_time=lead,
        added_lead_time=0.0,
        n_failed_facilities=shock.n_dead_facilities,
        n_removed_process_edges=shock.n_removed_process_edges,
        n_nodes_partially_hit=partially_hit,
        spof_facilities=residual_spofs(scoped, dead),
    )


def _pct(arr: np.ndarray, q: float) -> float | None:
    return float(np.percentile(arr, q)) if arr.size else None


def _top(counter: Counter[str], n: int = 25) -> list[tuple[str, int]]:
    return sorted(counter.items(), key=lambda x: (-x[1], x[0]))[:n]


def run_monte_carlo(
    scoped: ScopedGraph,
    f_rate: float,
    n_trials: int,
    seed: int = 0,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    baseline = critical_path_lead_time(scoped, scoped.node_duration_points)

    buildable_flags: list[bool] = []
    added: list[float] = []
    leads: list[float] = []
    partial: list[int] = []
    edges_removed: list[int] = []
    spof_fac: Counter[str] = Counter()
    uncovered: Counter[str] = Counter()
    residual_spof_trials = 0

    for _ in range(n_trials):
        trial = run_trial(scoped, f_rate, rng, baseline)
        buildable_flags.append(trial.buildable)
        edges_removed.append(trial.n_removed_process_edges)
        if not trial.buildable:
            if trial.uncovered_node:
                uncovered[trial.uncovered_node] += 1
            continue

        assert trial.lead_time is not None and trial.added_lead_time is not None
        added.append(trial.added_lead_time)
        leads.append(trial.lead_time)
        partial.append(trial.n_nodes_partially_hit)
        residual_spof_trials += bool(trial.spof_facilities)
        spof_fac.update(trial.spof_facilities)

    p = float(np.mean(buildable_flags)) if buildable_flags else 0.0
    added_arr = np.asarray(added, dtype=float)
    lead_arr = np.asarray(leads, dtype=float)
    partial_arr = np.asarray(partial, dtype=float)
    edge_arr = np.asarray(edges_removed, dtype=float)

    return {
        "f_rate": f_rate,
        "n_trials": n_trials,
        "seed": seed,
        "baseline_lead_time_days": baseline,
        "kill_mode": "remove_process_edges_only",
        "n_process_edges_total": len(scoped.process_edges),
        "p_buildable": p,
        "p_buildable_se": float(np.sqrt(p * (1.0 - p) / n_trials)) if n_trials else None,
        "n_buildable": int(sum(buildable_flags)),
        "mean_lead_time": float(lead_arr.mean()) if lead_arr.size else None,
        "mean_added_lead_time": float(added_arr.mean()) if added_arr.size else None,
        "p50_added_lead_time": _pct(added_arr, 50),
        "p90_added_lead_time": _pct(added_arr, 90),
        "mean_nodes_partially_hit": float(partial_arr.mean()) if partial_arr.size else None,
        "mean_process_edges_removed": float(edge_arr.mean()) if edge_arr.size else None,
        "residual_spof_rate_among_buildable": (
            residual_spof_trials / len(added) if added else None
        ),
        "top_spof_facilities": _top(spof_fac),
        "top_uncovered_nodes": _top(uncovered),
        "added_lead_time_samples": added,
    }
