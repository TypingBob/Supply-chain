"""
Smoke test: shows the weighted master graph supports the three planned analyses.

1. Shortest path / lead time  - fastest site-to-site routes and the GPU critical path
2. Min-cut                    - single-site points of failure (exact, AND/OR aware) and a
                                networkx minimum node cut on the site supply graph
3. Monte Carlo                - sampled edge and manufacturing times, plus a regional
                                disruption scenario

Run after build_master_graph.py:
    python Code/check_analysis_ready.py [--runs 30]
Writes Data/analysis/readiness_check.json
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import networkx as nx
import numpy as np

from supply_model import BomModel, TransportGraph

OUT = Path(__file__).resolve().parent.parent / "Data" / "analysis"


def main(runs: int, seed: int) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict = {}
    t0 = time.time()
    tg = TransportGraph()
    bom = BomModel(tg.facilities)
    print(f"Loaded {len(tg.node_ids):,} nodes, {len(tg.edges):,} transport edges in {time.time() - t0:.1f}s")

    sited = {c: len(s) for c, s in bom.sites.items()}
    report["bom"] = {
        "components": len(bom.nodes),
        "components_with_sites": len(sited),
        "sited_links_after_bridging": len(bom.sited_links()),
    }

    # ------------------------------------------------------------ 1. shortest path
    t = time.time()
    T = tg.site_travel_matrix(return_predecessors=True)
    dt = time.time() - t
    off = T[~np.eye(len(T), dtype=bool)]
    report["transport"] = {
        "sea_only_shipping_sites": int(tg.sea_only.sum()),
        "site_pairs": int(off.size),
        "unreachable_pairs": int(np.isinf(off).sum()),
        "days_median": round(float(np.median(off[np.isfinite(off)])), 2),
        "days_p95": round(float(np.percentile(off[np.isfinite(off)], 95)), 2),
        "dijkstra_seconds": round(dt, 2),
    }
    print("Transport:", report["transport"])

    # cross-check one route against networkx on the full state graph
    a, b = tg.facilities[0], tg.facilities[len(tg.facilities) // 2]
    G = nx.DiGraph()
    for e, w in zip(tg.edges, tg.mid):
        G.add_edge(e["source_node"], e["target_node"], weight=float(w))
    nx_days = nx.dijkstra_path_length(G, f"{a}__READY_TO_SHIP", f"{b}__DELIVERED")
    route = tg.path(a, b)
    report["route_example"] = {
        "from": tg.node_info[f"{a}__READY_TO_SHIP"]["name"],
        "to": tg.node_info[f"{b}__DELIVERED"]["name"],
        "days_scipy": round(float(T[0, len(tg.facilities) // 2]), 3),
        "days_networkx": round(nx_days, 3),
        "route": [f"{tg.node_info[n]['name']} [{n.rsplit('__', 1)[1]}]" for n in route],
    }
    print("Route check:", report["route_example"]["days_scipy"], "vs", report["route_example"]["days_networkx"])

    mfg = tg.mfg_vector(1)
    base = bom.lead_time(T, mfg)
    chain = bom.critical_path(base, T, mfg)
    report["baseline"] = {
        "gpu_lead_time_days": round(base["total"], 2),
        "critical_path": chain,
        "unmodelled_leaves": sorted(bom.unmodelled_leaves),
    }
    print(f"Baseline GPU lead time: {base['total']:.1f} days; critical path {len(chain)} steps")

    # ------------------------------------------------------------ 2. cuts
    t = time.time()
    fatal = []
    for s in range(len(tg.facilities)):
        dead = np.zeros(len(tg.facilities), bool)
        dead[s] = True
        if not np.isfinite(bom.lead_time(T, mfg, dead_sites=dead)["total"]):
            fatal.append(tg.facilities[s])
    report["single_site_failures"] = {
        "count": len(fatal),
        "sites": [tg.node_info[f"{f}__DELIVERED"]["name"] for f in fatal],
        "seconds": round(time.time() - t, 1),
    }
    print("Sites whose loss stops GPU production:", report["single_site_failures"]["count"])

    S = bom.site_supply_graph()
    raw = [n for n in S if S.in_degree(n) == 0]
    S.add_edges_from(("SOURCE", n) for n in raw)
    sink = "SINK"
    # cut between the suppliers and final assembly: assembly sites are merged into the sink
    roots = [n for n in list(S) if isinstance(n, tuple) and n[0] == "0"]
    S.add_edges_from([(p, sink) for r in roots for p in S.predecessors(r)])
    S.remove_nodes_from(roots)
    cut = nx.minimum_node_cut(S, "SOURCE", sink)
    report["min_node_cut_or_view"] = {
        "graph_nodes": S.number_of_nodes(), "graph_edges": S.number_of_edges(),
        "cut_size": len(cut), "cut_components": Counter(c for c, _ in cut).most_common(10),
        "note": "Max-flow cut treats inputs as alternatives (OR); the single-site test above is AND-aware.",
    }
    print("Min node cut (OR view):", len(cut))

    # ------------------------------------------------------------ 3. Monte Carlo
    rng = np.random.default_rng(seed)
    totals = []
    t = time.time()
    for _ in range(runs):
        Ts = tg.site_travel_matrix(tg.sample_weights(rng))
        totals.append(bom.lead_time(Ts, tg.mfg_vector(rng=rng))["total"])
    totals = np.array(totals)
    report["monte_carlo"] = {
        "runs": runs, "seconds_per_run": round((time.time() - t) / max(runs, 1), 2),
        "mean_days": round(float(totals.mean()), 2),
        "p5_days": round(float(np.percentile(totals, 5)), 2),
        "p95_days": round(float(np.percentile(totals, 95)), 2),
    }
    print("Monte Carlo:", report["monte_carlo"])

    # regional disruption: all Taiwan sites and hubs offline
    tw_fac = np.array([tg.node_info[f"{f}__DELIVERED"]["country"] == "Taiwan" for f in tg.facilities])
    tw_nodes = {i for i, n in enumerate(tg.node_ids)
                if tg.node_info[n]["country"] in ("Taiwan", "TW") and tg.node_info[n]["entity_category"] != "facility"}
    keep = np.array([(s not in tw_nodes and d not in tw_nodes) for s, d in zip(tg.src, tg.dst)])
    Tt = tg.site_travel_matrix(keep=keep)
    tw = bom.lead_time(Tt, mfg, dead_sites=tw_fac)
    report["scenario_taiwan_offline"] = {
        "sites_removed": int(tw_fac.sum()), "hubs_removed": len(tw_nodes) // 2,
        "gpu_lead_time_days": None if not np.isfinite(tw["total"]) else round(tw["total"], 2),
        "production_possible": bool(np.isfinite(tw["total"])),
    }
    print("Taiwan offline:", report["scenario_taiwan_offline"])

    json.dump(report, open(OUT / "readiness_check.json", "w"), indent=2, default=str)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=30)
    p.add_argument("--seed", type=int, default=168)
    args = p.parse_args()
    main(args.runs, args.seed)
