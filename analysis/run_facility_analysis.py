#!/usr/bin/env python3
"""CLI: facility Monte Carlo sweep → figures/outputs."""

from __future__ import annotations

import argparse
import csv
import json
from typing import Any

from config import (
    DEFAULT_FACILITY_RATE,
    DEFAULT_FACILITY_RATES,
    DEFAULT_SEED,
    DEFAULT_TRIALS,
    FIGURES_DIR,
    OUTPUTS_DIR,
)
from graph_scope import ScopedGraph, build_scoped_graph, inventory_summary
from plots import barh_counts, histogram, outcome_bars, rate_lines
from shock_model import run_monte_carlo

GRID_FIELDS = [
    "f_rate",
    "n_trials",
    "p_buildable",
    "p_buildable_se",
    "n_buildable",
    "mean_lead_time",
    "mean_added_lead_time",
    "mean_nodes_partially_hit",
    "mean_process_edges_removed",
    "residual_spof_rate_among_buildable",
    "baseline_lead_time_days",
    "n_process_edges_total",
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--quick", action="store_true", help="Few rates, ≤100 trials")
    p.add_argument("--default-only", action="store_true", help="Only f=0.01")
    return p.parse_args()


def _slim(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "added_lead_time_samples"}


def run_sweep(scoped: ScopedGraph, rates: list[float], n_trials: int, seed: int) -> list[dict]:
    rows: list[dict] = []
    for i, f in enumerate(rates):
        summary = run_monte_carlo(scoped, f, n_trials, seed=seed + 100 * i)
        rows.append(summary)
        print(
            f"[{len(rows)}/{len(rates)}] f={f:g}  "
            f"P={summary['p_buildable']:.3f}±{summary['p_buildable_se']:.3f}  "
            f"edges_removed={summary['mean_process_edges_removed']:.1f}"
        )
    return rows


def write_outputs(
    inventory: dict,
    default: dict,
    grid: list[dict],
    scoped: ScopedGraph,
) -> None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "inventory": inventory,
        "default_scenario": _slim(default),
        "grid": [_slim(r) for r in grid],
        "notes": {
            "shock_unit": "facility (not vendor)",
            "kill_semantics": (
                "kill facility => remove all DELIVERED→READY_TO_SHIP/SENT_OUT "
                "process edges; facility dropped from supply options. "
                "No edge-weight alteration on kill (keep/remove only)."
            ),
            "lead_time": (
                "baseline critical path from original process-edge weights; "
                "facility kill does not alter weights. Weight changes belong to "
                "future edge percolation."
            ),
            "atomic_facilities": (
                "vendors with no site evidence become ATOMIC:{provider_id} "
                "with a synthetic DELIVERED→READY_TO_SHIP process edge"
            ),
            "deferred": (
                "transport edge destroy/alter (storms, congestion); "
                "airport/seaport node kills; manufacturing weight delays"
            ),
            "interpretation": "structural stress test; not a calibrated forecast",
        },
    }
    (OUTPUTS_DIR / "facility_summary.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )

    with (OUTPUTS_DIR / "facility_grid.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=GRID_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(grid)

    n_fail = default["n_trials"] - default["n_buildable"]
    with (OUTPUTS_DIR / "default_uncovered_nodes.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["node_id", "node_name", "uncovered_trial_count", "share_of_failures"])
        for nid, count in default.get("top_uncovered_nodes") or []:
            share = count / n_fail if n_fail else 0.0
            w.writerow([nid, scoped.node_name(nid), count, f"{share:.4f}"])

    n_build = max(default["n_buildable"], 1)
    with (OUTPUTS_DIR / "default_spof_facilities.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["facility_id", "facility_name", "spof_trial_count", "share_of_buildable"])
        for fid, count in default.get("top_spof_facilities") or []:
            w.writerow([fid, scoped.facility_name(fid), count, f"{count / n_build:.4f}"])


def write_figures(default: dict, grid: list[dict], scoped: ScopedGraph) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    f0 = default["f_rate"]

    rate_lines(
        grid,
        [
            ("p_buildable", "P(buildable)"),
            ("mean_process_edges_removed", "Mean process edges removed"),
        ],
        "Facility kill (keep/remove process edges) vs GPU outcomes",
        FIGURES_DIR / "facility_rate_curves.png",
    )
    rate_lines(
        grid,
        [("mean_nodes_partially_hit", "Mean partially hit BOM nodes")],
        "BOM nodes that lost some facilities but stayed covered",
        FIGURES_DIR / "nodes_partially_hit_curve.png",
    )
    histogram(
        default.get("added_lead_time_samples") or [],
        f"Added LT (f={f0:g}; kill does not alter weights → ~0)",
        "Added lead time (days)",
        FIGURES_DIR / "added_lead_time_hist_default.png",
    )
    outcome_bars(
        default["n_buildable"],
        default["n_trials"] - default["n_buildable"],
        f"Trial outcomes (f={f0:g}, N={default['n_trials']})",
        FIGURES_DIR / "failure_causes.png",
    )
    barh_counts(
        default.get("top_uncovered_nodes") or [],
        f"Nodes that break the GPU path (f={f0:g})",
        FIGURES_DIR / "failure_nodes.png",
        label_fn=lambda nid: f"{scoped.node_name(nid)} [{nid}]",
    )
    barh_counts(
        default.get("top_spof_facilities") or [],
        "Residual SPOF facilities (buildable trials)",
        FIGURES_DIR / "spof_facilities.png",
        label_fn=lambda fid: f"{scoped.facility_name(fid)} ({fid[:22]})",
    )


def main() -> None:
    args = parse_args()
    scoped = build_scoped_graph()
    inventory = inventory_summary(scoped)

    print("=== Inventory ===")
    for key in (
        "n_nodes",
        "n_bom_edges",
        "n_process_edges",
        "n_real_process_edges",
        "n_synthetic_process_edges",
        "n_facilities",
        "n_real_facilities",
        "n_atomic_facilities",
        "single_facility_nodes",
        "baseline_lead_time_days",
    ):
        print(f"  {key}: {inventory.get(key)}")

    if args.quick:
        rates, trials = [0.005, 0.01, 0.02], min(args.trials, 100)
    elif args.default_only:
        rates, trials = [DEFAULT_FACILITY_RATE], args.trials
    else:
        rates, trials = list(DEFAULT_FACILITY_RATES), args.trials

    print(f"\n=== Default f={DEFAULT_FACILITY_RATE} N={trials} ===")
    default = run_monte_carlo(scoped, DEFAULT_FACILITY_RATE, trials, seed=args.seed)
    print(
        f"  P={default['p_buildable']:.3f}±{default['p_buildable_se']:.3f}  "
        f"edges_removed={default['mean_process_edges_removed']:.1f}  "
        f"+LT={default['mean_added_lead_time']}"
    )

    print(f"\n=== Sweep f={rates} × {trials} trials ===")
    grid = run_sweep(scoped, rates, trials, seed=args.seed + 99)
    if DEFAULT_FACILITY_RATE not in rates:
        grid = sorted(grid + [default], key=lambda r: r["f_rate"])
    write_outputs(inventory, default, grid, scoped)
    write_figures(default, grid, scoped)

    print(f"\nWrote outputs → {OUTPUTS_DIR}")
    print(f"Wrote figures → {FIGURES_DIR}")


if __name__ == "__main__":
    main()
