"""
Step 3: random route disruption (edge percolation), the "destroy / alter" layer
Part 1 deferred.

3a Destroy: every transport leg (road facility<->hub, air hub->hub, sea hub->hub)
   is removed independently with probability p.
3b Alter:   every transport leg and every hub dwell edge is delayed independently with
   probability p; a delayed edge takes 1.5x to 3x (uniform) its likely time.
   Models storms, congestion, strikes: the route still exists but is slower.

Outputs: outputs/step3_trials.csv, outputs/step3_summary.csv, figures/step3_routes.png
"""

from __future__ import annotations

import argparse
import csv
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import FIG, OUT, SEED, Model, root_causes, strip

RATES = (0.05, 0.10, 0.20, 0.30)
DELAY_RANGE = (1.5, 3.0)


def run(m: Model, trials: int, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    tg = m.tg
    legs = m.is_leg
    alterable = legs | (tg.edge_type == "customs_and_dwell_time")
    rows = []
    t = time.time()
    for mode in ("destroy", "alter"):
        for p in RATES:
            for k in range(trials):
                hit = rng.random(len(tg.mid)) < p
                if mode == "destroy":
                    hit &= legs
                    r = m.evaluate(keep=~hit)
                else:
                    hit &= alterable
                    w = tg.mid.copy()
                    w[hit] *= rng.uniform(*DELAY_RANGE, hit.sum())
                    r = m.evaluate(weights=w)
                rows.append({"mode": mode, "rate": p, "trial": k, "edges_hit": int(hit.sum()), **strip(r),
                             "first_components_lost": "; ".join(root_causes(m, r["_res"]))})
            print(f"  {mode} p={p}: {time.time() - t:.0f}s")
    return rows


def summarise(rows):
    out = []
    for mode in ("destroy", "alter"):
        for p in RATES:
            rs = [r for r in rows if r["mode"] == mode and r["rate"] == p]
            ok = [r for r in rs if r["buildable"]]
            add = np.array([r["added_days"] for r in ok]) if ok else np.array([np.nan])
            pb = len(ok) / len(rs)
            out.append({
                "mode": mode, "rate": p, "trials": len(rs),
                "mean_edges_hit": np.mean([r["edges_hit"] for r in rs]),
                "p_buildable": pb,
                "added_days_mean": float(np.nanmean(add)),
                "added_days_median": float(np.nanmedian(add)),
                "added_days_p95": float(np.nanpercentile(add, 95)),
                "mean_supply_links_broken": np.mean([r["supply_links_broken"] for r in rs]),
                "mean_sites_isolated": np.mean([r["sites_isolated"] for r in rs]),
                "mean_link_added_days": float(np.nanmean([r["supply_link_mean_added_days"] or np.nan for r in rs])),
            })
    return out


def write(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def plot(summary, rows):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, mode, color in ((axes[0], "destroy", "#c1121f"), (axes[1], "alter", "#2a6f97")):
        data = [[r["added_days"] for r in rows if r["mode"] == mode and r["rate"] == p and r["buildable"]] or [0]
                for p in RATES]
        ax.boxplot(data)
        ax.set_xticks(range(1, len(data) + 1), [f"{p:.0%}" for p in RATES])
        ax.set_xlabel("Share of edges hit (p)")
        ax.set_ylabel("Added GPU lead-time days")
        ax.set_title(f"3{'a' if mode == 'destroy' else 'b'}. {mode.capitalize()}: lead-time increase")
    ax = axes[2]
    for mode, color in (("destroy", "#c1121f"), ("alter", "#2a6f97")):
        s = [x for x in summary if x["mode"] == mode]
        ax.plot([x["rate"] * 100 for x in s], [x["mean_link_added_days"] for x in s], marker="o",
                color=color, label=mode)
    ax.set_xlabel("p (%)")
    ax.set_ylabel("Mean added days per supplier->buyer link")
    ax.set_title("Network-wide slowdown")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "step3_routes.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=100)
    p.add_argument("--seed", type=int, default=SEED)
    a = p.parse_args()
    m = Model()
    rows = run(m, a.trials, a.seed)
    write(rows, OUT / "step3_trials.csv")
    summary = summarise(rows)
    write(summary, OUT / "step3_summary.csv")
    plot(summary, rows)
    for s in summary:
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()})
