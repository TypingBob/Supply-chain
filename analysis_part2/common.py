"""
Shared setup for Part 2: transport, hub and manufacturing-delay disruption.

Part 1 (analysis/) kills facilities and asks "can a GPU still be built?".
Part 2 keeps every facility alive and instead breaks or slows the links between
them: airports and seaports, road/air/sea legs, and manufacturing times. Because it
runs on the weighted travel-time graph (Data/master_graph), every scenario gives
two answers: is a GPU still buildable, and how many days does it now take.

Everything here reuses Code/supply_model.py (Dijkstra site-to-site travel matrix and
the AND/OR BOM lead-time recursion), so Part 2 numbers line up with the 296-day
baseline from the travel-time-weights work.
"""

from __future__ import annotations

import sys
from functools import cached_property
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "Code"))

from supply_model import BomModel, TransportGraph  # noqa: E402

OUT = HERE / "outputs"
FIG = HERE / "figures"
OUT.mkdir(exist_ok=True)
FIG.mkdir(exist_ok=True)

SEED = 168
HUB_CATEGORIES = {"commercial_airport": "airport", "port": "seaport"}
LEG_TYPES = ("facility_to_hub_outbound", "hub_to_facility_delivery", "hub_to_hub_transfer")

# Facility country names -> ISO2 (hubs are stored with ISO2 codes)
COUNTRY_ISO2 = {
    "United States": "US", "Japan": "JP", "China": "CN", "South Korea": "KR", "Taiwan": "TW",
    "Germany": "DE", "Canada": "CA", "India": "IN", "Australia": "AU", "Malaysia": "MY",
    "United Kingdom": "GB", "France": "FR", "Brazil": "BR", "Thailand": "TH", "Singapore": "SG",
    "Mexico": "MX", "Austria": "AT", "Russia": "RU", "Indonesia": "ID", "Italy": "IT",
    "Saudi Arabia": "SA", "Philippines": "PH", "DR Congo": "CD", "Switzerland": "CH",
    "Netherlands": "NL", "Vietnam": "VN", "Jordan": "JO", "Argentina": "AR", "Chile": "CL",
    "Egypt": "EG", "Hungary": "HU", "Spain": "ES", "New Zealand": "NZ", "South Africa": "ZA",
    "Israel": "IL", "Peru": "PE", "Kazakhstan": "KZ", "Finland": "FI", "Mozambique": "MZ",
    "Oman": "OM", "Belgium": "BE", "Morocco": "MA", "Belarus": "BY", "Sweden": "SE",
    "Norway": "NO", "Poland": "PL", "Czech Republic": "CZ", "Ireland": "IE", "Turkey": "TR",
    "United Arab Emirates": "AE", "Qatar": "QA", "Bahrain": "BH", "Kuwait": "KW",
    "Papua New Guinea": "PG", "Romania": "RO", "Slovenia": "SI", "Hong Kong": "HK", "Macau": "MO",
    "Iran": "IR", "Slovakia": "SK", "Angola": "AO", "Zambia": "ZM", "Pakistan": "PK", "Uzbekistan": "UZ",
    "Latvia": "LV", "Yemen": "YE", "North Korea": "KP", "Montenegro": "ME", "Bangladesh": "BD",
    "Estonia": "EE", "Lithuania": "LT", "Lebanon": "LB", "Croatia": "HR", "Myanmar": "MM",
    "Uruguay": "UY", "Serbia": "RS",
}
ISO2_NAME = {v: k for k, v in COUNTRY_ISO2.items()}


class Model:
    """Loads the graph once and exposes the pieces every step needs."""

    def __init__(self):
        self.tg = TransportGraph()
        self.bom = BomModel(self.tg.facilities)
        self.mfg = self.tg.mfg_vector(1)
        self.T0 = self.tg.site_travel_matrix()
        self.base = self.bom.lead_time(self.T0, self.mfg)
        self.base_total = self.base["total"]

        tg = self.tg
        self.entity_of_node = np.array([n.rsplit("__", 1)[0] for n in tg.node_ids])
        self.cat_of_node = np.array([tg.node_info[n]["entity_category"] for n in tg.node_ids])
        hubs = sorted({e for e, c in zip(self.entity_of_node, self.cat_of_node) if c in HUB_CATEGORIES})
        self.hubs = hubs
        self.hub_index = {h: i for i, h in enumerate(hubs)}
        info = {n.rsplit("__", 1)[0]: tg.node_info[n] for n in tg.node_ids}
        self.hub_name = {h: info[h]["name"] for h in hubs}
        self.hub_country = {h: info[h]["country"] for h in hubs}
        self.hub_kind = {h: HUB_CATEGORIES[info[h]["entity_category"]] for h in hubs}
        # hub id (or -1) for both endpoints of every transport edge
        node_hub = np.array([self.hub_index.get(e, -1) for e in self.entity_of_node])
        self.edge_src_hub = node_hub[tg.src]
        self.edge_dst_hub = node_hub[tg.dst]
        self.fac_name = [tg.node_info[f"{f}__DELIVERED"]["name"] for f in tg.facilities]
        self.fac_country = [tg.node_info[f"{f}__DELIVERED"]["country"] for f in tg.facilities]
        self.fac_company = [tg.node_info[f"{f}__DELIVERED"]["company"] for f in tg.facilities]
        # facilities served by each hub (road legs)
        self.hub_sites: dict[str, set[int]] = {h: set() for h in hubs}
        for k, e in enumerate(tg.edges):
            if e["edge_type"] == "facility_to_hub_outbound":
                h = self.entity_of_node[tg.dst[k]]
                self.hub_sites[h].add(tg.fac_index[e["source_node"].rsplit("__", 1)[0]])
        self.is_leg = np.isin(tg.edge_type, LEG_TYPES)

    # ------------------------------------------------------------------ links
    @cached_property
    def supply_pairs(self) -> tuple[np.ndarray, np.ndarray]:
        """(supplier site, consumer site) index pairs for every BOM link: a site that
        makes input i and a site that makes a component c that uses i."""
        src, dst = [], []
        for i, c in self.bom.sited_links():
            if c not in self.bom.sites:
                continue
            for a in self.bom.sites[i]:
                for b in self.bom.sites[c]:
                    if a != b:
                        src.append(a)
                        dst.append(b)
        pairs = np.unique(np.array([src, dst]).T, axis=0)
        return pairs[:, 0], pairs[:, 1]

    # ------------------------------------------------------------------ evaluate
    def keep_without_hubs(self, hub_ids) -> np.ndarray:
        dead = np.zeros(len(self.hubs) + 1, bool)  # last slot is the -1 "not a hub" index
        for h in hub_ids:
            dead[self.hub_index[h]] = True
        return ~(dead[self.edge_src_hub] | dead[self.edge_dst_hub])

    def keep_border_closed(self, iso2: str) -> np.ndarray:
        """Cut a country off from international air and sea freight: drop every hub-to-hub
        leg with exactly one end in that country. Its hubs still work for domestic legs,
        so sites inside the country keep supplying each other."""
        if not hasattr(self, "_edge_country"):
            hub_iso = np.array([self.hub_country[h] for h in self.hubs] + [""])
            self._edge_src_iso = hub_iso[self.edge_src_hub]
            self._edge_dst_iso = hub_iso[self.edge_dst_hub]
            self._edge_country = True
        h2h = (self.edge_src_hub >= 0) & (self.edge_dst_hub >= 0) & (self.tg.src != self.tg.dst)
        cross = (self._edge_src_iso == iso2) ^ (self._edge_dst_iso == iso2)
        return ~(h2h & cross)

    def evaluate(self, weights=None, keep=None, mfg=None, dead_sites=None, T=None) -> dict:
        """Run one scenario: transport matrix -> lead time -> summary metrics."""
        if T is None:
            T = self.tg.site_travel_matrix(weights, keep)
        res = self.bom.lead_time(T, self.mfg if mfg is None else mfg, dead_sites=dead_sites)
        a, b = self.supply_pairs
        link = T[a, b]
        base = self.T0[a, b]
        ok = np.isfinite(link)
        off = T.copy()
        np.fill_diagonal(off, 0.0)
        # a site is isolated when it can reach (or be reached from) no other site
        isolated = int(((np.isinf(off).sum(axis=1) >= len(off) - 1)
                        | (np.isinf(off).sum(axis=0) >= len(off) - 1)).sum())
        total = res["total"]
        lost = [c for c, r in res["ready"].items() if not np.isfinite(r).any()]
        return {
            "buildable": bool(np.isfinite(total)),
            "lead_time_days": float(total) if np.isfinite(total) else None,
            "added_days": float(total - self.base_total) if np.isfinite(total) else None,
            "supply_links_broken": int((~ok).sum()),
            "supply_link_mean_added_days": float((link[ok] - base[ok]).mean()) if ok.any() else None,
            "supply_link_max_added_days": float((link[ok] - base[ok]).max()) if ok.any() else None,
            "sites_isolated": isolated,
            "components_unproducible": len(lost),
            "_lost": lost,
            "_T": T,
            "_res": res,
        }


def root_causes(m: Model, res: dict) -> list[str]:
    """Unproducible components whose own sited inputs are all still producible: the
    first links to break, rather than everything downstream of them."""
    ready = res["ready"]
    dead = {c for c, r in ready.items() if not np.isfinite(r).any()}
    out = []
    for c in dead:
        ins = m.bom.inputs.get(c, [])
        if not any(i in dead for i in ins):
            out.append(m.bom.nodes[c]["name"])
    return sorted(out)


def strip(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}
