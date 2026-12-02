"""
Export the weighted master graph as one JSON file in the same layout as the shared
master_supply_chain_graph.json (metadata / nodes / edges), every edge with weights.

    python Code/export_master_json.py      -> Data/master_graph/master_supply_chain_graph_weighted.json.gz

Edge fields: edge_id, edge_type, source_node, target_node, mode, distance_km,
weight_days (likely), min_days, max_days. Gzipped because the plain file is too
large for GitHub (100 MB limit).
"""
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
G = ROOT / "Data" / "master_graph"
IN_DIR = ROOT / "update"
ADD = ROOT / "Data" / "additions"


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def num(x):
    return None if x in ("", None) else float(x)


def main():
    extra = {}
    for path in (IN_DIR / "full_supply_chain_facilities.csv", ADD / "raw_material_sites.csv"):
        for r in rows(path):
            extra.setdefault(r["facility_id"], r)
    nodes = []
    for n in rows(G / "nodes.csv"):
        f = extra.get(n["entity_id"], {})
        node = {
            "node_id": n["node_id"], "entity_id": n["entity_id"], "entity_name": n["name"],
            "entity_category": "facility" if n["entity_category"] == "facility" else "hub",
            "hub_type": None if n["entity_category"] == "facility" else n["entity_category"],
            "company": n["company"] or None, "country": n["country"] or None, "city": f.get("city"),
            "latitude": num(n["latitude"]), "longitude": num(n["longitude"]),
            "facility_type": f.get("facility_type") or (f.get("mfg_process_tier") if f else None),
            "component_categories": f.get("component_categories") or f.get("canonical_component_node_ids"),
            "state": n["state"],
        }
        if n["state"] == "READY_TO_SHIP":
            node["post_mfg_stage"] = "FINISHED_MANUFACTURING"
        nodes.append(node)
    edges = []
    for name in ("edges_core.csv", "edges_hub_air.csv.gz", "edges_hub_sea.csv.gz"):
        for e in rows(G / name):
            edges.append({
                "edge_id": e["edge_id"], "edge_type": e["edge_type"], "source_node": e["source_node"],
                "target_node": e["target_node"], "mode": e["mode"] or None, "distance_km": num(e["distance_km"]),
                "weight_days": float(e["weight_days"]), "min_days": float(e["min_days"]),
                "max_days": float(e["max_days"]),
            })
    by_type = Counter(e["edge_type"] if e["edge_type"] != "hub_to_hub_transfer" else f"hub_to_hub_{e['mode']}"
                      for e in edges)
    meta = json.load(open(G / "metadata.json"))
    doc = {
        "metadata": {
            "description": "Master supply chain state-transition graph with every edge weighted in days "
                           "(weight_days = likely; min_days/max_days for Monte Carlo).",
            "time_unit": "days",
            "sources": meta["inputs"] + ["Data/master_graph/travel_time_assumptions.csv",
                                         "Data/additions/raw_material_sources.csv"],
            "counts": {"nodes": len(nodes), "edges": len(edges), "edges_by_type": dict(by_type)},
            "unweighted_edges": sum(1 for e in edges if e["weight_days"] is None),
        },
        "nodes": nodes,
        "edges": edges,
    }
    out = G / "master_supply_chain_graph_weighted.json.gz"
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    print(out, doc["metadata"]["counts"])


if __name__ == "__main__":
    main()
