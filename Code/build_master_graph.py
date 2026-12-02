"""
Rebuild the master supply-chain state graph with weighted travel edges.

Inputs (all in ../update/):
    full_supply_chain_facilities.csv
    full_supply_chain_nearest_hubs_updated.csv
    manufacturing_time_edges.json
    customs_dwell_time_edges.json

Outputs (in ../Data/master_graph/):
    nodes.csv                    one row per state node
    edges_core.csv               manufacturing, hub dwell, facility->hub and hub->facility road edges
    edges_hub_air.csv.gz         every ordered airport->airport pair
    edges_hub_sea.csv.gz         every ordered seaport->seaport pair
    sea_distance_km.csv.gz       cache of searoute distances (symmetric pairs)
    travel_time_assumptions.csv  every parameter with its range and source
    metadata.json                counts and method notes

Every edge has weight_days (likely), min_days and max_days.

Node states follow the existing master graph:
    <facility>__DELIVERED -> <facility>__READY_TO_SHIP           (manufacturing)
    AIRPORT|PORT:<id>__DELIVERED -> ...__READY_TO_SENT_OUT       (customs and dwell)
    <facility>__READY_TO_SHIP -> <hub>__DELIVERED                (road, outbound)
    <hub>__READY_TO_SENT_OUT -> <hub2>__DELIVERED                (air or sea, same type)
    <hub>__READY_TO_SENT_OUT -> <facility>__DELIVERED            (road, delivery)

Run:  python Code/build_master_graph.py
"""

from __future__ import annotations

import csv
import gzip
import json
import time
from pathlib import Path

import numpy as np

import travel_times as tt

ROOT = Path(__file__).resolve().parent.parent
IN_DIR = ROOT / "update"
ADD_DIR = ROOT / "Data" / "additions"   # researched sites and overrides, each with sources
OUT_DIR = ROOT / "Data" / "master_graph"

# Tier values used by manufacturing_time_edges.json (days), reused for added sites.
TIER_DAYS = {
    "frontend_semiconductor_wafer_fab": 45.0, "backend_packaging_and_substrates": 21.0,
    "metals_refining_and_alloy_processing": 14.0, "specialty_chemicals_and_materials": 12.0,
    "pcb_and_electronics_assembly": 10.0, "general_industrial_manufacturing": 10.0,
    "thermal_electromechanical_components": 8.0, "raw_material_extraction_and_prep": 7.0,
}

HUB_PREFIX = {"commercial_airport": "AIRPORT", "port": "PORT"}
LONG_ROAD_FLAG_KM = 800.0

EDGE_FIELDS = [
    "edge_id", "edge_type", "source_node", "target_node", "mode",
    "distance_km", "distance_method", "weight_days", "min_days", "max_days", "weight_source",
]


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def load_facilities() -> dict[str, dict]:
    fac: dict[str, dict] = {}
    with open(IN_DIR / "full_supply_chain_facilities.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            fid = row["facility_id"]
            if fid not in fac:
                fac[fid] = row
    added = ADD_DIR / "raw_material_sites.csv"
    if added.exists():
        with open(added, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                fac.setdefault(row["facility_id"], row)
    return fac


def hub_rows():
    """Nearest-hub rows from Robby's file plus the researched additions."""
    files = [IN_DIR / "full_supply_chain_nearest_hubs_updated.csv", ADD_DIR / "raw_material_nearest_hubs.csv"]
    for path in files:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                yield from csv.DictReader(f)


def load_hubs() -> dict[str, dict]:
    """Hubs keyed by node prefix id, e.g. AIRPORT:RJAA or PORT:12730."""
    data = json.load(open(IN_DIR / "customs_dwell_time_edges.json", encoding="utf-8"))
    hubs = {}
    for e in data["edges"]:
        hid = f"{HUB_PREFIX[e['hub_type']]}:{e['hub_id']}"
        hubs[hid] = {
            "hub_key": hid, "hub_id": e["hub_id"], "hub_type": e["hub_type"], "hub_name": e["hub_name"],
            "country": e.get("country_or_code"), "lat": float(e["latitude"]), "lon": float(e["longitude"]),
        }
    # hubs that only the added sites use
    for r in hub_rows():
        hid = f"{HUB_PREFIX[r['hub_type']]}:{r['hub_id']}"
        if hid not in hubs:
            hubs[hid] = {
                "hub_key": hid, "hub_id": r["hub_id"], "hub_type": r["hub_type"], "hub_name": r["hub_name"],
                "country": r["hub_country_code_or_name"], "lat": float(r["hub_latitude"]),
                "lon": float(r["hub_longitude"]),
            }
    return hubs


def load_manufacturing() -> dict[str, dict]:
    data = json.load(open(IN_DIR / "manufacturing_time_edges.json", encoding="utf-8"))
    mfg = {}
    for e in data["edges"]:
        mfg.setdefault(e["facility_id"], dict(e))
    lo_m, _, hi_m = tt.a("manufacturing_range_multiplier")
    for e in mfg.values():
        w = float(e["weight_days"])
        e["range"] = (round(w * lo_m, 3), w, round(w * hi_m, 3))
        e["mfg_source"] = "manufacturing_time_edges.json tier value"
    added = ADD_DIR / "raw_material_sites.csv"
    if added.exists():
        with open(added, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                w = TIER_DAYS[r["mfg_process_tier"]]
                mfg[r["facility_id"]] = {"weight_days": w, "mfg_process_tier": r["mfg_process_tier"],
                                         "range": (round(w * lo_m, 3), w, round(w * hi_m, 3)),
                                         "mfg_source": "tier value applied to researched site"}
    overrides = ADD_DIR / "manufacturing_time_overrides.csv"
    if overrides.exists():
        with open(overrides, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                mfg[r["facility_id"]] = {
                    "weight_days": float(r["likely_days"]), "mfg_process_tier": r["mfg_process_tier"],
                    "range": (float(r["min_days"]), float(r["likely_days"]), float(r["max_days"])),
                    "mfg_source": f"override: {r['source_ids']}",
                }
    return mfg


def sea_distances(ports: list[dict]) -> dict[tuple[str, str], tuple[float, str]]:
    """Symmetric port-pair sea distances, cached to disk because searoute is slow."""
    cache_path = OUT_DIR / "sea_distance_km.csv.gz"
    cache: dict[tuple[str, str], tuple[float, str]] = {}
    if cache_path.exists():
        with gzip.open(cache_path, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cache[(r["port_a"], r["port_b"])] = (float(r["sea_km"]), r["method"])

    keys = sorted(p["hub_key"] for p in ports)
    by_key = {p["hub_key"]: p for p in ports}
    todo = [(a, b) for i, a in enumerate(keys) for b in keys[i + 1:] if (a, b) not in cache]
    if todo:
        print(f"Computing {len(todo):,} sea routes (cached afterwards)...")
        t0 = time.time()
        for n, (a, b) in enumerate(todo, 1):
            pa, pb = by_key[a], by_key[b]
            try:
                cache[(a, b)] = tt.sea_route_km(pa["lon"], pa["lat"], pb["lon"], pb["lat"])
            except Exception:  # searoute can fail on odd coordinates
                gc = float(tt.haversine_km(pa["lat"], pa["lon"], pb["lat"], pb["lon"]))
                cache[(a, b)] = (gc * tt.a("sea_fallback_detour_factor")[1], "great_circle_x_detour")
            if n % 20000 == 0:
                print(f"  {n:,}/{len(todo):,}  {time.time() - t0:.0f}s")
        rows = [{"port_a": a, "port_b": b, "sea_km": round(km, 1), "method": m}
                for (a, b), (km, m) in sorted(cache.items())]
        _write_csv(cache_path, rows, ["port_a", "port_b", "sea_km", "method"])
    return cache


def build() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    facilities = load_facilities()
    hubs = load_hubs()
    mfg = load_manufacturing()

    # ---------------- nodes ----------------
    nodes = []
    for fid, f in facilities.items():
        for state in ("DELIVERED", "READY_TO_SHIP"):
            nodes.append({
                "node_id": f"{fid}__{state}", "entity_id": fid, "entity_category": "facility",
                "name": f["facility_name"], "company": f["company"], "country": f["country"],
                "latitude": f["latitude"], "longitude": f["longitude"], "state": state,
            })
    for hid, h in hubs.items():
        for state in ("DELIVERED", "READY_TO_SENT_OUT"):
            nodes.append({
                "node_id": f"{hid}__{state}", "entity_id": hid, "entity_category": h["hub_type"],
                "name": h["hub_name"], "company": "", "country": h["country"],
                "latitude": h["lat"], "longitude": h["lon"], "state": state,
            })

    core: list[dict] = []

    # ---------------- manufacturing ----------------
    for fid in facilities:
        e = mfg.get(fid)
        if e is None:
            continue
        lo, w, hi = e["range"]
        core.append({
            "edge_id": f"MFG_{fid}", "edge_type": "manufacturing_time",
            "source_node": f"{fid}__DELIVERED", "target_node": f"{fid}__READY_TO_SHIP", "mode": "",
            "distance_km": "", "distance_method": e.get("mfg_process_tier", ""),
            "weight_days": w, "min_days": lo, "max_days": hi, "weight_source": e["mfg_source"],
        })

    # ---------------- hub dwell ----------------
    for hid, h in hubs.items():
        lo, mid, hi = tt.a("airport_dwell_days" if h["hub_type"] == "commercial_airport" else "port_dwell_days")
        core.append({
            "edge_id": f"DWELL_{hid}", "edge_type": "customs_and_dwell_time",
            "source_node": f"{hid}__DELIVERED", "target_node": f"{hid}__READY_TO_SENT_OUT", "mode": "",
            "distance_km": "", "distance_method": "", "weight_days": mid, "min_days": lo, "max_days": hi,
        })

    # ---------------- road: facility <-> nearest hubs ----------------
    long_road = 0
    seen = set()
    for r in hub_rows():
        fid = r["facility_id"]
        hid = f"{HUB_PREFIX[r['hub_type']]}:{r['hub_id']}"
        if fid not in facilities or hid not in hubs or (fid, hid) in seen:
            continue
        seen.add((fid, hid))
        fac = facilities[fid]
        gc = float(tt.haversine_km(float(fac["latitude"]), float(fac["longitude"]),
                                   hubs[hid]["lat"], hubs[hid]["lon"]))
        lo, mid, hi = (round(float(x), 3) for x in tt.road_leg_days(gc))
        method = "great_circle_x_road_detour"
        if gc > LONG_ROAD_FLAG_KM:
            long_road += 1
            method += ";long_road_leg_check"
        base = {"mode": "road", "distance_km": round(gc * tt.a("road_detour_factor")[1], 1),
                "distance_method": method, "weight_days": mid, "min_days": lo, "max_days": hi}
        core.append({"edge_id": f"OUT_{fid}_{hid}", "edge_type": "facility_to_hub_outbound",
                     "source_node": f"{fid}__READY_TO_SHIP", "target_node": f"{hid}__DELIVERED", **base})
        core.append({"edge_id": f"IN_{hid}_{fid}", "edge_type": "hub_to_facility_delivery",
                     "source_node": f"{hid}__READY_TO_SENT_OUT", "target_node": f"{fid}__DELIVERED", **base})

    _write_csv(OUT_DIR / "edges_core.csv", core, EDGE_FIELDS)

    # ---------------- hub -> hub, same type ----------------
    counts = {}
    airports = [h for h in hubs.values() if h["hub_type"] == "commercial_airport"]
    ports = [h for h in hubs.values() if h["hub_type"] == "port"]

    # air: vectorised great circle
    lat = np.array([h["lat"] for h in airports])
    lon = np.array([h["lon"] for h in airports])
    gc = tt.haversine_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    lo, mid, hi = tt.air_leg_days(gc)
    rows = []
    for i, a in enumerate(airports):
        for j, b in enumerate(airports):
            if i == j:
                continue
            rows.append({
                "edge_id": f"AIR_{a['hub_id']}_{b['hub_id']}", "edge_type": "hub_to_hub_transfer",
                "source_node": f"{a['hub_key']}__READY_TO_SENT_OUT", "target_node": f"{b['hub_key']}__DELIVERED",
                "mode": "air", "distance_km": round(float(gc[i, j]) * tt.a("air_route_factor")[1], 1),
                "distance_method": "great_circle_x_air_route_factor",
                "weight_days": round(float(mid[i, j]), 3), "min_days": round(float(lo[i, j]), 3),
                "max_days": round(float(hi[i, j]), 3),
            })
    _write_csv(OUT_DIR / "edges_hub_air.csv.gz", rows, EDGE_FIELDS)
    counts["hub_to_hub_air"] = len(rows)

    # sea: searoute distances
    dist = sea_distances(ports)
    rows = []
    methods = {}
    for a in ports:
        for b in ports:
            if a is b:
                continue
            key = tuple(sorted((a["hub_key"], b["hub_key"])))
            km, method = dist[key]
            methods[method] = methods.get(method, 0) + 1
            lo, mid, hi = (round(float(x), 3) for x in tt.sea_leg_days(km))
            rows.append({
                "edge_id": f"SEA_{a['hub_id']}_{b['hub_id']}", "edge_type": "hub_to_hub_transfer",
                "source_node": f"{a['hub_key']}__READY_TO_SENT_OUT", "target_node": f"{b['hub_key']}__DELIVERED",
                "mode": "sea", "distance_km": round(km, 1), "distance_method": method,
                "weight_days": mid, "min_days": lo, "max_days": hi,
            })
    _write_csv(OUT_DIR / "edges_hub_sea.csv.gz", rows, EDGE_FIELDS)
    counts["hub_to_hub_sea"] = len(rows)

    _write_csv(OUT_DIR / "nodes.csv", nodes, list(nodes[0].keys()))
    _write_csv(OUT_DIR / "travel_time_assumptions.csv", tt.assumptions_table(),
               ["parameter", "min_time_value", "likely", "max_time_value", "unit", "source"])

    for e in core:
        counts[e["edge_type"]] = counts.get(e["edge_type"], 0) + 1
    meta = {
        "description": "Master supply-chain state graph with weighted travel edges (days).",
        "time_unit": "days",
        "weights": "weight_days = likely; min_days/max_days bound a triangular distribution for Monte Carlo.",
        "nodes": len(nodes),
        "facilities": len(facilities),
        "facilities_without_manufacturing_time": sum(1 for f in facilities if f not in mfg),
        "airports": len(airports),
        "seaports": len(ports),
        "edges_by_type": counts,
        "edges_total": sum(counts.values()),
        "sea_distance_methods": methods,
        "road_legs_over_800km_gc_flagged": long_road,
        "allowed_movements": ["facility->hub (road)", "hub->hub same type (air or sea)", "hub->facility (road)"],
        "inputs": ["update/full_supply_chain_facilities.csv", "update/full_supply_chain_nearest_hubs_updated.csv",
                   "update/manufacturing_time_edges.json", "update/customs_dwell_time_edges.json",
                   "Data/additions/raw_material_sites.csv", "Data/additions/raw_material_nearest_hubs.csv",
                   "Data/additions/manufacturing_time_overrides.csv"],
    }
    json.dump(meta, open(OUT_DIR / "metadata.json", "w"), indent=2)
    return meta


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
