import re
import matplotlib.pyplot as plt
import networkx as nx


def _norm_key(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text).strip().lower())


def _node_id(node: dict) -> str:
    for k in ("node_id", "id", "entity_id", "name", "key", "label"):
        if k in node and node[k] is not None:
            return str(node[k])
    raise KeyError(f"Could not find node identifier in {list(node.keys())}")


def _edge_endpoints(edge: dict) -> tuple[str, str]:
    for u_key, v_key in (
        ("source_node", "target_node"),
        ("source", "target"),
        ("from", "to"),
        ("parent", "child"),
    ):
        if u_key in edge and v_key in edge:
            return str(edge[u_key]), str(edge[v_key])
    raise KeyError(f"Could not find edge endpoints in {list(edge.keys())}")


def _format_node_label(node_attrs: dict, fallback: str) -> str:
    base = (
        node_attrs.get("entity_name")
        or node_attrs.get("name")
        or node_attrs.get("label")
        or fallback
    )
    state = node_attrs.get("state")
    if state:
        return f"{base}\n[{state}]"
    return str(base)


def build_supply_graph(data: dict, preserve_weights: bool = True) -> nx.MultiDiGraph:
    """
    Builds a MultiDiGraph preserving every individual directed flow/transition,
    node state metadata, and optional temporal weights (weight_days / weight_hours).
    """
    G = nx.MultiDiGraph()

    for node in data.get("nodes", []):
        nid = _node_id(node)
        attrs = {k: v for k, v in node.items() if k not in ("node_id", "id", "key")}
        attrs["label"] = _format_node_label(attrs, nid)
        G.add_node(nid, **attrs)

    excluded_edge_keys = {"source_node", "target_node", "source", "target", "from", "to", "parent", "child"}
    if not preserve_weights:
        excluded_edge_keys.update({"weight", "weight_days", "weight_hours"})

    for edge in data.get("edges", []):
        u, v = _edge_endpoints(edge)
        attrs = {k: val for k, val in edge.items() if k not in excluded_edge_keys}

        nested_attrs = edge.get("attributes")
        if isinstance(nested_attrs, dict):
            for nk, nv in nested_attrs.items():
                attrs.setdefault(nk, nv)

        if preserve_weights:
            w_days = edge.get("weight_days")
            attrs["traversal_days"] = float(w_days) if w_days is not None else 0.0

        G.add_edge(u, v, **attrs)

    return G


def find_root_node(G: nx.MultiDiGraph, data: dict) -> str:
    meta = data.get("metadata", {})
    if isinstance(meta, dict):
        for k in ("root", "root_id", "product", "name"):
            if k in meta and str(meta[k]) in G:
                return str(meta[k])

    for candidate in ("PUBLIC_SITE:6c6083f949bf__DELIVERED", "VENDOR:msi", "0"):
        if candidate in G:
            return candidate

    oem_nodes = [
        n for n, d in G.nodes(data=True)
        if d.get("min_bom_layer") == 0 or (G.out_degree(n) == 0 and G.in_degree(n) > 0)
    ]
    if oem_nodes:
        return max(oem_nodes, key=lambda n: G.in_degree(n))

    roots = [n for n, deg in G.in_degree() if deg == 0]
    return roots[0] if roots else next(iter(G.nodes))


def _compute_unweighted_pagerank(
    G: nx.MultiDiGraph, alpha: float = 0.85, max_iter: int = 100, tol: float = 1e-6
) -> dict[str, float]:
    nodes = list(G.nodes())
    n = len(nodes)
    if n == 0 or G.number_of_edges() == 0:
        return {}

    rank = {node: 1.0 / n for node in nodes}
    out_deg = {u: G.out_degree(u) for u in nodes}

    for _ in range(max_iter):
        dangling_sum = alpha * sum(rank[u] for u in nodes if out_deg[u] == 0)
        new_rank = {node: (1.0 - alpha + dangling_sum) / n for node in nodes}

        for u in nodes:
            deg = out_deg[u]
            if deg > 0:
                share = alpha * rank[u] / deg
                for _, v in G.out_edges(u):
                    new_rank[v] += share

        if sum(abs(new_rank[node] - rank[node]) for node in nodes) < tol:
            return new_rank
        rank = new_rank

    return rank


def compute_key_betweenness_centrality(
    vendor_data: dict,
    bom_data: dict,
    top_k: int = 10,
) -> dict:
    """
    Computes normalized directed betweenness centrality across:
      1. Vendor-to-vendor network (`merged_vendor_supply_chain_network.json`) -> key choke-point vendors.
      2. BOM assembly hierarchy (`gpu_component_bom_hierarchy.json`) -> key structural components.
      3. Component-to-component flow graph implied by vendor shipments -> key process/material flows.
    """
    G_vendor = nx.DiGraph()
    for n in vendor_data.get("nodes", []):
        G_vendor.add_node(str(n["id"]), **n)
    for e in vendor_data.get("edges", []):
        G_vendor.add_edge(str(e["source"]), str(e["target"]))

    vendor_bc = nx.betweenness_centrality(G_vendor, normalized=True)
    top_vendors = [
        {
            "vendor_id": vid,
            "name": G_vendor.nodes[vid].get("name", vid),
            "betweenness": round(score, 6),
            "in_degree": G_vendor.in_degree(vid),
            "out_degree": G_vendor.out_degree(vid),
        }
        for vid, score in sorted(vendor_bc.items(), key=lambda x: x[1], reverse=True)[:top_k]
    ]

    G_bom = nx.DiGraph()
    for n in bom_data.get("nodes", []):
        G_bom.add_node(str(n["id"]), **n)
    for e in bom_data.get("edges", []):
        G_bom.add_edge(str(e["source"]), str(e["target"]))

    bom_bc = nx.betweenness_centrality(G_bom, normalized=True)
    top_bom_components = [
        {
            "component_id": cid,
            "name": G_bom.nodes[cid].get("name", cid),
            "bom_layer": G_bom.nodes[cid].get("bom_layer"),
            "betweenness": round(score, 6),
            "in_degree": G_bom.in_degree(cid),
            "out_degree": G_bom.out_degree(cid),
        }
        for cid, score in sorted(bom_bc.items(), key=lambda x: x[1], reverse=True)[:top_k]
    ]

    G_comp_flow = nx.DiGraph()
    for e in vendor_data.get("edges", []):
        sc = e.get("shipped_component_id")
        cc = e.get("consuming_component_id")
        if sc and cc and sc != cc:
            sc_str, cc_str = str(sc), str(cc)
            G_comp_flow.add_edge(sc_str, cc_str)
            G_comp_flow.nodes[sc_str]["name"] = e.get("shipped_component_name", sc_str)
            G_comp_flow.nodes[cc_str]["name"] = e.get("consuming_component_name", cc_str)

    flow_bc = nx.betweenness_centrality(G_comp_flow, normalized=True)
    top_flow_components = [
        {
            "component_id": cid,
            "name": G_comp_flow.nodes[cid].get("name", cid),
            "betweenness": round(score, 6),
            "in_degree": G_comp_flow.in_degree(cid),
            "out_degree": G_comp_flow.out_degree(cid),
        }
        for cid, score in sorted(flow_bc.items(), key=lambda x: x[1], reverse=True)[:top_k]
    ]

    return {
        "top_vendors": top_vendors,
        "top_bom_components": top_bom_components,
        "top_flow_components": top_flow_components,
    }


def compute_supply_min_cut(
    G: nx.MultiDiGraph | nx.DiGraph,
    source_node: str,
    target_node: str,
    cut_type: str = "node",
    capacity_attr: str | None = None,
) -> dict:
    """
    Computes a minimum s-t cut (node cut or edge cut) between `source_node` and `target_node`
    to identify the smallest set of intermediate facilities/vendors/hubs or transit corridors
    whose removal completely severs supply from source to target.

    Args:
        G: Directed supply graph (MultiDiGraph or DiGraph).
        source_node: Upstream supplier/source node ID.
        target_node: Downstream consumer/OEM node ID.
        cut_type: 'node' for minimum vertex cut (`nx.minimum_node_cut`) or 'edge' for
                  minimum edge cut (`nx.minimum_edge_cut` / `nx.minimum_cut` when weighted).
        capacity_attr: Optional edge attribute for capacitated edge min-cut (e.g., 'capacity' or 'weight_days').
    """
    if source_node not in G:
        raise ValueError(f"Source node '{source_node}' not found in graph.")
    if target_node not in G:
        raise ValueError(f"Target node '{target_node}' not found in graph.")
    if source_node == target_node:
        raise ValueError("Source and target nodes must be distinct.")

    simple_G = nx.DiGraph()
    for u, v, d in G.edges(data=True):
        if u == v:
            continue
        cap = float(d.get(capacity_attr, 1.0)) if capacity_attr else 1.0
        if simple_G.has_edge(u, v):
            simple_G[u][v]["capacity"] += cap
        else:
            simple_G.add_edge(u, v, capacity=cap)

    if not nx.has_path(simple_G, source_node, target_node):
        return {
            "source": source_node,
            "source_name": G.nodes[source_node].get("entity_name") or G.nodes[source_node].get("name", source_node),
            "target": target_node,
            "target_name": G.nodes[target_node].get("entity_name") or G.nodes[target_node].get("name", target_node),
            "cut_type": cut_type,
            "reachable": False,
            "cut_size": 0,
            "cut_items": [],
        }

    # Restrict to the subgraph of nodes on directed s-t paths for fast exact min-cut
    ancestors_of_t = nx.ancestors(simple_G, target_node) | {target_node}
    descendants_of_s = nx.descendants(simple_G, source_node) | {source_node}
    relevant_nodes = ancestors_of_t & descendants_of_s
    sub_G = simple_G.subgraph(relevant_nodes).copy()

    if cut_type == "node":
        if sub_G.has_edge(source_node, target_node):
            # A direct edge s -> t cannot be broken by removing intermediate vertices alone
            sub_G.remove_edge(source_node, target_node)
            direct_edge_present = True
        else:
            direct_edge_present = False

        if not nx.has_path(sub_G, source_node, target_node):
            cut_nodes = []
        else:
            cut_nodes = sorted(nx.minimum_node_cut(sub_G, source_node, target_node))

        formatted_items = [
            {
                "node_id": nid,
                "name": G.nodes[nid].get("entity_name") or G.nodes[nid].get("name", nid),
                "state": G.nodes[nid].get("state"),
                "category": G.nodes[nid].get("entity_category") or G.nodes[nid].get("node_type"),
            }
            for nid in cut_nodes
        ]
        return {
            "source": source_node,
            "source_name": G.nodes[source_node].get("entity_name") or G.nodes[source_node].get("name", source_node),
            "target": target_node,
            "target_name": G.nodes[target_node].get("entity_name") or G.nodes[target_node].get("name", target_node),
            "cut_type": "node",
            "reachable": True,
            "direct_edge_bypassed": direct_edge_present,
            "cut_size": len(formatted_items),
            "cut_items": formatted_items,
        }

    if cut_type == "edge":
        if capacity_attr:
            cut_value, (reachable_part, non_reachable_part) = nx.minimum_cut(
                sub_G, source_node, target_node, capacity="capacity"
            )
            cut_edges = [
                (u, v)
                for u in reachable_part
                for v in sub_G.successors(u)
                if v in non_reachable_part
            ]
        else:
            cut_edges = sorted(nx.minimum_edge_cut(sub_G, source_node, target_node))
            cut_value = len(cut_edges)

        formatted_edges = [
            {
                "source_id": u,
                "source_name": G.nodes[u].get("entity_name") or G.nodes[u].get("name", u),
                "target_id": v,
                "target_name": G.nodes[v].get("entity_name") or G.nodes[v].get("name", v),
                "capacity": round(sub_G[u][v]["capacity"], 2),
            }
            for u, v in cut_edges
        ]
        return {
            "source": source_node,
            "source_name": G.nodes[source_node].get("entity_name") or G.nodes[source_node].get("name", source_node),
            "target": target_node,
            "target_name": G.nodes[target_node].get("entity_name") or G.nodes[target_node].get("name", target_node),
            "cut_type": "edge",
            "reachable": True,
            "cut_value": round(float(cut_value), 2),
            "cut_size": len(formatted_edges),
            "cut_items": formatted_edges,
        }

    raise ValueError(f"Unsupported cut_type '{cut_type}'. Use 'node' or 'edge'.")


def analyze_graph(
    G: nx.MultiDiGraph,
    root: str,
    compute_betweenness: bool = True,
) -> dict:
    raw_sources = [n for n, deg in G.in_degree() if deg == 0]
    terminal_sinks = [n for n, deg in G.out_degree() if deg == 0]

    in_deg_sorted = sorted(G.in_degree(), key=lambda x: x[1], reverse=True)
    out_deg_sorted = sorted(G.out_degree(), key=lambda x: x[1], reverse=True)

    category_counts: dict[str, int] = {}
    state_counts: dict[str, int] = {}
    for _, d in G.nodes(data=True):
        cat = d.get("entity_category") or d.get("node_type") or "unspecified"
        category_counts[cat] = category_counts.get(cat, 0) + 1
        st = d.get("state")
        if st:
            state_counts[st] = state_counts.get(st, 0) + 1

    edge_type_counts: dict[str, int] = {}
    edge_type_days: dict[str, list[float]] = {}
    for _, _, d in G.edges(data=True):
        et = d.get("edge_type") or d.get("relationship") or "unspecified"
        edge_type_counts[et] = edge_type_counts.get(et, 0) + 1
        if d.get("weight_days") is not None:
            edge_type_days.setdefault(et, []).append(float(d["weight_days"]))

    avg_days_by_edge_type = {
        et: round(sum(vals) / len(vals), 2) for et, vals in edge_type_days.items() if vals
    }

    pagerank = _compute_unweighted_pagerank(G)
    top_pagerank = sorted(pagerank.items(), key=lambda x: x[1], reverse=True)[:10]

    simple_view = nx.DiGraph(G)
    if compute_betweenness:
        betweenness = nx.betweenness_centrality(simple_view, normalized=True)
        top_bottlenecks = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:10]
    else:
        top_bottlenecks = []

    is_dag = nx.is_directed_acyclic_graph(simple_view)
    cycles = []
    if not is_dag:
        for idx, cycle in enumerate(nx.simple_cycles(simple_view)):
            cycles.append(cycle)
            if idx >= 4:
                break

    return {
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "is_dag": is_dag,
        "entity_categories": category_counts,
        "node_states": state_counts,
        "edge_types": edge_type_counts,
        "avg_weight_days_by_edge_type": avg_days_by_edge_type,
        "raw_materials": terminal_sinks,
        "sample_cycles": cycles,
        "upstream_sources": raw_sources,
        "downstream_sinks": terminal_sinks,
        "top_consumers_by_in_degree": in_deg_sorted[:10],
        "top_suppliers_by_out_degree": out_deg_sorted[:10],
        "top_pagerank_nodes": top_pagerank,
        "top_bottleneck_nodes": top_bottlenecks,
    }


def compute_shortest_lead_time_path(
    G: nx.MultiDiGraph, source_node: str, target_node: str
) -> tuple[float, list[str]]:
    if source_node not in G:
        raise ValueError(f"Source node '{source_node}' not found in graph.")
    if target_node not in G:
        raise ValueError(f"Target node '{target_node}' not found in graph.")

    weighted_simple = nx.DiGraph()
    for u, v, d in G.edges(data=True):
        cost = float(d.get("traversal_days", d.get("weight_days") or 0.0))
        if not weighted_simple.has_edge(u, v) or cost < weighted_simple[u][v]["traversal_days"]:
            weighted_simple.add_edge(u, v, traversal_days=cost)

    path = nx.dijkstra_path(weighted_simple, source_node, target_node, weight="traversal_days")
    total_days = nx.dijkstra_path_length(weighted_simple, source_node, target_node, weight="traversal_days")
    return float(total_days), path


def compute_gpu_critical_path_lead_time(
    G: nx.MultiDiGraph,
    bom_data: dict,
    vendor_data: dict | None = None,
    final_assembly_facility_id: str = "PUBLIC_SITE:6c6083f949bf",
    root_bom_id: str = "0",
) -> dict:
    """
    Bottom-up dynamic programming over the BOM DAG:
      1. Bridges BOM component IDs, names, and explicit aliases (including TSMC logic dies)
         to physical facilities.
      2. Takes MIN total lead time across all facilities producing each component.
      3. Takes MAX (bottleneck) across all required parallel child components at each BOM tier.
    """
    bom_nodes = {str(n["id"]): n for n in bom_data.get("nodes", [])}
    children_map: dict[str, list[str]] = {nid: [] for nid in bom_nodes}
    for edge in bom_data.get("edges", []):
        parent = str(edge["target"])
        child = str(edge["source"])
        children_map.setdefault(parent, []).append(child)

    key_to_bom_ids: dict[str, set[str]] = {}
    for nid, n in bom_nodes.items():
        for raw_k in (nid, n.get("id"), n.get("name"), n.get("label")):
            nk = _norm_key(raw_k)
            if nk:
                key_to_bom_ids.setdefault(nk, set()).add(nid)

    BOM_ALIASES = {
        "1.2.1": [
            "gpu logic die",
            "logic die",
            "foundry wafer",
            "gpu die",
            "semiconductor wafer",
            "silicon die",
        ],
        "LD:process_specific_fab_materials": [
            "process-specific fabrication materials",
            "fab materials",
        ],
    }
    for bom_id, aliases in BOM_ALIASES.items():
        if bom_id in bom_nodes:
            for alias in aliases:
                key_to_bom_ids.setdefault(_norm_key(alias), set()).add(bom_id)

    company_to_facs: dict[str, set[str]] = {}
    all_facilities: set[str] = set()
    facility_mfg_days: dict[str, float] = {}
    bom_to_facilities: dict[str, set[str]] = {nid: set() for nid in bom_nodes}

    def _link_key_to_facility(raw_str: str | None, ent_id: str) -> None:
        if not raw_str:
            return
        for token in str(raw_str).split("|"):
            nk = _norm_key(token)
            if not nk:
                continue
            for matched_bom_id in key_to_bom_ids.get(nk, ()):
                bom_to_facilities[matched_bom_id].add(ent_id)

    for nid, d in G.nodes(data=True):
        if d.get("entity_category") == "facility" and d.get("state") == "DELIVERED":
            ent_id = str(d.get("entity_id"))
            all_facilities.add(ent_id)
            comp_group = _norm_key(d.get("company"))
            if comp_group:
                company_to_facs.setdefault(comp_group, set()).add(ent_id)
            _link_key_to_facility(d.get("component_categories"), ent_id)

    for u, v, d in G.edges(data=True):
        et = d.get("edge_type")
        src_ent = u.split("__")[0]
        dst_ent = v.split("__")[0]

        if et == "manufacturing_time":
            facility_mfg_days[src_ent] = float(d.get("weight_days") or 0.0)
            _link_key_to_facility(d.get("manufactured_products"), src_ent)

        if src_ent in all_facilities:
            _link_key_to_facility(d.get("shipped_component_id"), src_ent)
            _link_key_to_facility(d.get("shipped_component_name"), src_ent)

        if dst_ent in all_facilities:
            _link_key_to_facility(d.get("consuming_component_id"), dst_ent)
            _link_key_to_facility(d.get("consuming_component_name"), dst_ent)

    if vendor_data:
        for vnode in vendor_data.get("nodes", []):
            v_facs: set[str] = set()
            for pid in vnode.get("source_provider_ids", []):
                if pid in all_facilities:
                    v_facs.add(pid)
            for grp_key in (_norm_key(vnode.get("corporate_group")), _norm_key(vnode.get("name"))):
                if grp_key in company_to_facs:
                    v_facs.update(company_to_facs[grp_key])

            if not v_facs:
                continue

            for sc in vnode.get("supplied_components", []):
                for comp_ref in (sc.get("component_id"), sc.get("component_name")):
                    nk = _norm_key(comp_ref)
                    for matched_bom_id in key_to_bom_ids.get(nk, ()):
                        bom_to_facilities[matched_bom_id].update(v_facs)

        for vedge in vendor_data.get("edges", []):
            src_name = _norm_key(vedge.get("source_name"))
            v_facs = company_to_facs.get(src_name, set())
            if v_facs:
                for comp_ref in (vedge.get("shipped_component_id"), vedge.get("shipped_component_name")):
                    nk = _norm_key(comp_ref)
                    for matched_bom_id in key_to_bom_ids.get(nk, ()):
                        bom_to_facilities[matched_bom_id].update(v_facs)

    if "1.2.1" in bom_to_facilities:
        for tsmc_fac in company_to_facs.get("tsmc", set()):
            bom_to_facilities["1.2.1"].add(tsmc_fac)

    weighted_simple = nx.DiGraph()
    for u, v, d in G.edges(data=True):
        cost = float(d.get("traversal_days", d.get("weight_days") or 0.0))
        if not weighted_simple.has_edge(u, v) or cost < weighted_simple[u][v]["traversal_days"]:
            weighted_simple.add_edge(u, v, traversal_days=cost)

    dist_cache: dict[str, dict[str, float]] = {}

    def min_logistics_days(src_ent: str, dst_ent: str) -> float | None:
        if src_ent == dst_ent:
            return 0.0
        src_ship = f"{src_ent}__READY_TO_SHIP"
        dst_deliv = f"{dst_ent}__DELIVERED"
        if src_ship not in weighted_simple or dst_deliv not in weighted_simple:
            return None
        if src_ship not in dist_cache:
            dist_cache[src_ship] = nx.single_source_dijkstra_path_length(
                weighted_simple, src_ship, weight="traversal_days"
            )
        return dist_cache[src_ship].get(dst_deliv)

    memo: dict[tuple[str, str], dict] = {}

    def solve(bom_id: str, target_ent: str, active_stack: frozenset[str]) -> dict:
        state_key = (bom_id, target_ent)
        if state_key in memo:
            return memo[state_key]

        comp_name = bom_nodes[bom_id]["name"]
        children = [c for c in children_map.get(bom_id, []) if c not in active_stack]
        next_stack = active_stack | {bom_id}

        resolved_children = []
        unresolved_children = []

        for cid in children:
            c_name = bom_nodes[cid]["name"]
            candidates = sorted(bom_to_facilities.get(cid, set()))

            best_option = None
            for fac in candidates:
                transit_days = min_logistics_days(fac, target_ent)
                if transit_days is None:
                    continue

                upstream_tree = solve(cid, fac, next_stack)
                total_arrival_days = upstream_tree["days"] + transit_days

                if best_option is None or total_arrival_days < best_option["days"]:
                    best_option = {
                        "bom_id": cid,
                        "name": c_name,
                        "supplier_facility_id": fac,
                        "supplier_name": G.nodes.get(f"{fac}__DELIVERED", {}).get("entity_name", fac),
                        "upstream_and_mfg_days": round(upstream_tree["days"], 2),
                        "logistics_transit_days": round(transit_days, 2),
                        "days": round(total_arrival_days, 2),
                        "sub_tree": upstream_tree,
                    }

            if best_option is None and children_map.get(cid):
                passthrough_tree = solve(cid, target_ent, next_stack)
                if passthrough_tree["all_resolved_inputs"] or passthrough_tree["days"] > 0:
                    best_option = {
                        "bom_id": cid,
                        "name": f"{c_name} (pass-through assembly)",
                        "supplier_facility_id": target_ent,
                        "supplier_name": G.nodes.get(f"{target_ent}__DELIVERED", {}).get("entity_name", target_ent),
                        "upstream_and_mfg_days": round(passthrough_tree["max_input_arrival_days"], 2),
                        "logistics_transit_days": 0.0,
                        "days": round(passthrough_tree["max_input_arrival_days"], 2),
                        "sub_tree": passthrough_tree,
                    }

            if best_option is not None:
                resolved_children.append(best_option)
            else:
                unresolved_children.append({"bom_id": cid, "name": c_name})

        bottleneck = max(resolved_children, key=lambda x: x["days"], default=None)
        max_input_days = bottleneck["days"] if bottleneck else 0.0
        own_mfg = facility_mfg_days.get(target_ent, 0.0)
        total_days = round(max_input_days + own_mfg, 2)

        result = {
            "bom_id": bom_id,
            "name": comp_name,
            "facility_id": target_ent,
            "facility_name": G.nodes.get(f"{target_ent}__DELIVERED", {}).get("entity_name", target_ent),
            "own_manufacturing_days": round(own_mfg, 2),
            "max_input_arrival_days": round(max_input_days, 2),
            "days": total_days,
            "bottleneck_input": bottleneck,
            "all_resolved_inputs": sorted(resolved_children, key=lambda x: x["days"], reverse=True),
            "unresolved_inputs": unresolved_children,
        }
        memo[state_key] = result
        return result

    return solve(root_bom_id, final_assembly_facility_id, frozenset())


def extract_ego_supply_subgraph(
    G: nx.MultiDiGraph,
    center_node: str,
    upstream_hops: int = 2,
    downstream_hops: int = 2,
    max_nodes: int = 40,
) -> nx.MultiDiGraph:
    if center_node not in G:
        raise ValueError(f"Node '{center_node}' not found in graph.")

    up_nodes = nx.single_source_shortest_path_length(G.reverse(copy=False), center_node, cutoff=upstream_hops)
    down_nodes = nx.single_source_shortest_path_length(G, center_node, cutoff=downstream_hops)

    candidate_nodes = set(up_nodes.keys()) | set(down_nodes.keys())
    if len(candidate_nodes) > max_nodes:
        hop_dist = {
            n: min(up_nodes.get(n, 999), down_nodes.get(n, 999))
            for n in candidate_nodes
        }
        ranked = sorted(
            candidate_nodes,
            key=lambda n: (
                n != center_node,
                hop_dist[n],
                -(G.in_degree(n) + G.out_degree(n)),
            ),
        )
        candidate_nodes = set(ranked[:max_nodes])

    return G.subgraph(candidate_nodes).copy()


def _assign_visual_layers(G: nx.MultiDiGraph) -> dict[str, int]:
    bom_layers = {
        n: d["min_bom_layer"]
        for n, d in G.nodes(data=True)
        if d.get("min_bom_layer") is not None
    }
    if bom_layers:
        max_layer = max(bom_layers.values(), default=0)
        return {
            n: max_layer - (d["min_bom_layer"] if d.get("min_bom_layer") is not None else 0)
            for n, d in G.nodes(data=True)
        }

    simple_view = nx.DiGraph(G)
    if nx.is_directed_acyclic_graph(simple_view):
        layers = {}
        for node in nx.topological_sort(simple_view):
            preds = list(simple_view.predecessors(node))
            layers[node] = 0 if not preds else max(layers[p] for p in preds) + 1
        return layers

    cond = nx.condensation(simple_view)
    scc_layers = {}
    for scc_id in nx.topological_sort(cond):
        preds = list(cond.predecessors(scc_id))
        scc_layers[scc_id] = 0 if not preds else max(scc_layers[p] for p in preds) + 1

    layers = {}
    for scc_id, members in cond.nodes(data="members"):
        for node in members:
            layers[node] = scc_layers[scc_id]
    return layers


def plot_left_to_right(
    G: nx.MultiDiGraph,
    title: str = "Supply Chain State-Transition Network",
    highlight_node: str | None = None,
    save_path: str | None = None,
) -> None:
    if G.number_of_nodes() == 0:
        print("Graph is empty; nothing to plot.")
        return

    layers = _assign_visual_layers(G)
    for node in G.nodes:
        G.nodes[node]["layer"] = layers.get(node, 0)

    pos = nx.multipartite_layout(G, subset_key="layer", align="vertical")

    labels = {
        n: _format_node_label(G.nodes[n], str(n))
        for n in G.nodes
    }

    node_size = 1350
    node_colors = []
    for n in G.nodes:
        cat = G.nodes[n].get("entity_category")
        if highlight_node and n == highlight_node:
            node_colors.append("#ff7f0e")
        elif cat in ("hub", "commercial_airport"):
            node_colors.append("#bebada")
        elif cat == "port":
            node_colors.append("#8dd3c7")
        elif G.in_degree(n) == 0:
            node_colors.append("#b3de69")
        elif G.out_degree(n) == 0:
            node_colors.append("#fb8072")
        else:
            node_colors.append("#80b1d3")

    plt.figure(figsize=(18, 11))

    pair_counts: dict[tuple[str, str], int] = {}
    edge_labels: dict[tuple[str, str], str] = {}

    for u, v, _, data in G.edges(keys=True, data=True):
        idx = pair_counts.get((u, v), 0)
        pair_counts[(u, v)] = idx + 1

        step = (idx // 2) + 1
        rad = 0.08 * step if idx % 2 == 0 else -0.08 * step

        w_days = data.get("weight_days")
        edge_color = "#d95f02" if w_days is not None else "#555555"
        if w_days is not None and (u, v) not in edge_labels:
            edge_labels[(u, v)] = f"{w_days:g}d"

        nx.draw_networkx_edges(
            G,
            pos,
            edgelist=[(u, v)],
            node_size=node_size,
            alpha=0.55,
            width=1.5 if w_days is not None else 1.1,
            arrows=True,
            arrowstyle="-|>",
            arrowsize=15,
            edge_color=edge_color,
            connectionstyle=f"arc3,rad={rad}",
        )

    nx.draw_networkx_nodes(
        G,
        pos,
        node_color=node_colors,
        node_size=node_size,
        edgecolors="#222222",
        linewidths=0.9,
    )
    nx.draw_networkx_labels(
        G,
        pos,
        labels=labels,
        font_size=7.0,
        font_weight="bold",
    )
    if edge_labels:
        nx.draw_networkx_edge_labels(
            G,
            pos,
            edge_labels=edge_labels,
            font_size=6.5,
            font_color="#b2182b",
            label_pos=0.5,
        )

    plt.title(title, fontsize=12)
    plt.axis("off")
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=200)
    plt.show()
