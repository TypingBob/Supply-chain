"""
Step 5: named, realistic transport scenarios.

Each scenario is one deterministic run on likely weights, with every factory still
working, so any change is purely the transport layer's doing.

Outputs: outputs/step5_scenarios.csv, outputs/step5_scenarios.json,
         figures/step5_scenarios.png
"""

from __future__ import annotations

import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import FIG, OUT, Model, root_causes, strip

EAST_ASIA = {"CN", "TW", "KR", "JP", "HK"}


def scenarios(m: Model) -> list[dict]:
    tg = m.tg
    is_air = tg.mode == "air"
    is_sea_leg = tg.mode == "sea"
    dwell = tg.edge_type == "customs_and_dwell_time"
    seaport_node = np.array([m.cat_of_node[i] == "port" for i in tg.src])
    hub_iso = np.array([m.hub_country.get(e, "") for e in m.entity_of_node])
    src_iso = hub_iso[tg.src]

    def weights(mult_mask_pairs):
        w = tg.mid.copy()
        for mask, k in mult_mask_pairs:
            w[mask] *= k
        return w

    top_hubs = []
    p = OUT / "step1_single_hub.csv"
    if p.exists():
        rows = list(csv.DictReader(open(p, encoding="utf-8")))
        rows.sort(key=lambda r: -int(r["sites_served"]))
        top_hubs = [r["hub_id"] for r in rows[:10]]

    S = [
        ("Baseline", "All routes open, likely times.", {}),
        ("Air freight grounded",
         "Every air leg removed; everything moves by road and sea (e.g. the 2020 collapse of passenger-belly cargo, or an aviation fuel crisis).",
         {"keep": ~is_air}),
        ("Global port congestion",
         "Seaport dwell x3 (5 -> 15 days) and sea legs +25%, roughly the 2021 container crisis.",
         {"weights": weights([(dwell & seaport_node, 3.0), (is_sea_leg, 1.25)])}),
        ("Air grounded + port congestion",
         "Both of the above together: a pandemic-style shock to the whole transport layer.",
         {"weights": weights([(dwell & seaport_node, 3.0), (is_sea_leg, 1.25)]), "keep": ~is_air}),
        ("East Asia hub congestion",
         "Airport and seaport dwell x3 in China, Taiwan, Korea, Japan and Hong Kong (e.g. a regional lockdown).",
         {"weights": weights([(dwell & np.isin(src_iso, list(EAST_ASIA)), 3.0)])}),
        ("Taiwan sea blockade",
         "Taiwan's seaports lose every international sea leg; its airports keep working.",
         {"keep": m.keep_border_closed("TW") | ~(is_sea_leg)}),
        ("Taiwan cut off (air and sea)",
         "Taiwan loses every international air and sea leg; its factories still run.",
         {"keep": m.keep_border_closed("TW")}),
        ("10 busiest hubs closed",
         "The 10 hubs that serve the most sites in our network (Step 1a) all close at once.",
         {"keep": m.keep_without_hubs(top_hubs)} if top_hubs else None),
    ]
    out = []
    for name, desc, kw in S:
        if kw is None:
            continue
        r = m.evaluate(**kw)
        row = {"scenario": name, "description": desc, **strip(r)}
        row["first_components_lost"] = "; ".join(root_causes(m, r["_res"])[:12])
        if name == "10 busiest hubs closed":
            row["hubs"] = "; ".join(f"{m.hub_name[h]} ({m.hub_country[h]})" for h in top_hubs)
        if r["buildable"]:
            ch = m.bom.critical_path(r["_res"], r["_T"], m.mfg)
            row["critical_path_transport_days"] = round(sum(c.get("inbound_transport_days", 0) for c in ch), 2)
            row["critical_path_sites"] = " -> ".join(
                m.fac_name[m.tg.fac_index[c["site"]]] for c in ch if c.get("site"))
        out.append(row)
        print(name, {k: row[k] for k in ("buildable", "added_days", "supply_links_broken",
                                          "supply_link_mean_added_days", "components_unproducible")})
    return out


def plot(rows):
    rows = [r for r in rows if r["scenario"] != "Baseline"]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    names = [r["scenario"] for r in rows][::-1]
    vals = [r["added_days"] if r["buildable"] else 0 for r in rows][::-1]
    ax.barh(names, vals, color=["#2a6f97" if r["buildable"] else "#c1121f" for r in rows][::-1])
    for y, r in enumerate(rows[::-1]):
        label = f"+{r['added_days']:.1f} d" if r["buildable"] else "GPU cannot be built"
        ax.text(max(vals) * 0.01 + (r["added_days"] or 0) if r["buildable"] else 0.3, y, label, va="center",
                fontsize=8, color="k" if r["buildable"] else "#c1121f")
    ax.set_xlabel("Added days to GPU lead time (baseline 296.4)")
    ax.set_title("5. Named transport scenarios (all factories running)")
    fig.tight_layout()
    fig.savefig(FIG / "step5_scenarios.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    m = Model()
    rows = scenarios(m)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(OUT / "step5_scenarios.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    json.dump(rows, open(OUT / "step5_scenarios.json", "w"), indent=2)
    plot(rows)
