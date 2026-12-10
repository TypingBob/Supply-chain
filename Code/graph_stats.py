"""SNAP-style "Dataset statistics" for the master supply chain graph.

Usage:
    python Code/graph_stats.py path/to/master_supply_chain_graph_weighted.json [out_dir]

Accepts the .json or the .zip that contains it. Writes graph_stats.md,
graph_stats.json and graph_stats.png to out_dir (default Results/graph_stats),
for two views: the state graph as stored, and the entity graph (both states of
each facility / hub merged into one node).

Conventions follow SNAP (snap.stanford.edu/data):
  * The graph is directed; parallel edges are collapsed and self-loops dropped.
  * WCC / SCC are computed on the directed graph; fractions are relative to the
    whole graph.
  * Clustering coefficient, triangles and the fraction of closed triangles
    (closed triads / all connected triads, i.e. transitivity) use the
    undirected version of the graph.
  * Diameter and 90-percentile effective diameter are computed exactly (BFS
    from every node) on the undirected version, over connected pairs. The
    effective diameter linearly interpolates the cumulative hop distribution,
    as SNAP does. The directed diameter is reported as an extra.
"""

import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components, shortest_path


def load_graph(path: Path, level: str = "state"):
    """level="state": one node per (entity, state) as stored in the file.
    level="entity": both states of a facility/hub merged into one node, so the
    internal manufacturing / customs edges disappear and transport edges
    connect entities directly."""
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith(".json"))
            data = json.loads(z.read(name))
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
    key = "node_id" if level == "state" else "entity_id"
    ids = sorted({n[key] for n in data["nodes"]})
    pos = {name: i for i, name in enumerate(ids)}
    index = {n["node_id"]: pos[n[key]] for n in data["nodes"]}
    pairs = {
        (index[e["source_node"]], index[e["target_node"]]) for e in data["edges"]
    }
    pairs = {(a, b) for a, b in pairs if a != b}
    rows, cols = zip(*pairs) if pairs else ((), ())
    n = len(ids)
    A = sp.csr_matrix((np.ones(len(rows), dtype=np.int64), (rows, cols)), shape=(n, n))
    return A


def largest_component(A, connection):
    _, labels = connected_components(A, directed=True, connection=connection)
    biggest = np.bincount(labels).argmax()
    mask = labels == biggest
    sub = A[mask][:, mask]
    return int(mask.sum()), int(sub.nnz)


def hop_stats(A):
    """Exact diameter and 90% effective diameter over connected pairs."""
    D = shortest_path(A, method="D", directed=False, unweighted=True)
    off_diag = ~np.eye(D.shape[0], dtype=bool)
    d = D[off_diag & np.isfinite(D)].astype(np.int64)
    diameter = int(d.max())
    counts = np.bincount(d)  # counts[h] = number of ordered pairs at h hops
    cum = np.cumsum(counts) / counts.sum()
    target = 0.9
    h = int(np.searchsorted(cum, target))  # first hop where cum >= 0.9
    if h == 0:
        eff = 0.0
    else:
        lo, hi = cum[h - 1], cum[h]
        eff = (h - 1) + (target - lo) / (hi - lo)
    return diameter, float(eff)


def directed_diameter(A):
    D = shortest_path(A, method="D", directed=True, unweighted=True)
    D = D[np.isfinite(D)]
    return int(D.max())


def compute_stats(A):
    n = A.shape[0]
    m = int(A.nnz)
    wcc_n, wcc_e = largest_component(A, "weak")
    scc_n, scc_e = largest_component(A, "strong")

    U = ((A + A.T) > 0).astype(np.int64).tocsr()
    U.setdiag(0)
    U.eliminate_zeros()
    deg = np.asarray(U.sum(axis=1)).ravel()
    tri_per_node = np.asarray((U @ U).multiply(U).sum(axis=1)).ravel() // 2
    triangles = int(tri_per_node.sum() // 3)
    possible = deg * (deg - 1) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        local_cc = np.where(possible > 0, tri_per_node / possible, 0.0)
    avg_cc = float(local_cc.mean())  # SNAP/networkx: nodes with degree < 2 count as 0
    triads = float(possible.sum())
    closed_frac = float(3 * triangles / triads) if triads else 0.0

    diameter, eff = hop_stats(U)
    return {
        "nodes": n,
        "edges": m,
        "wcc_nodes": wcc_n,
        "wcc_edges": wcc_e,
        "scc_nodes": scc_n,
        "scc_edges": scc_e,
        "avg_clustering": avg_cc,
        "triangles": triangles,
        "closed_triangle_fraction": closed_frac,
        "diameter": diameter,
        "effective_diameter_90": eff,
        "directed_diameter": directed_diameter(A),
    }


def table_rows(s):
    def frac(x, tot):
        return f"{x} ({x / tot:.3f})"

    return [
        ("Nodes", str(s["nodes"])),
        ("Edges", str(s["edges"])),
        ("Nodes in largest WCC", frac(s["wcc_nodes"], s["nodes"])),
        ("Edges in largest WCC", frac(s["wcc_edges"], s["edges"])),
        ("Nodes in largest SCC", frac(s["scc_nodes"], s["nodes"])),
        ("Edges in largest SCC", frac(s["scc_edges"], s["edges"])),
        ("Average clustering coefficient", f"{s['avg_clustering']:.4f}"),
        ("Number of triangles", str(s["triangles"])),
        ("Fraction of closed triangles", f"{s['closed_triangle_fraction']:.4g}"),
        ("Diameter (longest shortest path)", str(s["diameter"])),
        ("90-percentile effective diameter", f"{s['effective_diameter_90']:.2g}"),
    ]


LEVELS = [("state", "State graph"), ("entity", "Entity graph")]


def write_markdown(results, path: Path):
    rows = {lvl: table_rows(s) for lvl, s in results.items()}
    head = [label for _, label in LEVELS]
    lines = [f"| Dataset statistics | {' | '.join(head)} |", "|---|" + "---|" * len(head)]
    for i, (name, _) in enumerate(rows["state"]):
        lines.append(f"| {name} | " + " | ".join(rows[l][i][1] for l, _ in LEVELS) + " |")
    lines.append(
        "| Directed diameter (extra) | "
        + " | ".join(str(results[l]["directed_diameter"]) for l, _ in LEVELS)
        + " |"
    )
    lines += [
        "",
        "- **State graph**: the file as stored, one node per (facility or hub, state). "
        "Every edge goes from a DELIVERED state to a READY state or back, so the "
        "graph is bipartite and has no triangles by construction.",
        "- **Entity graph**: the two states of each facility / hub merged into one node "
        "(internal manufacturing and customs edges drop out).",
        "- Directed graph, SNAP conventions: WCC/SCC use direction; clustering, "
        "triangles, diameter and effective diameter use the undirected version, "
        "computed exactly over all connected pairs.",
        "",
        "Generated by `python Code/graph_stats.py <master_supply_chain_graph_weighted.zip>`.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_image(results, path: Path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = {lvl: table_rows(s) for lvl, s in results.items()}
    cell_text = [
        [name] + [rows[l][i][1] for l, _ in LEVELS] for i, (name, _) in enumerate(rows["state"])
    ]
    fig, ax = plt.subplots(figsize=(6.4, 0.32 * (len(cell_text) + 1)))
    ax.axis("off")
    table = ax.table(
        cellText=cell_text,
        colLabels=["Dataset statistics"] + [label for _, label in LEVELS],
        colWidths=[0.5, 0.25, 0.25],
        cellLoc="left",
        loc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1, 1.35)
    for (r, c), cell in table.get_celld().items():
        cell.set_edgecolor("#c8c8c8")
        if r == 0:
            cell.set_facecolor("#7ab648")
            cell.get_text().set_color("white")
            cell.get_text().set_fontsize(10)
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def main():
    src = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("Results/graph_stats")
    out.mkdir(parents=True, exist_ok=True)
    results = {lvl: compute_stats(load_graph(src, lvl)) for lvl, _ in LEVELS}
    (out / "graph_stats.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    write_markdown(results, out / "graph_stats.md")
    write_image(results, out / "graph_stats.png")
    print((out / "graph_stats.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
