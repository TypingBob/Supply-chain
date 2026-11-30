import json
from pathlib import Path
from graph_ops import (
    analyze_graph,
    build_supply_graph,
    extract_ego_supply_subgraph,
    find_root_node,
    plot_left_to_right,
)


def load_json_relative(filename: str) -> dict:
    data_path = Path(__file__).with_name(filename)
    with data_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def analyze_component_bom() -> None:
    print("=== 1. Component BOM Supply Chain ===")
    raw_data = load_json_relative("gpu_component_bom_hierarchy.json")

    G_bom = build_supply_graph(raw_data)
    root = find_root_node(G_bom, raw_data)
    summary = analyze_graph(G_bom, root)

    print(
        f"Root: {root} | Nodes: {summary['nodes']} | "
        f"Edges: {summary['edges']} | DAG: {summary['is_dag']}"
    )
    print("Raw materials (out-degree 0):", summary["raw_materials"])

    plot_left_to_right(G_bom, title="GPU Component BOM Hierarchy")


def analyze_vendor_network() -> None:
    print("\n=== 2. Vendor Supply Chain Network ===")
    vendor_data = load_json_relative("gpu_vendor_supply_network.json")

    # Builds unweighted MultiDiGraph keeping all 2,360 component edges and all cycles intact
    G_vendor = build_supply_graph(vendor_data)
    anchor_oem = find_root_node(G_vendor, vendor_data)
    summary = analyze_graph(G_vendor, anchor_oem)

    print(
        f"Anchor OEM: {anchor_oem} | Vendors: {summary['nodes']} | "
        f"Unweighted Directed Edges: {summary['edges']} | DAG: {summary['is_dag']}"
    )
    print(f"Upstream raw-material vendors (in-degree 0): {len(summary['upstream_sources'])}")
    print(f"Downstream terminal OEMs (out-degree 0): {summary['downstream_sinks']}")

    if summary["sample_cycles"]:
        print(f"Sample cross-tier supply cycles (preserved in graph): {summary['sample_cycles'][:2]}")

    print("\nTop 5 Downstream Consumers (Incoming Material/Component Flows):")
    for nid, deg in summary["top_consumers_by_in_degree"][:5]:
        label = G_vendor.nodes[nid].get("name", nid)
        print(f"  - {label} ({nid}): {deg} incoming component flows")

    print("\nTop 5 Upstream Suppliers (Outgoing Material/Component Flows):")
    for nid, deg in summary["top_suppliers_by_out_degree"][:5]:
        label = G_vendor.nodes[nid].get("name", nid)
        print(f"  - {label} ({nid}): {deg} outgoing component flows")

    print("\nTop 5 Structural Bottlenecks (Betweenness Centrality):")
    for nid, score in summary["top_bottleneck_vendors"][:5]:
        label = G_vendor.nodes[nid].get("name", nid)
        print(f"  - {label} ({nid}): {score:.4f}")

    tsmc_sub = extract_ego_supply_subgraph(
        G_vendor, center_node="VENDOR:tsmc", upstream_hops=1, downstream_hops=2, max_nodes=35
    )
    plot_left_to_right(
        tsmc_sub,
        title="TSMC Supply Neighborhood (Unweighted Multi-Component Flows)",
        highlight_node="VENDOR:tsmc",
    )

    msi_sub = extract_ego_supply_subgraph(
        G_vendor, center_node="VENDOR:msi", upstream_hops=2, downstream_hops=0, max_nodes=35
    )
    plot_left_to_right(
        msi_sub,
        title="MSI Discrete GPU Upstream Supply Tier (Unweighted Multi-Component Flows)",
        highlight_node="VENDOR:msi",
    )


def main() -> None:
    # analyze_component_bom()
    analyze_vendor_network()


if __name__ == "__main__":
    main()