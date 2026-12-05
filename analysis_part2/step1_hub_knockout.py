"""
Step 1: which airports and seaports matter?

1a. Close each hub on its own (all its road, air/sea and dwell edges removed) and
    recompute GPU lead time and every supplier->buyer travel time.
1b. Cut one country off from international air and sea freight: every air or sea
    leg between one of its hubs and a foreign hub is removed. Domestic legs stay, so
    its factories still supply each other, and a site abroad can still use that
    country's hubs only for legs that stay inside it (e.g. a Dutch site trucking to a
    German airport cannot fly out of Germany).

Outputs: outputs/step1_single_hub.csv, outputs/step1_country_hubs.csv,
         figures/step1_top_hubs.png, figures/step1_country_hubs.png
"""

from __future__ import annotations

import argparse
import csv
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import FIG, ISO2_NAME, OUT, COUNTRY_ISO2, Model, strip


def single_hubs(m: Model, limit: int | None = None) -> list[dict]:
    rows = []
    t = time.time()
    hubs = m.hubs[:limit] if limit else m.hubs
    for k, h in enumerate(hubs):
        r = strip(m.evaluate(keep=m.keep_without_hubs([h])))
        rows.append({"hub_id": h, "name": m.hub_name[h], "kind": m.hub_kind[h],
                     "country": m.hub_country[h], "sites_served": len(m.hub_sites[h]), **r})
        if k % 100 == 0:
            print(f"  hub {k}/{len(hubs)}  {time.time() - t:.0f}s")
    return rows


def country_hubs(m: Model) -> list[dict]:
    rows = []
    by_country: dict[str, list[str]] = {}
    for h in m.hubs:
        by_country.setdefault(m.hub_country[h], []).append(h)
    for iso, hs in by_country.items():
        served = set().union(*(m.hub_sites[h] for h in hs))
        if not served:
            continue
        name = ISO2_NAME.get(iso, iso)
        own = sum(1 for c in m.fac_country if COUNTRY_ISO2.get(c) == iso)
        r = strip(m.evaluate(keep=m.keep_border_closed(iso)))
        rows.append({"country": name, "iso2": iso, "hubs": len(hs),
                     "sites_in_country": own, "sites_using_these_hubs": len(served), **r})
    return rows


def write(rows: list[dict], path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def plot(single: list[dict], country: list[dict]):
    fig, axes = plt.subplots(1, 2, figsize=(16, 6.5))
    top = sorted(single, key=lambda r: -(r["supply_link_mean_added_days"] or 0))[:15][::-1]
    ax = axes[0]
    ax.barh([f"{r['name'][:32]} ({r['country']})" for r in top],
            [r["supply_link_mean_added_days"] for r in top],
            color=["#2a6f97" if r["kind"] == "airport" else "#e07a5f" for r in top])
    ax.set_xlabel("Mean added days per supplier->buyer link (over all 4,484 links)")
    ax.set_title("1a. Single hub closed: top 15 by network-wide delay\n(blue = airport, orange = seaport)")
    top_gpu = sorted(single, key=lambda r: -(r["added_days"] or 0))[:15][::-1]
    ax = axes[1]
    ax.barh([f"{r['name'][:32]} ({r['country']})" for r in top_gpu], [r["added_days"] for r in top_gpu],
            color=["#2a6f97" if r["kind"] == "airport" else "#e07a5f" for r in top_gpu])
    ax.set_xlabel("Added days to GPU lead time (baseline 296.4)")
    ax.set_title("1a. Single hub closed: top 15 by GPU lead-time increase")
    fig.tight_layout()
    fig.savefig(FIG / "step1_top_hubs.png", dpi=150)
    plt.close(fig)

    rows = sorted(country, key=lambda r: -int(r["supply_links_broken"]))[:20][::-1]
    fig, ax = plt.subplots(figsize=(10, 7))
    ok = [str(r["buildable"]) == "True" for r in rows]
    ax.barh([f"{r['country']} ({r['sites_in_country']} sites)" for r in rows],
            [int(r["supply_links_broken"]) for r in rows],
            color=["#2a6f97" if b else "#c1121f" for b in ok])
    ax.set_xlabel("Supplier->buyer links with no remaining route (of 4,484)")
    ax.set_title("1b. Country cut off from international air and sea freight (top 20)\n"
                 "red = GPU can no longer be built; blue = still built, with 0 added days")
    fig.tight_layout()
    fig.savefig(FIG / "step1_country_hubs.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=None, help="only the first N hubs (quick test)")
    p.add_argument("--plot-only", action="store_true", help="redraw figures from the saved CSVs")
    a = p.parse_args()
    if a.plot_only:
        read = lambda n: [{k: (float(v) if k.endswith("days") and v else v) for k, v in r.items()}
                          for r in csv.DictReader(open(OUT / n, encoding="utf-8"))]
        plot(read("step1_single_hub.csv"), read("step1_country_hubs.csv"))
        raise SystemExit
    m = Model()
    print(f"Baseline GPU lead time {m.base_total:.1f} d; {len(m.hubs)} hubs")
    country = country_hubs(m)
    write(country, OUT / "step1_country_hubs.csv")
    single = single_hubs(m, a.limit)
    write(single, OUT / "step1_single_hub.csv")
    plot(single, country)
    print("done")
