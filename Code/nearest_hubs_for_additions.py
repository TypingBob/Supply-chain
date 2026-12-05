"""
Nearest 3 airports and 3 seaports for each added site in Data/additions/raw_material_sites.csv.

Uses the same hub universe and filters as tianliu11/gpu-supply-chain-database
(code/build_full_supply_chain_evidence.py): OurAirports scheduled medium/large airports
with an IATA code, and NGA World Port Index ports. Pass the folder holding those
snapshots (data/raw in that repo):

    python Code/nearest_hubs_for_additions.py /path/to/gpu-supply-chain-database/data/raw

Writes Data/additions/raw_material_nearest_hubs.csv in the same columns as
update/full_supply_chain_nearest_hubs_updated.csv.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

from travel_times import haversine_km

ROOT = Path(__file__).resolve().parent.parent
ADD = ROOT / "Data" / "additions"


def load_airports(raw: Path):
    out = []
    with open(raw / "ourairports_airports.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("scheduled_service") != "yes" or r.get("type") not in {"large_airport", "medium_airport"} \
                    or not r.get("iata_code"):
                continue
            out.append({"hub_id": r["ident"], "hub_name": r["name"], "country": r["iso_country"],
                        "lat": float(r["latitude_deg"]), "lon": float(r["longitude_deg"])})
    return out


def load_ports(raw: Path):
    out = []
    for path in sorted(raw.glob("world_port_index_*.geojson")):
        for feat in json.loads(path.read_text(encoding="utf-8")).get("features", []):
            p, c = feat.get("properties", {}), feat.get("geometry", {}).get("coordinates", [])
            if len(c) >= 2:
                out.append({"hub_id": str(p.get("INDEX_NO", "")), "hub_name": p.get("PORT_NAME", ""),
                            "country": p.get("COUNTRY", ""), "lat": float(c[1]), "lon": float(c[0])})
    return out


def main(raw: Path):
    sites = list(csv.DictReader(open(ADD / "raw_material_sites.csv", encoding="utf-8")))
    rows = []
    for hub_type, hubs, src in (("commercial_airport", load_airports(raw), "SRC_OURAIRPORTS"),
                                ("port", load_ports(raw), "SRC_NGA_WPI")):
        lat = np.array([h["lat"] for h in hubs])
        lon = np.array([h["lon"] for h in hubs])
        for s in sites:
            d = haversine_km(float(s["latitude"]), float(s["longitude"]), lat, lon)
            for rank, i in enumerate(np.argsort(d)[:3], 1):
                h = hubs[i]
                rows.append({
                    "facility_id": s["facility_id"], "facility_name": s["facility_name"], "company": s["company"],
                    "hub_type": hub_type, "proximity_rank": rank, "hub_id": h["hub_id"], "hub_name": h["hub_name"],
                    "hub_country_code_or_name": h["country"], "hub_latitude": h["lat"], "hub_longitude": h["lon"],
                    "great_circle_distance_km": round(float(d[i]), 1), "source_ids": src,
                    "facility_coordinate_precision": s["coordinate_precision"],
                    "cargo_service_status": "unverified_air_cargo_capability" if hub_type != "port" else "",
                    "caveat": "Nearest by straight-line distance only; cargo suitability and road access unverified.",
                })
    with open(ADD / "raw_material_nearest_hubs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} hub rows for {len(sites)} sites")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
