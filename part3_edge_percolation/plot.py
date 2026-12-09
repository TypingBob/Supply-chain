"""One figure: manufacturing edge percolation vs node percolation (Part 1 v2)."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
BLUE, ORANGE, GREY = "#257de0", "#f47230", "#9c9c9c"
TEXT, TEXT2 = "#191919", "#666666"

plt.rcParams.update({
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": GREY, "axes.labelcolor": TEXT, "xtick.color": TEXT2, "ytick.color": TEXT2,
    "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "axes.axisbelow": True,
    "savefig.dpi": 200, "savefig.bbox": "tight",
})

STYLE = {
    "edge": dict(color=BLUE, marker="o", label="Manufacturing edge percolation (process edges only)"),
    "node": dict(color=ORANGE, marker="s", label="Node percolation, Part 1 v2 (facilities + hubs)"),
}


def make(result: dict):
    FIG.mkdir(exist_ok=True)
    k = result["single_process_edge_cut"]["single_points_of_failure"]
    base = result["baseline_lead_time_days"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.1), gridspec_kw={"wspace": 0.28})
    summary = [s for s in result["summary"] if s["failure_rate"] <= 0.05]  # 10%: nothing buildable
    xmax = 5.0

    f = np.linspace(0, xmax / 100, 300)
    a.plot(f * 100, (1 - f) ** k, color=GREY, lw=1.5, ls="--", zorder=1,
           label=f"(1 − f)^{k}: none of the {k} single-point-of-failure sites hit")
    for model in ("node", "edge"):
        ss = [s for s in summary if s["model"] == model]
        x = np.array([s["failure_rate"] for s in ss]) * 100
        p = np.array([s["p_buildable"] for s in ss])
        lo = p - np.array([s["p_buildable_ci95_low"] for s in ss])
        hi = np.array([s["p_buildable_ci95_high"] for s in ss]) - p
        st = STYLE[model]
        a.errorbar(x, p, yerr=[lo, hi], color=st["color"], marker=st["marker"], ms=7, lw=2, capsize=3,
                   mec="white", mew=1.5, label=st["label"], zorder=3)
        for xi, v in zip(x, p) if model == "edge" else []:
            dy = 9
            a.annotate(f"{v:.0%}", (xi, v), textcoords="offset points", xytext=(6, dy), fontsize=8.5, color=TEXT)

        add = np.array([s["added_days_mean_if_buildable"] for s in ss], float)
        ci = np.array([s["added_days_ci95_halfwidth"] or 0 for s in ss], float)
        b.errorbar(x, add, yerr=ci, color=st["color"], marker=st["marker"], ms=7, lw=2, capsize=3,
                   mec="white", mew=1.5, label=st["label"].split(" (")[0])
        for xi, v in zip(x, add) if model == "edge" else []:
            dy = -15
            b.annotate(f"+{v:.1f}", (xi, v), textcoords="offset points", xytext=(6, dy), fontsize=8.5, color=TEXT)

    a.set_xlim(0, xmax + 0.4)
    a.set_ylim(0, 1.05)
    a.set_xlabel("Failure rate f (%)")
    a.set_ylabel("P(GPU still buildable)")
    a.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    a.legend(frameon=False, fontsize=8, loc="upper right")
    a.text(0.98, 0.55, "Node and edge curves overlap:\nlabels show edge values", transform=a.transAxes,
           ha="right", fontsize=8, color=TEXT2)
    a.set_title("(a) Chance a GPU can still be built, 95% CI", loc="left", fontsize=10.5)

    b.set_xlim(0, xmax + 0.4)
    b.set_ylim(bottom=0)
    b.set_xlabel("Failure rate f (%)")
    b.set_ylabel(f"Mean added days vs {base:.1f}-day baseline")
    b.legend(frameon=False, fontsize=8, loc="upper left")
    b.set_title("(b) Lead-time increase when still buildable, 95% CI", loc="left", fontsize=10.5)

    n = result["trials_per_rate"]
    fig.suptitle(f"Manufacturing edge vs node percolation on the 565-facility master graph "
                 f"({n:,} trials per rate, paired draws)", x=0.06, ha="left", fontsize=11.5, y=1.02)
    fig.savefig(FIG / "edge_vs_node_percolation.png")
    fig.savefig(FIG / "edge_vs_node_percolation.pdf")
    plt.close(fig)


if __name__ == "__main__":
    make(json.load(open(HERE / "outputs" / "edge_summary.json", encoding="utf-8")))
