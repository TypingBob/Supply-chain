"""
Ties the weighted master graph to the parts list (BOM) so lead time, min-cut and
Monte Carlo analyses can run on it.

Main pieces
-----------
TransportGraph        sparse transport-only graph (road, hub dwell, air/sea legs)
    .site_travel_matrix(weights) -> T[i, j] fastest days from site i (READY_TO_SHIP)
                                     to site j (DELIVERED); Dijkstra on the state graph
    .sample_weights(rng)         -> one Monte Carlo draw of every edge weight
    .path(src, dst)              -> node list of the fastest route (likely weights)

BomModel              reviewed BOM + component -> production sites mapping
    .lead_time(T, mfg_days)      -> ready-time per (component, site) and the GPU total
    .critical_path(...)          -> the chain of components/sites that sets the total
    .site_supply_graph()         -> networkx DiGraph of (component, site) nodes for cuts

Modelling rules (documented so the report can state them):
* A component's inputs are all required (AND), except material_category /
  material_family nodes, where any one member is enough (OR).
* A component with no known production site is "bridged": its own inputs are shipped
  straight to the site of the next component that has sites, and it adds no time.
  This mirrors the bridging rule already used for the vendor network.
* A leaf input with no site and no inputs is not modelled (listed in `unmodelled_leaves`).
* The finished card (node "0") has no public assembly site, so its ready time is the
  slowest of its inputs' earliest ready times (no final delivery leg).
"""

from __future__ import annotations

import csv
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

import travel_times as tt

ROOT = Path(__file__).resolve().parent.parent
IN_DIR = ROOT / "update"
ADD_DIR = ROOT / "Data" / "additions"
# Inputs drawn or recycled on site at every consuming plant (no shipment), read from
# Data/additions/unmodelled_inputs.csv rows whose treatment starts with "on-site".
def _on_site_inputs() -> set[str]:
    path = ADD_DIR / "unmodelled_inputs.csv"
    if not path.exists():
        return {"RAW-AIR", "RAW-WATER"}
    with open(path, encoding="utf-8") as f:
        return {r["component_id"] for r in csv.DictReader(f) if r["treatment"].startswith("on-site")}


ON_SITE_UTILITIES = _on_site_inputs()
GRAPH_DIR = ROOT / "Data" / "master_graph"
OR_NODE_TYPES = {"material_category", "material_family"}

# Shipments from sites in these manufacturing tiers may not fly: ore, concentrates and
# refined metals move by road and sea. Everything else uses the faster of air or sea.
SEA_ONLY_TIERS = {"raw_material_extraction_and_prep", "metals_refining_and_alloy_processing"}


def _read_csv(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------- transport
class TransportGraph:
    def __init__(self, graph_dir: Path = GRAPH_DIR):
        nodes = _read_csv(graph_dir / "nodes.csv")
        self.node_ids = [n["node_id"] for n in nodes]
        self.node_info = {n["node_id"]: n for n in nodes}
        self.index = {nid: i for i, nid in enumerate(self.node_ids)}

        edges = []
        for name in ("edges_core.csv", "edges_hub_air.csv.gz", "edges_hub_sea.csv.gz"):
            edges += _read_csv(graph_dir / name)

        self.mfg_days: dict[str, tuple[float, float, float]] = {}
        self.tier: dict[str, str] = {}
        transport = []
        for e in edges:
            if e["edge_type"] == "manufacturing_time":
                fid = e["source_node"].rsplit("__", 1)[0]
                self.mfg_days[fid] = (float(e["min_days"]), float(e["weight_days"]), float(e["max_days"]))
                self.tier[fid] = e["distance_method"]  # build script stores the tier here
            else:
                transport.append(e)

        self.edges = transport
        self.src = np.array([self.index[e["source_node"]] for e in transport])
        self.dst = np.array([self.index[e["target_node"]] for e in transport])
        self.lo = np.array([float(e["min_days"]) for e in transport])
        self.mid = np.array([float(e["weight_days"]) for e in transport])
        self.hi = np.array([float(e["max_days"]) for e in transport])
        self.edge_type = np.array([e["edge_type"] for e in transport])
        self.mode = np.array([e["mode"] for e in transport])

        self.facilities = sorted({n["entity_id"] for n in nodes if n["entity_category"] == "facility"})
        self.fac_index = {f: i for i, f in enumerate(self.facilities)}
        self._src_idx = np.array([self.index[f"{f}__READY_TO_SHIP"] for f in self.facilities])
        self._dst_idx = np.array([self.index[f"{f}__DELIVERED"] for f in self.facilities])
        self.sea_only = np.array([self.tier.get(f) in SEA_ONLY_TIERS for f in self.facilities])
        self._pred = None

    def matrix(self, weights: np.ndarray, keep: np.ndarray | None = None) -> csr_matrix:
        n = len(self.node_ids)
        mask = np.ones(len(weights), bool) if keep is None else keep
        # tiny epsilon so zero-weight edges are not dropped by the sparse format
        return csr_matrix((weights[mask] + 1e-9, (self.src[mask], self.dst[mask])), shape=(n, n))

    def site_travel_matrix(self, weights: np.ndarray | None = None, keep: np.ndarray | None = None,
                           return_predecessors: bool = False, mode_policy: bool = True) -> np.ndarray:
        """
        T[i, j] = fastest days from site i to site j. With mode_policy, sites in
        SEA_ONLY_TIERS cannot use air legs.
        """
        w = self.mid if weights is None else weights
        keep_all = np.ones(len(w), bool) if keep is None else keep
        res = dijkstra(self.matrix(w, keep_all), directed=True, indices=self._src_idx,
                       return_predecessors=return_predecessors)
        dist, pred = res if return_predecessors else (res, None)
        if mode_policy and self.sea_only.any():
            rows = np.where(self.sea_only)[0]
            res2 = dijkstra(self.matrix(w, keep_all & (self.mode != "air")), directed=True,
                            indices=self._src_idx[rows], return_predecessors=return_predecessors)
            if return_predecessors:
                dist[rows], pred[rows] = res2
            else:
                dist[rows] = res2
        if return_predecessors:
            self._pred = pred
        T = dist[:, self._dst_idx]
        np.fill_diagonal(T, 0.0)  # same site: no transport
        return T

    def sample_weights(self, rng: np.random.Generator) -> np.ndarray:
        return tt.triangular_sample(rng, self.lo, self.mid, self.hi)

    def path(self, src_fac: str, dst_fac: str) -> list[str]:
        """Fastest route under likely weights (calls Dijkstra with predecessors once)."""
        if self._pred is None:
            self.site_travel_matrix(return_predecessors=True)
        row = self._pred[self.fac_index[src_fac]]
        target = self.index[f"{dst_fac}__DELIVERED"]
        out = [target]
        while row[out[-1]] >= 0:
            out.append(row[out[-1]])
        return [self.node_ids[i] for i in reversed(out)]

    def mfg_vector(self, which: int = 1, rng: np.random.Generator | None = None) -> np.ndarray:
        """Manufacturing days per facility (0=min, 1=likely, 2=max, or sampled with rng)."""
        trip = np.array([self.mfg_days.get(f, (0.0, 0.0, 0.0)) for f in self.facilities])
        if rng is not None:
            return tt.triangular_sample(rng, trip[:, 0], trip[:, 1], trip[:, 2])
        return trip[:, which]


# --------------------------------------------------------------------------- BOM
class BomModel:
    def __init__(self, facilities: list[str]):
        rev = json.load(open(IN_DIR / "reviewed_supply_chain_structure.json", encoding="utf-8"))
        self.nodes = {n["id"]: n for n in rev["nodes"]}
        self.inputs: dict[str, list[str]] = defaultdict(list)
        for e in rev["edges"]:
            s, t = e["source_node_id"], e["target_node_id"]
            if s in self.nodes and t in self.nodes and s != t:
                self.inputs[t].append(s)
        self.order = list(nx.topological_sort(nx.DiGraph(
            [(s, t) for t, ss in self.inputs.items() for s in ss])))
        for n in self.nodes:
            if n not in self.order:
                self.order.append(n)

        self.facilities = facilities
        self.fac_index = {f: i for i, f in enumerate(facilities)}
        self.sites = self._component_sites(rev)
        self.unmodelled_leaves: set[str] = set()

    # component id -> sorted list of facility indices
    def _component_sites(self, rev: dict) -> dict[str, list[int]]:
        norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
        by_name: dict[str, set[str]] = defaultdict(set)
        for n in rev["nodes"]:
            for k in ("name", "label"):
                if n.get(k):
                    by_name[norm(n[k])].add(n["id"])
        sites: dict[str, set[int]] = defaultdict(set)
        for f in rev["facilities"]:
            if f["facility_id"] in self.fac_index:
                for cid in f.get("canonical_component_node_ids") or []:
                    sites[cid].add(self.fac_index[f["facility_id"]])
        with open(IN_DIR / "full_supply_chain_facilities.csv", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                fi = self.fac_index.get(row["facility_id"])
                if fi is None:
                    continue
                for part in re.split(r"[;\s]+", row["component_categories"]):
                    if part in self.nodes:
                        sites[part].add(fi)
                for part in row["component_categories"].split(";"):
                    for cid in by_name.get(norm(part), ()):
                        sites[cid].add(fi)
        added = ADD_DIR / "raw_material_sites.csv"
        if added.exists():
            with open(added, encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    fi = self.fac_index.get(row["facility_id"])
                    if fi is not None:
                        for cid in row["canonical_component_node_ids"].split(";"):
                            sites[cid.strip()].add(fi)
        return {c: sorted(s) for c, s in sites.items() if s}

    # ------------------------------------------------------------------ lead time
    def lead_time(self, T: np.ndarray, mfg: np.ndarray, root: str = "0",
                  dead_sites: np.ndarray | None = None) -> dict:
        """
        Earliest ready time (days) of every component at every one of its sites.

        T[i, j]   fastest transport from site i to site j (np.inf if unreachable)
        mfg[i]    manufacturing days at site i
        dead_sites boolean mask of sites knocked out (disruption scenarios)
        Returns dict with `ready` (component -> vector over sites, inf where not made),
        `arrival` (component -> vector of arrival time at every site), and `total`.
        """
        n_sites = len(self.facilities)
        inf = np.full(n_sites, np.inf)
        ready: dict[str, np.ndarray] = {}
        arrival: dict[str, np.ndarray] = {}
        self.unmodelled_leaves = set()

        def arrive(c: str) -> np.ndarray:
            """Earliest time input c can be at each site."""
            if c in arrival:
                return arrival[c]
            if c in self.sites:
                r = ready[c]
                ok = np.isfinite(r)
                a = (r[ok][:, None] + T[ok, :]).min(axis=0) if ok.any() else inf.copy()
            else:  # bridged: its inputs go straight to the consumer
                a = combine(c)
            arrival[c] = a
            return a

        def combine(c: str) -> np.ndarray:
            ins = self.inputs.get(c, [])
            if not ins:
                if c not in self.sites and c not in ON_SITE_UTILITIES:
                    self.unmodelled_leaves.add(c)
                return np.zeros(n_sites)
            vecs = [arrive(i) for i in ins]
            if self.nodes[c].get("node_type") in OR_NODE_TYPES:
                return np.min(vecs, axis=0)
            return np.max(vecs, axis=0)

        for c in self.order:
            if c in self.sites:
                r = inf.copy()
                idx = np.array(self.sites[c])
                r[idx] = combine(c)[idx] + mfg[idx]
                if dead_sites is not None:
                    r[dead_sites] = np.inf
                ready[c] = r

        if root in self.sites:
            total = float(np.min(ready[root]))
        else:
            ins = self.inputs.get(root, [])
            earliest = [float(np.min(ready[i])) if i in ready else float(np.min(arrive(i))) for i in ins]
            total = max(earliest) if earliest else 0.0
        return {"ready": ready, "arrival": arrival, "total": total}

    def critical_path(self, res: dict, T: np.ndarray, mfg: np.ndarray, root: str = "0") -> list[dict]:
        """Trace the chain that sets the total lead time (likely case)."""
        ready = res["ready"]

        def best_input(c: str, site: int | None):
            """Return (input, its arrival at site) that is binding for c."""
            ins = self.inputs.get(c, [])
            if not ins:
                return None
            vals = []
            for i in ins:
                a = res["arrival"].get(i)
                if a is None and i in ready:
                    a = ready[i]
                if a is None:
                    continue
                v = float(np.min(a)) if site is None else float(a[site])
                vals.append((v, i))
            if not vals:
                return None
            pick = min if self.nodes[c].get("node_type") in OR_NODE_TYPES else max
            return pick(vals)

        chain = []
        c, site = root, None
        if root in ready:
            site = int(np.argmin(ready[root]))
        for _ in range(200):
            entry = {"component": c, "name": self.nodes[c]["name"],
                     "site": self.facilities[site] if site is not None else None}
            if site is not None and c in ready:
                entry["ready_day"] = round(float(ready[c][site]), 2)
                entry["mfg_days"] = round(float(mfg[site]), 2)
            chain.append(entry)
            nxt = best_input(c, site)
            if nxt is None:
                break
            _, i = nxt
            # follow bridged (siteless) nodes until a sited component
            while i not in self.sites:
                chain.append({"component": i, "name": self.nodes[i]["name"], "site": None, "bridged": True})
                nb = best_input(i, site)
                if nb is None:
                    i = None
                    break
                i = nb[1]
            if i is None:
                break
            r = ready[i]
            if site is None:
                new_site = int(np.argmin(r))
            else:
                ok = np.isfinite(r)
                cand = np.where(ok)[0]
                new_site = int(cand[np.argmin(r[cand] + T[cand, site])])
                chain[-1]["inbound_transport_days"] = round(float(T[new_site, site]), 2)
            c, site = i, new_site
        return chain

    # ------------------------------------------------------------------ structure
    def sited_links(self) -> set[tuple[str, str]]:
        """(input, consumer) pairs between sited components after bridging siteless nodes."""
        links = set()

        def sited_inputs(c: str, seen=None) -> set[str]:
            seen = seen or set()
            out = set()
            for i in self.inputs.get(c, []):
                if i in seen:
                    continue
                if i in self.sites:
                    out.add(i)
                else:
                    out |= sited_inputs(i, seen | {i})
            return out

        for c in self.nodes:
            if c in self.sites or c == "0":
                for i in sited_inputs(c):
                    links.add((i, c))
        return links

    def site_supply_graph(self) -> nx.DiGraph:
        """
        Directed graph of (component, site) nodes. Edge (i, s') -> (c, s) means site s'
        can supply input i to site s making c. Node attribute `component` for grouping.
        The finished card is a single node ("0", "ASSEMBLY").
        """
        G = nx.DiGraph()
        for c, idx in self.sites.items():
            for s in idx:
                G.add_node((c, self.facilities[s]), component=c)
        for i, c in self.sited_links():
            targets = [(c, self.facilities[s]) for s in self.sites[c]] if c in self.sites else [("0", "ASSEMBLY")]
            for s_in in self.sites[i]:
                for t in targets:
                    G.add_edge((i, self.facilities[s_in]), t)
        return G
