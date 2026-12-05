"""
Build the analysis graph used by facility-kill Monte Carlo.

Two layers:
  1) BOM dependency DAG (~198 root-reachable nodes)
  2) Facility process edges: DELIVERED → READY_TO_SHIP (keep/remove on kill)
"""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from config import KEEP_RELATIONSHIPS, MFG_TIMES_JSON, REVIEWED_JSON, ROOT_NODE_ID

DELIVERED_STATE = "DELIVERED"
# Mfg data uses READY_TO_SHIP; READY_TO_SENT_OUT is the hub/dwell analogue.
READY_STATES = frozenset({"READY_TO_SHIP", "READY_TO_SENT_OUT"})


def atomic_facility_id(provider_id: str) -> str:
    return f"ATOMIC:{provider_id}"


@dataclass(frozen=True)
class ProcessEdge:
    """Facility process link. Kill(facility) removes every edge with that facility_id."""

    edge_id: str
    facility_id: str
    source_node: str
    target_node: str
    source_state: str
    target_state: str
    weight_days: float | None
    is_synthetic: bool = False


@dataclass(frozen=True)
class SupplyOption:
    """Company option that covers a BOM node via one or more facilities."""

    provider_id: str
    provider_name: str
    facility_ids: tuple[str, ...]
    corporate_group: str | None = None


@dataclass
class ScopedGraph:
    root_id: str
    node_ids: list[str]
    edges: list[tuple[str, str]]  # BOM: input -> downstream
    nodes: dict[str, dict[str, Any]]
    options_by_node: dict[str, list[SupplyOption]]
    all_facilities: list[str]
    facility_names: dict[str, str]
    process_edges: list[ProcessEdge]
    process_edges_by_facility: dict[str, list[ProcessEdge]]
    facility_mfg_days: dict[str, float]  # baseline weights only (not altered by kill)
    node_duration_points: dict[str, float]
    metadata: dict[str, Any] = field(default_factory=dict)

    def node_name(self, node_id: str) -> str:
        return str((self.nodes.get(node_id) or {}).get("name") or node_id)

    def facility_name(self, facility_id: str) -> str:
        return self.facility_names.get(facility_id, facility_id)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _split_ids(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [p.strip() for p in re.split(r"[|,;]", raw) if p.strip()]


def _upstream_scope(
    edges: list[dict[str, Any]], root_id: str
) -> tuple[set[str], list[tuple[str, str]]]:
    rev: dict[str, list[str]] = defaultdict(list)
    kept: list[tuple[str, str]] = []
    for edge in edges:
        if edge.get("recommended_relationship") not in KEEP_RELATIONSHIPS:
            continue
        src, tgt = edge["source_node_id"], edge["target_node_id"]
        kept.append((src, tgt))
        rev[tgt].append(src)

    seen = {root_id}
    queue = deque([root_id])
    while queue:
        node = queue.popleft()
        for parent in rev.get(node, []):
            if parent not in seen:
                seen.add(parent)
                queue.append(parent)
    return seen, [(s, t) for s, t in kept if s in seen and t in seen]


def _coverage_sites(rows: list[dict[str, Any]]) -> tuple[str, ...]:
    sites: list[str] = []
    for row in rows:
        sites.extend(_split_ids(row.get("product_class_site_ids")))
        sites.extend(_split_ids(row.get("other_company_site_ids")))
    return tuple(dict.fromkeys(sites))


def _load_process_edges(mfg_times_path: Path, facility_ids: set[str]) -> list[ProcessEdge]:
    if not mfg_times_path.exists():
        return []
    out: list[ProcessEdge] = []
    seen_ids: set[str] = set()
    for edge in load_json(mfg_times_path).get("edges", []):
        fid = str(edge.get("facility_id") or "")
        if fid not in facility_ids:
            continue
        src_state = str(edge.get("source_node_state") or "")
        tgt_state = str(edge.get("target_node_state") or "")
        if src_state != DELIVERED_STATE or tgt_state not in READY_STATES:
            continue
        edge_id = str(edge.get("edge_id") or f"{fid}:{src_state}->{tgt_state}")
        if edge_id in seen_ids:
            continue
        seen_ids.add(edge_id)
        days = edge.get("weight_days")
        out.append(
            ProcessEdge(
                edge_id=edge_id,
                facility_id=fid,
                source_node=str(edge.get("source_node") or f"{fid}__{src_state}"),
                target_node=str(edge.get("target_node") or f"{fid}__{tgt_state}"),
                source_state=src_state,
                target_state=tgt_state,
                weight_days=float(days) if days is not None else None,
            )
        )
    return out


def _synthetic_atomic_edges(atomic_ids: list[str]) -> list[ProcessEdge]:
    """Stand-in process edge so atomic facilities obey the same kill rule."""
    return [
        ProcessEdge(
            edge_id=f"MFG_{fid}",
            facility_id=fid,
            source_node=f"{fid}__{DELIVERED_STATE}",
            target_node=f"{fid}__READY_TO_SHIP",
            source_state=DELIVERED_STATE,
            target_state="READY_TO_SHIP",
            weight_days=None,
            is_synthetic=True,
        )
        for fid in atomic_ids
    ]


def _facility_mfg_days(process_edges: list[ProcessEdge]) -> dict[str, float]:
    by_fac: dict[str, list[float]] = defaultdict(list)
    for edge in process_edges:
        if edge.weight_days is not None:
            by_fac[edge.facility_id].append(float(edge.weight_days))
    return {fid: float(median(vals)) for fid, vals in by_fac.items()}


def _node_durations(
    node_ids: list[str],
    options_by_node: dict[str, list[SupplyOption]],
    facility_mfg_days: dict[str, float],
) -> dict[str, float]:
    out: dict[str, float] = {}
    for nid in node_ids:
        days = [
            facility_mfg_days[fid]
            for opt in options_by_node.get(nid, [])
            for fid in opt.facility_ids
            if fid in facility_mfg_days
        ]
        out[nid] = float(median(days)) if days else 0.0
    return out


def critical_path_lead_time(scoped: ScopedGraph, durations: dict[str, float]) -> float:
    """Baseline longest path to root (reference only; kill does not change weights)."""
    indeg = {nid: 0 for nid in scoped.node_ids}
    succ: dict[str, list[str]] = defaultdict(list)
    for src, tgt in scoped.edges:
        succ[src].append(tgt)
        indeg[tgt] += 1

    ready = deque([n for n, d in indeg.items() if d == 0])
    order: list[str] = []
    while ready:
        u = ready.popleft()
        order.append(u)
        for v in succ[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                ready.append(v)

    if len(order) != len(scoped.node_ids):
        finish = {n: float(durations.get(n, 0.0)) for n in scoped.node_ids}
        for _ in range(len(scoped.node_ids)):
            changed = False
            for src, tgt in scoped.edges:
                cand = finish[src] + float(durations.get(tgt, 0.0))
                if cand > finish[tgt]:
                    finish[tgt] = cand
                    changed = True
            if not changed:
                break
        return float(finish.get(scoped.root_id, 0.0))

    arrival = {n: 0.0 for n in scoped.node_ids}
    finish: dict[str, float] = {}
    for u in order:
        finish[u] = arrival[u] + float(durations.get(u, 0.0))
        for v in succ[u]:
            arrival[v] = max(arrival[v], finish[u])
    return float(finish.get(scoped.root_id, 0.0))


def build_scoped_graph(
    reviewed_path: Path = REVIEWED_JSON,
    mfg_times_path: Path = MFG_TIMES_JSON,
    root_id: str = ROOT_NODE_ID,
) -> ScopedGraph:
    data = load_json(reviewed_path)
    node_set, bom_edges = _upstream_scope(data["edges"], root_id)
    nodes = {n["id"]: n for n in data["nodes"] if n["id"] in node_set}

    coverage: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in data.get("vendor_site_coverage", []):
        if row.get("node_id") in node_set:
            coverage[(row["node_id"], row.get("provider_name", ""))].append(row)

    facility_names = {
        str(fac["facility_id"]): str(fac.get("facility_name") or fac["facility_id"])
        for fac in data.get("facilities", [])
        if fac.get("facility_id")
    }

    options_by_node: dict[str, list[SupplyOption]] = {}
    all_facilities: set[str] = set()
    for nid, node in nodes.items():
        opts: list[SupplyOption] = []
        for cand in node.get("vendor_candidates") or []:
            pid = str(cand.get("provider_id") or cand.get("provider_name"))
            pname = str(cand.get("provider_name") or pid)
            sites = _coverage_sites(coverage.get((nid, pname), []))
            facility_ids = sites if sites else (atomic_facility_id(pid),)
            if not sites:
                facility_names.setdefault(facility_ids[0], f"{pname} (atomic)")
            opts.append(
                SupplyOption(
                    provider_id=pid,
                    provider_name=pname,
                    facility_ids=facility_ids,
                    corporate_group=cand.get("corporate_group") or None,
                )
            )
            all_facilities.update(facility_ids)
        options_by_node[nid] = opts

    real_ids = {f for f in all_facilities if not f.startswith("ATOMIC:")}
    atomic_ids = sorted(f for f in all_facilities if f.startswith("ATOMIC:"))
    process_edges = _load_process_edges(mfg_times_path, real_ids)
    process_edges.extend(_synthetic_atomic_edges(atomic_ids))

    by_fac: dict[str, list[ProcessEdge]] = defaultdict(list)
    for edge in process_edges:
        by_fac[edge.facility_id].append(edge)

    missing = sorted(all_facilities - set(by_fac))
    if missing:
        raise RuntimeError(f"Facilities without process edges: {missing[:5]}...")

    facility_mfg_days = _facility_mfg_days(process_edges)
    node_ids = sorted(node_set, key=lambda x: (x != root_id, x))
    durations = _node_durations(node_ids, options_by_node, facility_mfg_days)

    scoped = ScopedGraph(
        root_id=root_id,
        node_ids=node_ids,
        edges=bom_edges,
        nodes=nodes,
        options_by_node=options_by_node,
        all_facilities=sorted(all_facilities),
        facility_names=facility_names,
        process_edges=process_edges,
        process_edges_by_facility=dict(by_fac),
        facility_mfg_days=facility_mfg_days,
        node_duration_points=durations,
        metadata={
            "reviewed_path": str(reviewed_path),
            "mfg_times_path": str(mfg_times_path),
            "shock_unit": "facility",
            "kill_semantics": "remove DELIVERED→READY_* process edges; no weight alter",
            "n_nodes": len(node_set),
            "n_bom_edges": len(bom_edges),
            "n_process_edges": len(process_edges),
            "n_real_process_edges": sum(not e.is_synthetic for e in process_edges),
            "n_synthetic_process_edges": sum(e.is_synthetic for e in process_edges),
            "n_facilities": len(all_facilities),
            "n_real_facilities": len(real_ids),
            "n_atomic_facilities": len(atomic_ids),
            "n_nodes_with_options": sum(1 for o in options_by_node.values() if o),
            "n_nodes_without_options": sum(1 for o in options_by_node.values() if not o),
            "selected_scope": (data.get("metadata") or {}).get("selected_scope"),
            "readiness": (data.get("metadata") or {}).get("readiness"),
        },
    )
    scoped.metadata["baseline_lead_time_days"] = critical_path_lead_time(
        scoped, scoped.node_duration_points
    )
    return scoped


def inventory_summary(scoped: ScopedGraph) -> dict[str, Any]:
    single = multi = 0
    for opts in scoped.options_by_node.values():
        if not opts:
            continue
        n_fac = len({fid for opt in opts for fid in opt.facility_ids})
        single += n_fac == 1
        multi += n_fac > 1
    return {
        **scoped.metadata,
        "single_facility_nodes": single,
        "multi_facility_nodes": multi,
        "facilities_with_mfg_duration": len(scoped.facility_mfg_days),
        "nodes_with_positive_duration": sum(
            v > 0 for v in scoped.node_duration_points.values()
        ),
    }
