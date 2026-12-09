"""
Step 4: manufacturing delays and what really sets the lead time.

4a Layer test: stretch every manufacturing time, or every transport time (legs and
   hub dwell), by +25% and compare the GPU lead-time increase.
4b Tier test: stretch one manufacturing tier at a time by +50% (and shorten it by
   -25%) to see which kind of plant the lead time is sensitive to.
4c Site slack: for each site, how many days its manufacturing can slip before the GPU
   lead time moves at all (critical-path "float"). Zero slack = on the critical path.

Transport is held at likely weights in 4b and 4c, so these runs need no new Dijkstra
and take seconds.

Outputs: outputs/step4_layers.csv, outputs/step4_tiers.csv, outputs/step4_site_slack.csv,
         figures/step4_tiers.png, figures/step4_slack.png
"""

from __future__ import annotations

import csv
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import FIG, OUT, Model

CAP = 365.0  # slack search cap (days)


def total(m: Model, mfg=None, T=None) -> float:
    return m.bom.lead_time(m.T0 if T is None else T, m.mfg if mfg is None else mfg)["total"]


def layers(m: Model) -> list[dict]:
    tg = m.tg
    w = tg.mid * 1.25
    T25 = tg.site_travel_matrix(w)
    ch = m.bom.critical_path(m.base, m.T0, m.mfg)
    mfg_cp = sum(c.get("mfg_days", 0) for c in ch)
    tr_cp = sum(c.get("inbound_transport_days", 0) for c in ch)
    rows = [
        {"scenario": "baseline", "lead_time_days": m.base_total, "added_days": 0.0},
        {"scenario": "manufacturing +25%", "lead_time_days": total(m, mfg=m.mfg * 1.25)},
        {"scenario": "transport +25%", "lead_time_days": total(m, T=T25)},
        {"scenario": "both +25%", "lead_time_days": total(m, mfg=m.mfg * 1.25, T=T25)},
    ]
    for r in rows:
        r["added_days"] = r["lead_time_days"] - m.base_total
    rows.append({"scenario": "critical path: manufacturing days", "lead_time_days": mfg_cp, "added_days": None})
    rows.append({"scenario": "critical path: transport days", "lead_time_days": tr_cp, "added_days": None})
    return rows


def tiers(m: Model) -> list[dict]:
    tier = np.array([m.tg.tier.get(f, "") for f in m.tg.facilities])
    rows = []
    for t, n in Counter(tier).most_common():
        mask = tier == t
        up = m.mfg.copy(); up[mask] *= 1.5
        dn = m.mfg.copy(); dn[mask] *= 0.75
        rows.append({"tier": t, "sites": int(n),
                     "likely_days": float(np.median(m.mfg[mask])),
                     "added_days_if_+50%": total(m, mfg=up) - m.base_total,
                     "saved_days_if_-25%": m.base_total - total(m, mfg=dn)})
    return sorted(rows, key=lambda r: -r["added_days_if_+50%"])


def slack(m: Model) -> list[dict]:
    rows = []
    base = m.base_total
    for s in range(len(m.tg.facilities)):
        def late(d):
            v = m.mfg.copy(); v[s] += d
            return total(m, mfg=v) > base + 1e-6
        if not late(CAP):
            sl = CAP
        else:
            lo, hi = 0.0, CAP
            if late(1e-3):
                hi = 0.0
            for _ in range(20):
                if hi - lo < 0.05:
                    break
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if late(mid) else (mid, hi)
            sl = hi
        v = m.mfg.copy(); v[s] += 30
        rows.append({"facility_id": m.tg.facilities[s], "name": m.fac_name[s], "company": m.fac_company[s],
                     "country": m.fac_country[s], "tier": m.tg.tier.get(m.tg.facilities[s], ""),
                     "mfg_days": float(m.mfg[s]), "slack_days": round(sl, 2),
                     "added_days_if_30d_late": round(total(m, mfg=v) - base, 2)})
    return sorted(rows, key=lambda r: (r["slack_days"], -r["added_days_if_30d_late"]))


def write(rows, path):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def plot(tier_rows, slack_rows):
    fig, ax = plt.subplots(figsize=(9, 4.5))
    names = [r["tier"].replace("_", " ") for r in tier_rows][::-1]
    ax.barh(names, [r["added_days_if_+50%"] for r in tier_rows][::-1], color="#c1121f", label="+50% slower")
    ax.barh(names, [-r["saved_days_if_-25%"] for r in tier_rows][::-1], color="#2a9d8f", label="-25% faster")
    ax.axvline(0, color="k", lw=0.8)
    ax.set_xlabel("Change in GPU lead time (days)")
    ax.set_title("4b. Manufacturing tier sensitivity")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG / "step4_tiers.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.5))
    sl = np.array([r["slack_days"] for r in slack_rows])
    bins = [0, 0.05, 7, 14, 30, 60, 90, 180, 364.9, 366]
    counts, _ = np.histogram(sl, bins=bins)
    labels = ["0 (critical)", "<1 wk", "1-2 wk", "2-4 wk", "1-2 mo", "2-3 mo", "3-6 mo", "6-12 mo", "never*"]
    ax.bar(labels, counts, color="#2a6f97")
    for i, c in enumerate(counts):
        ax.text(i, c, str(c), ha="center", va="bottom", fontsize=8)
    ax.set_ylabel("Sites")
    ax.set_title("4c. How long can each site's manufacturing slip before the GPU is late?\n"
                 "(*never within a year: the site is not needed, or another site can replace it)")
    fig.tight_layout()
    fig.savefig(FIG / "step4_slack.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    m = Model()
    L = layers(m); write(L, OUT / "step4_layers.csv")
    for r in L:
        print(r)
    Tr = tiers(m); write(Tr, OUT / "step4_tiers.csv")
    for r in Tr:
        print(r)
    S = slack(m); write(S, OUT / "step4_site_slack.csv")
    print("zero-slack sites:", sum(r["slack_days"] == 0 for r in S))
    for r in S[:15]:
        print(r)
    plot(Tr, S)
