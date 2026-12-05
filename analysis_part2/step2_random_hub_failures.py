"""
Step 2: random hub failures (node percolation on the transport layer).

The transport-layer twin of Part 1's facility-kill Monte Carlo. In each trial every
airport and seaport fails independently with probability f (all its edges removed);
facilities and manufacturing times are untouched. For each f we record how often a
GPU can still be built, how much the lead time grows when it can, and how many
supplier->buyer links are cut.

Outputs: outputs/step2_trials.csv, outputs/step2_summary.csv, figures/step2_hub_rate.png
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

RATES = (0.01, 0.02, 0.05, 0.10, 0.15, 0.20)


def run(m: Model, rates, trials: int, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    rows = []
    t = time.time()
    for f in rates:
        for k in range(trials):
            dead = [h for h in m.hubs if rng.random() < f]
            r = m.evaluate(keep=m.keep_without_hubs(dead))
            rows.append({"rate": f, "trial": k, "hubs_failed": len(dead), **strip(r),
                         "first_components_lost": "; ".join(root_causes(m, r["_res"]))})
        print(f"  f={f}: {time.time() - t:.0f}s")
    return rows


def summarise(rows: list[dict], rates) -> list[dict]:
    out = []
    for f in rates:
        rs = [r for r in rows if r["rate"] == f]
        ok = [r for r in rs if r["buildable"]]
        add = np.array([r["added_days"] for r in ok]) if ok else np.array([np.nan])
        p = len(ok) / len(rs)
        out.append({
            "rate": f, "trials": len(rs),
            "mean_hubs_failed": np.mean([r["hubs_failed"] for r in rs]),
            "p_buildable": p, "p_buildable_se": float(np.sqrt(p * (1 - p) / len(rs))),
            "added_days_median_if_buildable": float(np.nanmedian(add)),
            "added_days_p95_if_buildable": float(np.nanpercentile(add, 95)),
            "share_buildable_with_any_delay": float(np.mean(add > 0.01)) if ok else np.nan,
            "mean_supply_links_broken": np.mean([r["supply_links_broken"] for r in rs]),
            "mean_sites_isolated": np.mean([r["sites_isolated"] for r in rs]),
            "mean_link_added_days": np.mean([r["supply_link_mean_added_days"] for r in rs]),
        })
    return out


def write(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def plot(summary, rows):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    x = [s["rate"] * 100 for s in summary]
    ax = axes[0]
    ax.errorbar(x, [s["p_buildable"] for s in summary], yerr=[1.96 * s["p_buildable_se"] for s in summary],
                marker="o", color="#2a6f97", capsize=3)
    ax.set_xlabel("Hub failure rate f (%)")
    ax.set_ylabel("P(GPU buildable)")
    ax.set_ylim(0, 1.05)
    ax.set_title("Buildability vs hub failure rate")
    ax = axes[1]
    data = [[r["added_days"] for r in rows if r["rate"] == s["rate"] and r["buildable"]] or [0] for s in summary]
    ax.boxplot(data)
    ax.set_xticks(range(1, len(data) + 1), [f"{v:g}%" for v in x])
    ax.set_xlabel("Hub failure rate f")
    ax.set_ylabel("Added GPU lead-time days (buildable trials)")
    ax.set_title("Lead-time increase when still buildable")
    ax = axes[2]
    ax.plot(x, [s["mean_sites_isolated"] for s in summary], marker="o", label="sites isolated", color="#c1121f")
    ax.plot(x, [s["mean_supply_links_broken"] / 100 for s in summary], marker="s",
            label="supply links broken (x100)", color="#e07a5f")
    ax.set_xlabel("Hub failure rate f (%)")
    ax.set_title("Damage to the network")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "step2_hub_rate.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=200)
    p.add_argument("--seed", type=int, default=SEED)
    a = p.parse_args()
    m = Model()
    rows = run(m, RATES, a.trials, a.seed)
    write(rows, OUT / "step2_trials.csv")
    summary = summarise(rows, RATES)
    write(summary, OUT / "step2_summary.csv")
    plot(summary, rows)
    for s in summary:
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()})
