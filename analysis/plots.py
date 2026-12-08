"""Figures for Part 1 (v2) facility + hub kill analysis."""

from __future__ import annotations

import csv
from collections import Counter

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from kill_model import FIG, HERE  # noqa: E402

BLUE, ORANGE, AQUA, GREY = "#257de0", "#f47230", "#00b894", "#9c9c9c"
TEXT, TEXT2 = "#191919", "#666666"

plt.rcParams.update({
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": GREY, "axes.labelcolor": TEXT, "xtick.color": TEXT2, "ytick.color": TEXT2,
    "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "axes.axisbelow": True,
    "savefig.dpi": 200, "savefig.bbox": "tight",
})


def _pct(r):
    return f"{r * 100:g}%"


def _legacy():
    path = HERE / "legacy_v1" / "outputs" / "facility_grid.csv"
    with open(path, encoding="utf-8") as f:
        return {float(r["f_rate"]): float(r["p_buildable"]) for r in csv.DictReader(f)}


def fig_buildable(result):
    mc = result["monte_carlo"]
    rates = [s["failure_rate"] for s in mc]
    p = np.array([s["p_buildable"] for s in mc])
    lo = p - np.array([s["p_buildable_ci95_low"] for s in mc])
    hi = np.array([s["p_buildable_ci95_high"] for s in mc]) - p
    old = _legacy()
    x = np.arange(len(rates))
    w = 0.36
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.bar(x - w / 2 - 0.01, [old.get(r, np.nan) for r in rates], w, color=GREY,
           label="v1: 198-node BOM, 429 facilities, no hubs")
    ax.bar(x + w / 2 + 0.01, p, w, color=BLUE, yerr=[lo, hi], capsize=3, ecolor=TEXT2,
           label="v2: master graph, 565 facilities + 1,053 hubs")
    for xi, v in zip(x, p):
        ax.text(xi + w / 2 + 0.01, v + 0.04, f"{v:.0%}", ha="center", color=TEXT, fontsize=9)
    for xi, r in zip(x, rates):
        if r in old:
            ax.text(xi - w / 2 - 0.01, old[r] + 0.02, f"{old[r]:.0%}", ha="center", color=TEXT2, fontsize=9)
    ax.set_xticks(x, [_pct(r) for r in rates])
    ax.set_xlabel("Failure rate per facility / hub")
    ax.set_ylabel("P(GPU still buildable)")
    ax.set_ylim(0, 1.08)
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    ax.set_title("Chance a GPU can still be built under random node kills", loc="left", fontsize=11)
    fig.savefig(FIG / "kill_p_buildable.png")
    plt.close(fig)


def fig_added_days(rows, result):
    rates = [s["failure_rate"] for s in result["monte_carlo"]]
    data = [[r["added_days"] for r in rows if r["rate"] == rate and r["buildable"]] for rate in rates]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    bins = np.arange(0, max(max(d) if d else 1 for d in data) + 2, 1)
    cols = [AQUA, BLUE, ORANGE]
    for d, rate, c in zip(data, rates, cols):
        ax.hist(d, bins=bins, histtype="step", linewidth=2, color=c,
                weights=np.full(len(d), 1 / len(d)), label=f"{_pct(rate)} (n={len(d)} buildable)")
    ax.set_xlabel(f"Added days vs the {result['baseline']['baseline_lead_time_days']}-day baseline")
    ax.set_ylabel("Share of buildable trials")
    ax.set_yscale("log")
    ax.legend(frameon=False, fontsize=8.5, title="Failure rate", title_fontsize=8.5)
    ax.set_title("Lead-time increase when the GPU can still be built", loc="left", fontsize=11)
    fig.savefig(FIG / "kill_added_days.png")
    plt.close(fig)


def fig_causes(rows, rate=0.01, top=12):
    c = Counter(x for r in rows if r["rate"] == rate and not r["buildable"]
                for x in r["root_causes"].split("; ") if x)
    n_fail = sum(1 for r in rows if r["rate"] == rate and not r["buildable"])
    items = c.most_common(top)[::-1]
    if not items:
        return
    fig, ax = plt.subplots(figsize=(7.2, 0.32 * len(items) + 1.2))
    names = [n if len(n) < 55 else n[:52] + "..." for n, _ in items]
    vals = [k / n_fail for _, k in items]
    ax.barh(names, vals, color=BLUE, height=0.65)
    for i, v in enumerate(vals):
        ax.text(v + 0.005, i, f"{v:.0%}", va="center", fontsize=8.5, color=TEXT)
    ax.set_xlabel(f"Share of failed trials at {_pct(rate)} (n={n_fail})")
    ax.grid(axis="y", visible=False)
    ax.set_title("First components lost when the GPU can't be built", loc="left", fontsize=11)
    fig.savefig(FIG / "kill_failure_causes.png")
    plt.close(fig)


def fig_spof(single, result):
    """MC P(buildable) against the single-point-of-failure prediction (1 - f)^k."""
    k = result["single_facility_knockout"]["single_points_of_failure"]
    mc = result["monte_carlo"]
    f = np.linspace(0, 0.03, 200)
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.plot(f * 100, (1 - f) ** k, color=GREY, linewidth=2,
            label=f"(1 - f)^{k}: chance none of the {k} single-point-of-failure sites is hit")
    rates = np.array([s["failure_rate"] for s in mc])
    p = np.array([s["p_buildable"] for s in mc])
    lo = p - np.array([s["p_buildable_ci95_low"] for s in mc])
    hi = np.array([s["p_buildable_ci95_high"] for s in mc]) - p
    ax.errorbar(rates * 100, p, yerr=[lo, hi], fmt="o", color=BLUE, markersize=8, capsize=3,
                markeredgecolor="white", markeredgewidth=2, label="Monte Carlo (1,000 trials, 95% CI)")
    for r, v in zip(rates, p):
        ax.annotate(f"{v:.0%}", (r * 100, v), textcoords="offset points", xytext=(8, 6), fontsize=9, color=TEXT)
    ax.set_xlabel("Failure rate per facility / hub (%)")
    ax.set_ylabel("P(GPU still buildable)")
    ax.set_ylim(0, 1.05)
    ax.set_xlim(0, 3)
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    ax.set_title(f"Buildability is set by {k} single-point-of-failure facilities", loc="left", fontsize=11)
    fig.savefig(FIG / "kill_spof_explains_failures.png")
    plt.close(fig)


def make_all(result, rows, single):
    FIG.mkdir(exist_ok=True)
    fig_buildable(result)
    fig_added_days(rows, result)
    fig_spof(single, result)


def _load_csv(path):
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            if v in ("True", "False"):
                r[k] = v == "True"
            elif k in ("rate", "added_days", "lead_time_days"):
                r[k] = float(v) if v else None
    return rows


if __name__ == "__main__":
    import json

    from kill_model import OUT

    res = json.load(open(OUT / "kill_summary.json", encoding="utf-8"))
    make_all(res, _load_csv(OUT / "kill_trials.csv"), _load_csv(OUT / "single_facility_knockout.csv"))
