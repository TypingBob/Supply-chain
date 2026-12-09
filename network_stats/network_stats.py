"""Paper-ready network statistics figures for the master supply chain graph.

Usage:
    python network_stats.py path/to/master_supply_chain_graph_weighted.zip [out_dir]

Complements graph_stats.py (the SNAP-style table). Works mainly on the
*entity graph* (both states of a facility / hub merged into one node; parallel
edges collapsed, keeping the fastest weight_days), plus the stored state graph
for edge-type counts.
"""

import collections
import json
import sys
import zipfile
from pathlib import Path

import igraph as ig
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Reference palette (dataviz skill): first three categorical slots validate all-pairs.
C = {"facility": "#f47230", "port": "#257de0", "commercial_airport": "#00b894"}
LABEL = {"facility": "Facility", "port": "Seaport", "commercial_airport": "Airport"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 11,
    "axes.titleweight": "bold", "axes.labelcolor": INK, "axes.edgecolor": "#999999",
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.axisbelow": True, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "savefig.dpi": 300,
    "savefig.bbox": "tight",
})


def load(path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith(".json"))
            return json.loads(z.read(name))
    return json.loads(path.read_text(encoding="utf-8"))


def kind(n):
    return n["hub_type"] if n["entity_category"] == "hub" else "facility"


def build_entity_graph(data):
    ent = {}
    for n in data["nodes"]:
        cur = ent.setdefault(n["entity_id"], dict(n))
        for k, v in n.items():
            if cur.get(k) is None and v is not None:
                cur[k] = v
    ids = sorted(ent)
    pos = {e: i for i, e in enumerate(ids)}
    node2ent = {n["node_id"]: pos[n["entity_id"]] for n in data["nodes"]}
    best = {}
    for e in data["edges"]:
        a, b = node2ent[e["source_node"]], node2ent[e["target_node"]]
        if a == b:
            continue
        w = e["weight_days"]
        if (a, b) not in best or w < best[(a, b)]:
            best[(a, b)] = w
    pairs = list(best)
    g = ig.Graph(n=len(ids), edges=pairs, directed=True)
    g.es["w"] = [best[p] for p in pairs]
    g.vs["id"] = ids
    g.vs["name_"] = [ent[e]["entity_name"] for e in ids]
    g.vs["kind"] = [kind(ent[e]) for e in ids]
    g.vs["country"] = [ent[e]["country"] for e in ids]
    g.vs["lat"] = [ent[e]["latitude"] for e in ids]
    g.vs["lon"] = [ent[e]["longitude"] for e in ids]
    g.vs["ftype"] = [ent[e]["facility_type"] for e in ids]
    return g


def save(fig, out, name):
    fig.savefig(out / f"{name}.png")
    fig.savefig(out / f"{name}.pdf")
    plt.close(fig)


def kinds_legend(ax, **kw):
    from matplotlib.lines import Line2D
    h = [Line2D([], [], marker="o", ls="", color=C[k], label=LABEL[k], markersize=7) for k in C]
    ax.legend(handles=h, **kw)


# ---------------------------------------------------------------- figures
def fig_composition(data, g, out):
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), gridspec_kw={"width_ratios": [1, 1.6, 1.3]})
    ax = axes[0]
    kc = collections.Counter(g.vs["kind"])
    ks = list(C)
    ax.bar([LABEL[k] for k in ks], [kc[k] for k in ks], color=[C[k] for k in ks], width=0.6)
    for i, k in enumerate(ks):
        ax.text(i, kc[k], f"{kc[k]:,}", ha="center", va="bottom", color=INK, fontsize=9)
    ax.set_title("(a) Nodes by type (entity graph)")
    ax.set_ylabel("Number of nodes")
    ax.grid(axis="x", visible=False)

    ax = axes[1]
    fc = collections.Counter(f or "unspecified" for f, k in zip(g.vs["ftype"], g.vs["kind"]) if k == "facility")
    items = fc.most_common()
    names = [f.replace("_", " ") for f, _ in items][::-1]
    vals = [v for _, v in items][::-1]
    ax.barh(names, vals, color=C["facility"], height=0.65)
    ax.set_xscale("log")
    for y, v in enumerate(vals):
        ax.text(v * 1.08, y, str(v), va="center", fontsize=8, color=INK)
    ax.set_title("(b) Facilities by type")
    ax.set_xlabel("Number of facilities (log)")
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(axis="y", visible=False)

    ax = axes[2]
    ec = collections.Counter()
    for e in data["edges"]:
        t = e["edge_type"]
        if t == "hub_to_hub_transfer":
            t = f"hub-to-hub ({e['mode']})"
        ec[t.replace("_", " ")] += 1
    items = ec.most_common()[::-1]
    ax.barh([k for k, _ in items], [v for _, v in items], color="#257de0", height=0.65)
    ax.set_xscale("log")
    for y, (_, v) in enumerate(items):
        ax.text(v * 1.1, y, f"{v:,}", va="center", fontsize=8, color=INK)
    ax.set_xlim(right=max(ec.values()) * 12)
    ax.set_title("(c) Edges by type (stored state graph)")
    ax.set_xlabel("Number of edges (log)")
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    save(fig, out, "fig1_composition")


def ccdf(x):
    x = np.sort(np.asarray(x))
    x = x[x > 0]
    y = 1.0 - np.arange(len(x)) / len(x)
    return x, y


def access_degree(g):
    """For each node, number of distinct neighbours of the *other* layer
    (facility -> hubs it uses; hub -> facilities it serves)."""
    kinds = np.array(g.vs["kind"])
    isf = kinds == "facility"
    acc = np.zeros(g.vcount(), dtype=int)
    for v in range(g.vcount()):
        nb = set(g.neighbors(v, mode="all"))
        acc[v] = sum(1 for u in nb if isf[u] != isf[v])
    return acc


def fig_degree(g, out):
    kinds = np.array(g.vs["kind"])
    deg = np.array(g.degree(mode="all")) // 2  # every edge is reciprocated: in = out
    acc = access_degree(g)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    ax = axes[0]
    bins = np.logspace(0, np.log10(deg.max() * 1.2), 40)
    for k in C:
        ax.hist(deg[kinds == k], bins=bins, color=C[k], alpha=0.8, label=LABEL[k],
                edgecolor="white", linewidth=0.5)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Degree k (in = out; all links reciprocal)")
    ax.set_ylabel("Number of nodes (log)")
    ax.set_title("(a) Degree distribution (bimodal)")
    ax.legend(loc="upper center")

    ax = axes[1]
    f = kinds == "facility"
    vals, cnt = np.unique(acc[f], return_counts=True)
    ax.bar(vals, cnt, color=C["facility"], width=0.6)
    for x, c in zip(vals, cnt):
        ax.text(x, c, str(c), ha="center", va="bottom", fontsize=8)
    ax.set_xticks(vals)
    ax.set_xlabel("Hubs linked to the facility")
    ax.set_ylabel("Number of facilities")
    ax.set_title("(b) Facility access degree")
    ax.grid(axis="x", visible=False)

    ax = axes[2]
    for k in ["port", "commercial_airport"]:
        x, y = ccdf(acc[kinds == k])
        ax.loglog(x, y, marker="o", ms=3, lw=1.5, color=C[k], label=LABEL[k])
    ax.set_xlabel("Facilities served by hub, k")
    ax.set_ylabel("P(K ≥ k), hubs with k ≥ 1")
    ax.set_title("(c) Hub access degree CCDF (log-log)")
    ax.legend(loc="lower left")
    fig.tight_layout()
    save(fig, out, "fig2_degree_distribution")
    return acc


def short(name, n=34):
    return name if len(name) <= n else name[: n - 1] + "…"


def fig_centrality(g, out, cent):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.6))
    for ax, key, title, xl in [
        (axes[0], "pagerank", "(a) Top 15 nodes by PageRank", "PageRank"),
        (axes[1], "betweenness", "(b) Top 15 nodes by betweenness\n(fastest routes, weighted by days)",
         "Normalized betweenness"),
    ]:
        v = cent[key]
        top = np.argsort(v)[::-1][:15][::-1]
        labels = [f"{short(g.vs[i]['name_'])} ({g.vs[i]['country']})" for i in top]
        ax.barh(labels, v[top], color=[C[g.vs[i]["kind"]] for i in top], height=0.65)
        ax.set_title(title, loc="left")
        ax.set_xlabel(xl)
        ax.tick_params(axis="y", labelsize=8)
        ax.grid(axis="y", visible=False)
    kinds_legend(axes[1], loc="lower right")
    fig.tight_layout()
    save(fig, out, "fig3_centrality_top_nodes")

    # centrality distributions
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    kinds = np.array(g.vs["kind"])
    for ax, key, xl in [(axes[0], "pagerank", "PageRank"), (axes[1], "betweenness", "Normalized betweenness (weighted)")]:
        v = cent[key]
        for k in C:
            x, y = ccdf(v[kinds == k])
            ax.loglog(x, y, lw=1.8, color=C[k], label=LABEL[k])
        ax.set_xlabel(xl); ax.set_ylabel("P(X ≥ x)")
    axes[0].set_title("(a) PageRank CCDF"); axes[1].set_title("(b) Betweenness CCDF (nonzero)")
    axes[0].legend(loc="lower left")
    fig.tight_layout()
    save(fig, out, "fig4_centrality_distributions")


def fig_clustering(g, out):
    u = g.as_undirected(mode="collapse")
    cc = np.array(u.transitivity_local_undirected(mode="zero"))
    deg = np.array(u.degree())
    kinds = np.array(g.vs["kind"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    ax = axes[0]
    bins = np.linspace(0, 1, 26)
    for k in C:
        ax.hist(cc[kinds == k], bins=bins, color=C[k], alpha=0.75, label=LABEL[k],
                edgecolor="white", linewidth=0.6)
    ax.set_yscale("log")
    ax.set_xlabel("Local clustering coefficient")
    ax.set_ylabel("Number of nodes (log)")
    ax.set_title("(a) Local clustering distribution")
    ax.legend(loc="upper left")
    ax = axes[1]
    for k in ["port", "commercial_airport"]:
        m = kinds == k
        ax.scatter(deg[m], cc[m], s=12, color=C[k], alpha=0.7, edgecolors="white", linewidths=0.3,
                   label=LABEL[k])
    ax.set_xlabel("Undirected degree k")
    ax.set_ylabel("Local clustering C")
    ax.set_title("(b) Hubs: clustering vs degree\n(facilities all at C = 0.40, k = 5–6)")
    ax.legend(loc="upper right")
    fig.tight_layout()
    save(fig, out, "fig5_clustering")
    return cc


def state_days(data):
    """Fastest door-to-door time on the stored state graph: facility READY_TO_SHIP ->
    facility DELIVERED, so customs/dwell time at hubs is included."""
    ids = [n["node_id"] for n in data["nodes"]]
    pos = {k: i for i, k in enumerate(ids)}
    best = {}
    for e in data["edges"]:
        p = (pos[e["source_node"]], pos[e["target_node"]])
        if p[0] != p[1] and (p not in best or e["weight_days"] < best[p]):
            best[p] = e["weight_days"]
    sg = ig.Graph(n=len(ids), edges=list(best), directed=True)
    sg.es["w"] = list(best.values())
    src = [pos[n["node_id"]] for n in data["nodes"] if n["entity_category"] == "facility" and n["state"] == "READY_TO_SHIP"]
    dst = [pos[n["node_id"]] for n in data["nodes"] if n["entity_category"] == "facility" and n["state"] == "DELIVERED"]
    src_ent = [data["nodes"][i]["entity_id"] for i in src]
    dst_ent = [data["nodes"][i]["entity_id"] for i in dst]
    D = np.array(sg.distances(source=src, target=dst, weights="w", mode="out"), dtype=float)
    same = np.array([[a == b for b in dst_ent] for a in src_ent])
    return D[~same & np.isfinite(D)]


def fig_paths(g, out, data):
    kinds = np.array(g.vs["kind"])
    fac = np.where(kinds == "facility")[0].tolist()
    u = g.as_undirected(mode="collapse")
    hops = np.array(u.distances(), dtype=float)
    hops = hops[~np.eye(len(hops), dtype=bool) & np.isfinite(hops)].astype(int)
    days = state_days(data)
    Dh = np.array(g.distances(source=fac, target=fac, mode="out"), dtype=float)
    dhops = Dh[~np.eye(len(fac), dtype=bool) & np.isfinite(Dh)].astype(int)

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    ax = axes[0]
    c = np.bincount(hops)
    x = np.arange(1, len(c))
    ax.bar(x, c[1:] / c[1:].sum(), color="#257de0", width=0.6)
    for xi in x:
        ax.text(xi, c[xi] / c[1:].sum(), f"{c[xi] / c[1:].sum():.1%}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x)
    ax.set_xlabel("Shortest path length (hops)")
    ax.set_ylabel("Share of node pairs")
    ax.set_title("(a) Hop distance, all pairs (undirected)")
    ax.grid(axis="x", visible=False)

    ax = axes[1]
    c = np.bincount(dhops)
    x = np.arange(1, len(c))
    ax.bar(x, c[1:] / c[1:].sum(), color=C["facility"], width=0.6)
    for xi in x:
        if c[xi]:
            ax.text(xi, c[xi] / c[1:].sum(), f"{c[xi] / c[1:].sum():.1%}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x)
    ax.set_xlabel("Directed shortest path length (hops)")
    ax.set_title("(b) Hop distance, facility → facility")
    ax.grid(axis="x", visible=False)

    ax = axes[2]
    ax.hist(days, bins=60, color=C["facility"], edgecolor="white", linewidth=0.4)
    med = np.median(days)
    ax.axvline(med, color=INK, lw=1, ls="--")
    ax.text(med, ax.get_ylim()[1] * 0.95, f"  median {med:.1f} d", va="top", fontsize=8, color=INK)
    ax.set_xlabel("Fastest door-to-door time (days, incl. customs/dwell)")
    ax.set_ylabel("Facility pairs")
    ax.set_title("(c) Fastest route time, facility → facility")
    fig.tight_layout()
    save(fig, out, "fig6_path_lengths")
    return hops, dhops, days


def fig_map(g, acc, out):
    import cartopy.crs as ccrs
    import cartopy.feature as cfeature

    kinds = np.array(g.vs["kind"])
    lat = np.array(g.vs["lat"], dtype=float)
    lon = np.array(g.vs["lon"], dtype=float)
    fig = plt.figure(figsize=(13, 6.6))
    ax = plt.axes(projection=ccrs.Robinson())
    ax.set_global()
    ax.add_feature(cfeature.LAND, facecolor="#f2f2f2", edgecolor="none")
    ax.add_feature(cfeature.COASTLINE, linewidth=0.3, edgecolor="#bbbbbb")
    pc = ccrs.PlateCarree()
    # facility <-> hub access links
    pairs = {tuple(sorted((e.source, e.target))) for e in g.es
             if (kinds[e.source] == "facility") != (kinds[e.target] == "facility")}
    segs = [((lon[a], lat[a]), (lon[b], lat[b])) for a, b in pairs]
    from matplotlib.collections import LineCollection
    ax.add_collection(LineCollection(segs, colors="#999999", linewidths=0.3, alpha=0.5, transform=pc))
    size = np.where(kinds == "facility", 7, 6 + 22 * acc)
    for k in ["port", "commercial_airport", "facility"]:
        m = kinds == k
        ax.scatter(lon[m], lat[m], s=size[m], color=C[k], alpha=0.75, edgecolors="white",
                   linewidths=0.3, transform=pc, label=LABEL[k], zorder=3)
    kinds_legend(ax, loc="lower left", fontsize=9)
    ax.set_title("Master supply chain graph: hubs sized by number of facilities served; grey lines = facility–hub road links\n"
                 "(hub-to-hub sea/air links omitted: ~553k edges, near-complete within each mode)",
                 fontsize=10, fontweight="normal")
    save(fig, out, "fig7_geographic_layout")


def fig_countries(g, out):
    kinds = np.array(g.vs["kind"])
    fac = collections.Counter(c for c, k in zip(g.vs["country"], kinds) if k == "facility")
    top = fac.most_common(15)[::-1]
    fig, ax = plt.subplots(figsize=(6.5, 4.8))
    ax.barh([c for c, _ in top], [v for _, v in top], color=C["facility"], height=0.65)
    for y, (_, v) in enumerate(top):
        ax.text(v + 1, y, str(v), va="center", fontsize=8)
    ax.set_title("Facilities by country (top 15)")
    ax.set_xlabel("Number of facilities")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    save(fig, out, "fig8_facilities_by_country")


# ---------------------------------------------------------------- summary
def summary(data, g, cent, cc, hops, dhops, days):
    n, m = g.vcount(), g.ecount()
    din, dout = np.array(g.degree(mode="in")), np.array(g.degree(mode="out"))
    u = g.as_undirected(mode="collapse")
    kinds = np.array(g.vs["kind"])
    rows = [
        ("Nodes (entities)", f"{n:,}"),
        ("  facilities / seaports / airports",
         " / ".join(f"{(kinds == k).sum():,}" for k in C)),
        ("Directed edges (collapsed)", f"{m:,}"),
        ("Stored state-graph nodes / edges", f"{len(data['nodes']):,} / {len(data['edges']):,}"),
        ("Density m / n(n−1)", f"{m / (n * (n - 1)):.4f}"),
        ("Mean in-degree (= mean out-degree)", f"{m / n:.1f}"),
        ("Max in-degree / max out-degree", f"{din.max()} / {dout.max()}"),
        ("Median in+out degree: facility / hub",
         f"{int(np.median((din + dout)[kinds == 'facility']))} / {int(np.median((din + dout)[kinds != 'facility']))}"),
        ("Reciprocity", f"{g.reciprocity():.4f}"),
        ("Degree assortativity (undirected)", f"{u.assortativity_degree(directed=False):.4f}"),
        ("Weakly / strongly connected components",
         f"{len(g.connected_components('weak'))} / {len(g.connected_components('strong'))}"),
        ("Average clustering coefficient", f"{cc.mean():.4f}"),
        ("Transitivity (global)", f"{u.transitivity_undirected():.4f}"),
        ("Mean shortest path (hops, undirected)", f"{hops.mean():.3f}"),
        ("Diameter (undirected / directed)", f"{hops.max()} / {int(np.array(g.distances(), dtype=float)[np.isfinite(np.array(g.distances(), dtype=float))].max())}"),
        ("Facility→facility hops: mean / max", f"{dhops.mean():.2f} / {dhops.max()}"),
        ("Door-to-door days, fastest: med / mean / max",
         f"{np.median(days):.1f} / {days.mean():.1f} / {days.max():.1f}"),
        ("Top PageRank node", f"{g.vs[int(cent['pagerank'].argmax())]['name_']}"),
        ("Top betweenness node (weighted)", f"{g.vs[int(cent['betweenness'].argmax())]['name_']}"),
    ]
    return rows


def write_summary(rows, out):
    lines = ["| Statistic (entity graph) | Value |", "|---|---|"]
    lines += [f"| {a.strip()} | {b} |" for a, b in rows]
    lines += [
        "",
        "Entity graph: both states of each facility / hub merged into one node, parallel edges "
        "collapsed (fastest `weight_days` kept), self-loops dropped. Betweenness uses fastest-time "
        "routes (weight = days). See `graph_stats/graph_stats.md` for the SNAP-style table.",
    ]
    (out / "summary_table.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(figsize=(8.6, 0.3 * (len(rows) + 1)))
    ax.axis("off")
    t = ax.table(cellText=[[a, b] for a, b in rows], colLabels=["Statistic (entity graph)", "Value"],
                 colWidths=[0.6, 0.4], cellLoc="left", loc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8.5)
    t.scale(1, 1.3)
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor("#c8c8c8")
        cell.PAD = 0.03
        if r == 0:
            cell.set_text_props(weight="bold")
            cell.set_facecolor("#f0f0f0")
    save(fig, out, "summary_table")


def main():
    src = Path(sys.argv[1])
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "network_stats")
    out.mkdir(parents=True, exist_ok=True)
    data = load(src)
    g = build_entity_graph(data)
    print("entity graph", g.vcount(), g.ecount(), flush=True)
    n = g.vcount()
    cent = {
        "pagerank": np.array(g.pagerank(directed=True)),
        "betweenness": np.array(g.betweenness(directed=True, weights="w")) / ((n - 1) * (n - 2)),
    }
    print("centrality done", flush=True)
    fig_composition(data, g, out)
    acc = fig_degree(g, out)
    fig_centrality(g, out, cent)
    cc = fig_clustering(g, out)
    hops, dhops, days = fig_paths(g, out, data)
    fig_map(g, acc, out)
    fig_countries(g, out)
    rows = summary(data, g, cent, cc, hops, dhops, days)
    write_summary(rows, out)
    for a, b in rows:
        print(f"{a}: {b}")
    # top-node CSV
    import csv
    with open(out / "top_nodes_centrality.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rank", "entity_id", "name", "type", "country", "in_degree", "out_degree", "pagerank", "betweenness"])
        order = np.argsort(cent["pagerank"])[::-1][:50]
        for r, i in enumerate(order, 1):
            v = g.vs[int(i)]
            w.writerow([r, v["id"], v["name_"], LABEL[v["kind"]], v["country"], g.degree(int(i), mode="in"),
                        g.degree(int(i), mode="out"), f"{cent['pagerank'][i]:.6f}", f"{cent['betweenness'][i]:.6f}"])


if __name__ == "__main__":
    main()
