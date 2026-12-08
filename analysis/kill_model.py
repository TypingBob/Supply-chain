"""
Part 1 (v2): facility + hub kill on the weighted master graph.

Graph: Data/master_graph (3,236 state nodes = 1,618 entities x 2 states,
561,436 weighted edges). Entities are 565 facilities (DELIVERED / READY_TO_SHIP)
and 1,053 hubs: 525 airports + 528 seaports (DELIVERED / READY_TO_SENT_OUT).

Kill rule (one Bernoulli draw per entity at rate f):
  A killed entity loses BOTH of its states, i.e. every edge touching either node:
    facility: hub_to_facility_delivery (inbound transport)
              manufacturing_time       (DELIVERED -> READY_TO_SHIP process edge)
              facility_to_hub_outbound (outbound transport)
    hub:      hub_to_facility_delivery / facility_to_hub_outbound (road legs)
              customs_and_dwell_time   (DELIVERED -> READY_TO_SENT_OUT)
              hub_to_hub_transfer      (every air or sea leg in or out)
  No weights are changed; edges are only kept or removed.

Lead time: Code/supply_model.py (same model as Part 2). Dijkstra over the
surviving transport edges gives site-to-site days; the BOM recursion adds
manufacturing days at each site. So lead time = transport + process edges.
The baseline with nothing killed is 296.4 days.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "Code"))

from supply_model import BomModel, TransportGraph  # noqa: E402

OUT = HERE / "outputs"
FIG = HERE / "figures"

RATES = (0.005, 0.01, 0.02)
TRIALS = 1000
SEED = 7
ROOT = "0"
HUB_CATEGORIES = {"commercial_airport", "port"}
EDGE_TYPES = (
    "hub_to_facility_delivery",
    "manufacturing_time",
    "facility_to_hub_outbound",
    "customs_and_dwell_time",
    "hub_to_hub_transfer",
)


class KillModel:
    def __init__(self):
        tg = self.tg = TransportGraph()
        self.bom = BomModel(tg.facilities)
        self.mfg = tg.mfg_vector(1)
        self.T0 = tg.site_travel_matrix()
        self.base = self.bom.lead_time(self.T0, self.mfg)
        self.base_total = float(self.base["total"])

        info = {n.rsplit("__", 1)[0]: tg.node_info[n] for n in tg.node_ids}
        self.facilities = list(tg.facilities)
        self.hubs = sorted(e for e, d in info.items() if d["entity_category"] in HUB_CATEGORIES)
        self.entities = self.facilities + self.hubs
        self.n_fac = len(self.facilities)
        self.ent_index = {e: i for i, e in enumerate(self.entities)}
        self.name = {e: info[e]["name"] for e in self.entities}
        self.kind = {e: ("facility" if i < self.n_fac else
                         ("airport" if info[e]["entity_category"] == "commercial_airport" else "seaport"))
                     for i, e in enumerate(self.entities)}
        self.country = {e: info[e].get("country", "") for e in self.entities}

        node_ent = np.array([self.ent_index[n.rsplit("__", 1)[0]] for n in tg.node_ids])
        self.edge_src_ent = node_ent[tg.src]
        self.edge_dst_ent = node_ent[tg.dst]
        self.edge_type = tg.edge_type
        # facilities that make at least one BOM component
        self.bom_sites = np.zeros(self.n_fac, bool)
        for idx in self.bom.sites.values():
            self.bom_sites[idx] = True

    # ------------------------------------------------------------------ kill
    def kill(self, dead: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
        """dead: bool mask over self.entities. Returns (keep mask over transport
        edges, dead facility mask, removed-edge counts by type)."""
        touched = dead[self.edge_src_ent] | dead[self.edge_dst_ent]
        keep = ~touched
        dead_sites = dead[: self.n_fac]
        removed = Counter(self.edge_type[touched].tolist())
        removed["manufacturing_time"] = int(dead_sites.sum())  # process edge of each dead facility
        return keep, dead_sites, {t: int(removed.get(t, 0)) for t in EDGE_TYPES}

    def evaluate(self, dead: np.ndarray) -> dict:
        keep, dead_sites, removed = self.kill(dead)
        if not dead.any():
            T, res = self.T0, self.base
        else:
            T = self.tg.site_travel_matrix(keep=keep)
            res = self.bom.lead_time(T, self.mfg, dead_sites=dead_sites)
        total = float(res["total"])
        ok = np.isfinite(total)
        return {
            "buildable": bool(ok),
            "lead_time_days": total if ok else None,
            "added_days": total - self.base_total if ok else None,
            "removed": removed,
            "root_causes": root_causes(self, res) if not ok else [],
            "_res": res,
        }

    # ------------------------------------------------------------------ baseline
    def baseline_breakdown(self) -> dict:
        chain = self.bom.critical_path(self.base, self.T0, self.mfg, ROOT)
        mfg = sum(c.get("mfg_days", 0.0) for c in chain if c.get("site"))
        transport = sum(c.get("inbound_transport_days", 0.0) for c in chain)
        return {
            "baseline_lead_time_days": round(self.base_total, 2),
            "critical_path_manufacturing_days": round(mfg, 2),
            "critical_path_transport_days": round(self.base_total - mfg, 2),
            "critical_path_transport_days_from_legs": round(transport, 2),
            "critical_path": [
                {k: v for k, v in c.items()} | ({"site_name": self.name.get(c["site"])} if c.get("site") else {})
                for c in chain
            ],
        }


def root_causes(m: KillModel, res: dict) -> list[str]:
    """Unproducible components whose own sited inputs are still producible."""
    ready = res["ready"]
    dead = {c for c, r in ready.items() if not np.isfinite(r).any()}
    # siteless (bridged) components count as lost when they can reach no site at all
    dead |= {c for c, a in res["arrival"].items() if c not in m.bom.sites and not np.isfinite(a).any()}
    out = []
    for c in dead:
        if not any(i in dead for i in m.bom.inputs.get(c, [])):
            if c in m.bom.sites:
                out.append(m.bom.nodes[c]["name"])
    if not out and np.isinf(res["total"]):
        # every sited component survives somewhere, but no route joins them up
        out.append("(no route between surviving suppliers)")
    return sorted(out)
