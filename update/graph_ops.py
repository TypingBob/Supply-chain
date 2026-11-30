import matplotlib.pyplot as plt
import networkx as nx


def _node_id(node: dict) -> str:
    for k in ("id", "name", "key", "label"):
        if k in node and node[k] is not None:
            return str(node[k])
    raise KeyError(f"Could not find node identifier in {list(node.keys())}")


def _edge_endpoints(edge: dict) -> tuple[str, str]:
    for u_key, v_key in (("source", "target"), ("from", "to"), ("parent", "child")):
        if u_key in edge and v_key in edge:
            return str(edge[u_key]), str(edge[v_key])
    raise KeyError(f"Could not find edge endpoints in {list(edge.keys())}")


def build_supply_graph(data: dict) -> nx.MultiDiGraph:
    """
    Builds an unweighted MultiDiGraph preserving every individual directed
    material/component flow and every cycle exactly as defined in the source data.
    """
    G = nx.MultiDiGraph()

    for node in data.get("nodes", []):
        nid = _node_id(node)
        attrs = {k: v for k, v in node.items() if k not in ("id", "key")}
        attrs.setdefault("label", node.get("name") or nid)
        G.add_node(nid, **attrs)

    for edge in data.get("edges", []):
        u, v = _edge_endpoints(edge)
        attrs = {
            k: val
            for k, val in edge.items()
            if k not in ("source", "target", "from", "to", "parent", "child", "weight")
        }
        G.add_edge(u, v, **attrs)

    return G


def find_root_node(G: nx.MultiDiGraph, data: dict) -> str:
    """
    Finds the primary anchor node:
    - For top-down BOM trees: in_degree == 0
    - For upstream->downstream vendor networks: final OEM sink (out_degree == 0 or min_bom_layer == 0)
    """
    meta = data.get("metadata", {})
    if isinstance(meta, dict):
        for k in ("root", "root_id", "product", "name"):
            if k in meta and str(meta[k]) in G:
                return str(meta[k])

    oem_nodes = [
        n for n, d in G.nodes(data=True)
        if d.get("min_bom_layer") == 0 or (G.out_degree(n) == 0 and G.in_degree(n) > 0)
    ]
    if oem_nodes and "VENDOR:msi" in G:
        return "VENDOR:msi"
    if oem_nodes:
        return max(oem_nodes, key=lambda n: G.in_degree(n))

    roots = [n for n, deg in G.in_degree() if deg == 0]
    return roots[0] if roots else next(iter(G.nodes))


def _compute_unweighted_pagerank(
    G: nx.MultiDiGraph, alpha: float = 0.85, max_iter: int = 100, tol: float = 1e-6
) -> dict[str, float]:
    """Computes unweighted PageRank without requiring scipy."""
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


def analyze_graph(G: nx.MultiDiGraph, root: str) -> dict:
    """Computes unweighted structural, cycle, and bottleneck metrics."""
    raw_sources = [n for n, deg in G.in_degree() if deg == 0]
    terminal_sinks = [n for n, deg in G.out_degree() if deg == 0]

    in_deg_sorted = sorted(G.in_degree(), key=lambda x: x[1], reverse=True)
    out_deg_sorted = sorted(G.out_degree(), key=lambda x: x[1], reverse=True)

    pagerank = _compute_unweighted_pagerank(G)
    # Collapse to simple DiGraph only for shortest-path betweenness calculation
    simple_view = nx.DiGraph(G)
    betweenness = nx.betweenness_centrality(simple_view, normalized=True)

    top_pagerank = sorted(pagerank.items(), key=lambda x: x[1], reverse=True)[:10]
    top_bottlenecks = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:10]

    cycles = []
    if not nx.is_directed_acyclic_graph(simple_view):
        for idx, cycle in enumerate(nx.simple_cycles(simple_view)):
            cycles.append(cycle)
            if idx >= 4:
                break

    return {
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "is_dag": nx.is_directed_acyclic_graph(simple_view),
        "raw_materials": terminal_sinks,
        "sample_cycles": cycles,
        "upstream_sources": raw_sources,
        "downstream_sinks": terminal_sinks,
        "top_consumers_by_in_degree": in_deg_sorted[:10],
        "top_suppliers_by_out_degree": out_deg_sorted[:10],
        "top_pagerank_vendors": top_pagerank,
        "top_bottleneck_vendors": top_bottlenecks,
    }


def extract_ego_supply_subgraph(
    G: nx.MultiDiGraph,
    center_node: str,
    upstream_hops: int = 2,
    downstream_hops: int = 1,
    max_nodes: int = 45,
) -> nx.MultiDiGraph:
    """
    Extracts a readable neighborhood around a target vendor while preserving
    all parallel component edges and cycles among the selected nodes.
    """
    if center_node not in G:
        raise ValueError(f"Node '{center_node}' not found in graph.")

    up_nodes = nx.single_source_shortest_path_length(G.reverse(copy=False), center_node, cutoff=upstream_hops)
    down_nodes = nx.single_source_shortest_path_length(G, center_node, cutoff=downstream_hops)

    candidate_nodes = set(up_nodes.keys()) | set(down_nodes.keys())
    if len(candidate_nodes) > max_nodes:
        ranked = sorted(
            candidate_nodes,
            key=lambda n: (n == center_node, G.in_degree(n) + G.out_degree(n)),
            reverse=True,
        )
        candidate_nodes = set(ranked[:max_nodes])

    return G.subgraph(candidate_nodes).copy()


def _assign_visual_layers(G: nx.MultiDiGraph) -> dict[str, int]:
    """
    Computes left-to-right column coordinates for plotting without modifying G
    or removing any cycles from G.
    """
    # Prefer explicit BOM layer metadata if present on nodes with non-None values
    bom_layers = {
        n: d["min_bom_layer"]
        for n, d in G.nodes(data=True)
        if d.get("min_bom_layer") is not None
    }
    if bom_layers:
        max_layer = max(bom_layers.values(), default=0)
        # Invert so upstream suppliers (higher bom_layer) sit on the left, OEMs (layer 0) on the right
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
    title: str = "Supply Chain Network (Upstream -> Downstream)",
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
        n: G.nodes[n].get("name") or G.nodes[n].get("label") or str(n)
        for n in G.nodes
    }

    node_size = 1200
    node_colors = []
    for n in G.nodes:
        if highlight_node and n == highlight_node:
            node_colors.append("#ff7f0e")
        elif G.in_degree(n) == 0:
            node_colors.append("#8dd3c7")
        elif G.out_degree(n) == 0:
            node_colors.append("#fb8072")
        else:
            node_colors.append("#80b1d3")

    plt.figure(figsize=(16, 10))

    # Track parallel edge count per (u, v) pair so curves fan out cleanly
    pair_counts: dict[tuple[str, str], int] = {}
    for u, v, _ in G.edges(keys=True):
        idx = pair_counts.get((u, v), 0)
        pair_counts[(u, v)] = idx + 1

        # Fan parallel edges symmetrically: 0.08, -0.08, 0.16, -0.16, ...
        step = (idx // 2) + 1
        rad = 0.08 * step if idx % 2 == 0 else -0.08 * step

        nx.draw_networkx_edges(
            G,
            pos,
            edgelist=[(u, v)],
            node_size=node_size,       # Stops arrowheads at node border, not center
            alpha=0.55,
            width=1.3,
            arrows=True,
            arrowstyle="-|>",
            arrowsize=15,
            edge_color="#444444",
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
        font_size=7.5,
        font_weight="bold",
    )

    plt.title(title, fontsize=12)
    plt.axis("off")
    plt.tight_layout()
    if save_path:
        plt.savefig(save_path, dpi=200)
    plt.show()