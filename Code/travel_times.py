"""
Travel-time and handling-time assumptions for the GPU supply-chain master graph.

Every edge weight is a (min, likely, max) triple in days, so the same graph can be
used for deterministic shortest paths (use "likely") and for Monte Carlo runs
(sample a triangular distribution between min and max with mode "likely").

All transport legs are estimated from coordinates. No carrier schedules are used.
Road legs use great-circle distance times a road detour factor; sea legs use the
`searoute` package (shortest path on a global maritime network) and fall back to
great-circle times a detour factor if it is not installed.

Allowed movements (matches the project scope):
    facility --road--> nearest hub (airport or seaport)
    hub --same mode--> hub   (airport to airport, seaport to seaport)
    hub --road--> facility
"""

from __future__ import annotations


import numpy as np

EARTH_RADIUS_KM = 6371.0088
KNOT_KMH = 1.852

# (min, likely, max). For speeds, "min" time uses the FAST value.
ASSUMPTIONS = {
    # ---- Road (facility <-> hub) ----
    "road_detour_factor": {
        "values": (1.15, 1.30, 1.50),
        "unit": "ratio road km / great-circle km",
        "source": "Ballou, Rahardja & Sakai (2002), Transportation Research Part A 36(9):843-848, "
                  "country circuity factors ~1.1-1.4; Boscoe, Henry & Zdeb (2012), "
                  "The Professional Geographer 64(2):188-196, mean driving/straight-line ratio ~1.4 "
                  "for short trips, falling with distance.",
    },
    "truck_speed_kmh": {
        "values": (70.0, 60.0, 45.0),
        "unit": "km/h average including urban sections",
        "source": "60 km/h used in the earlier project model (tianliu11/gpu-supply-chain-database, "
                  "code/build_unified_gpu_database.py); range is a modelling assumption.",
    },
    "truck_driving_hours_per_day": {
        "values": (11.0, 10.0, 9.0),
        "unit": "hours of driving per 24 h",
        "source": "US FMCSA 11-hour driving limit (49 CFR 395.3); EU Regulation (EC) No 561/2006 "
                  "9-hour daily driving limit (extendable to 10 h twice a week).",
    },
    "road_handling_days": {
        "values": (0.10, 0.25, 0.50),
        "unit": "days per road leg (loading, dispatch, gate)",
        "source": "0.25 d from the earlier project model; range is a modelling assumption.",
    },
    # ---- Air (airport -> airport) ----
    "air_route_factor": {
        "values": (1.00, 1.05, 1.10),
        "unit": "ratio flown km / great-circle km",
        "source": "1.05 from the earlier project model; airway routing typically adds a few percent.",
    },
    "air_block_speed_kmh": {
        "values": (900.0, 800.0, 700.0),
        "unit": "km/h gate-to-gate",
        "source": "Wide-body freighter cruise ~850-900 km/h; block speed lower after taxi/climb. "
                  "800 km/h likely value per project plan.",
    },
    "air_handling_days": {
        "values": (0.5, 1.0, 2.0),
        "unit": "days per flight (booking, build-up, connection)",
        "source": "Project plan: 1-2 days air-cargo handling; terminal customs dwell is a separate edge.",
    },
    # ---- Sea (port -> port) ----
    "sea_speed_knots": {
        "values": (18.0, 16.0, 14.0),
        "unit": "knots",
        "source": "Container-ship service speeds after slow steaming ~14-18 kn; Notteboom & Vernimmen "
                  "(2009), Journal of Transport Geography 17(5):325-337. Earlier project model used "
                  "30 km/h (16.2 kn).",
    },
    "sea_fallback_detour_factor": {
        "values": (1.20, 1.30, 1.50),
        "unit": "ratio sea km / great-circle km (only when searoute is unavailable)",
        "source": "Modelling assumption; searoute is used when installed.",
    },
    "sea_schedule_wait_days": {
        "values": (0.0, 3.5, 7.0),
        "unit": "days waiting for a sailing",
        "source": "Assumes weekly liner service: wait is uniform 0-7 days, mean 3.5.",
    },
    # ---- Hub dwell (DELIVERED -> READY_TO_SENT_OUT) ----
    "airport_dwell_days": {
        "values": (0.5, 1.5, 3.0),
        "unit": "days customs + terminal dwell",
        "source": "1.5 d likely from customs_dwell_time_edges.json (TypingBob/Supply-chain); range assumed.",
    },
    "port_dwell_days": {
        "values": (2.7, 5.0, 10.0),
        "unit": "days customs + container terminal dwell",
        "source": "5.0 d likely from customs_dwell_time_edges.json; min = observed mean import dwell "
                  "2.74 d at Los Angeles/Long Beach, Oct 2025 (Pacific Merchant Shipping Association); "
                  "max assumed for congested ports.",
    },
    # ---- Manufacturing (DELIVERED -> READY_TO_SHIP) ----
    "manufacturing_range_multiplier": {
        "values": (0.75, 1.00, 1.50),
        "unit": "multiplier on the tier value in manufacturing_time_edges.json",
        "source": "Modelling assumption; tier values are single estimates without a published range.",
    },
}


def a(name: str) -> tuple[float, float, float]:
    return ASSUMPTIONS[name]["values"]


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km. Works on scalars or numpy arrays."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(x, dtype=float)) for x in (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def _truck_elapsed_days(road_km, speed_kmh, drive_hours_per_day):
    """Elapsed days for a truck leg, including mandatory daily rest."""
    drive_h = np.asarray(road_km, dtype=float) / speed_kmh
    rests = np.maximum(np.ceil(drive_h / drive_hours_per_day) - 1, 0)
    return (drive_h + rests * (24.0 - drive_hours_per_day)) / 24.0


def road_leg_days(gc_km):
    """(min, likely, max) days for a facility<->hub truck leg."""
    out = []
    for i in range(3):
        km = np.asarray(gc_km, dtype=float) * a("road_detour_factor")[i]
        out.append(
            _truck_elapsed_days(km, a("truck_speed_kmh")[i], a("truck_driving_hours_per_day")[i])
            + a("road_handling_days")[i]
        )
    return tuple(out)


def air_leg_days(gc_km):
    """(min, likely, max) days for an airport->airport flight."""
    gc_km = np.asarray(gc_km, dtype=float)
    return tuple(
        gc_km * a("air_route_factor")[i] / a("air_block_speed_kmh")[i] / 24.0 + a("air_handling_days")[i]
        for i in range(3)
    )


def sea_leg_days(sea_km):
    """(min, likely, max) days for a port->port sailing, given sea-route km."""
    sea_km = np.asarray(sea_km, dtype=float)
    return tuple(
        sea_km / (a("sea_speed_knots")[i] * KNOT_KMH) / 24.0 + a("sea_schedule_wait_days")[i]
        for i in range(3)
    )


def sea_route_km(lon1, lat1, lon2, lat2) -> tuple[float, str]:
    """Shortest maritime distance; returns (km, method)."""
    try:
        import searoute as sr  # type: ignore

        route = sr.searoute([lon1, lat1], [lon2, lat2], units="km")
        return float(route["properties"]["length"]), "searoute"
    except ImportError:
        gc = float(haversine_km(lat1, lon1, lat2, lon2))
        return gc * a("sea_fallback_detour_factor")[1], "great_circle_x_detour"


def triangular_sample(rng: np.random.Generator, lo, mode, hi):
    """Vectorised triangular sampling that tolerates lo == hi."""
    lo, mode, hi = (np.asarray(x, dtype=float) for x in (lo, mode, hi))
    out = np.array(mode, dtype=float, copy=True)
    spread = hi > lo
    if np.any(spread):
        out[spread] = rng.triangular(lo[spread], mode[spread], hi[spread])
    return out


def assumptions_table() -> list[dict]:
    rows = []
    for name, spec in ASSUMPTIONS.items():
        lo, mid, hi = spec["values"]
        rows.append({"parameter": name, "min_time_value": lo, "likely": mid, "max_time_value": hi,
                     "unit": spec["unit"], "source": spec["source"]})
    return rows


if __name__ == "__main__":
    for km in (50, 300, 1200):
        print("road", km, [round(float(x), 2) for x in road_leg_days(km)])
    print("air 10000 km", [round(float(x), 2) for x in air_leg_days(10000)])
    print("sea 18900 km", [round(float(x), 2) for x in sea_leg_days(18900)])
