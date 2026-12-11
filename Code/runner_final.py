import json
from pathlib import Path
from graph_ops_final import (
    analyze_graph,
    build_supply_graph,
    compute_gpu_critical_path_lead_time,
    compute_key_betweenness_centrality,
    compute_shortest_lead_time_path,
    compute_supply_min_cut,
    extract_ego_supply_subgraph,
    find_root_node,
    plot_left_to_right,
)


def load_json_relative(filename: str) -> dict:
    data_path = Path(__file__).with_name(filename)
    with data_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def print_critical_path_chain(tree: dict, depth: int = 0) -> None:
    """Recursively prints the bottleneck chain from final GPU assembly down to raw materials."""
    indent = "  " * depth
    print(
        f"{indent}- [{tree['bom_id']}] {tree['name']} @ {tree['facility_name']} "
        f"(total: {tree['days']}d = inputs {tree['max_input_arrival_days']}d + mfg {tree['own_manufacturing_days']}d)"
    )
    if tree.get("unresolved_inputs"):
        missing = ", ".join(u["name"] for u in tree["unresolved_inputs"])
        print(f"{indent}  [!] Unmatched BOM inputs: {missing}")

    nxt = tree.get("bottleneck_input")
    if nxt:
        print(
            f"{indent}  ^ Bottleneck input: {nxt['name']} shipped from {nxt['supplier_name']} "
            f"(transit: {nxt['logistics_transit_days']}d)"
        )
        print_critical_path_chain(nxt["sub_tree"], depth + 1)


def analyze_master_state_graph() -> None:
    print("=== Master Supply Chain State-Transition Graph ===")
    master_filename = (
        "master_supply_chain_graph_3.json"
        if Path(__file__).with_name("master_supply_chain_graph_weighted.json").exists()
        else "master_supply_chain_graph.json"
    )
    master_data = load_json_relative(master_filename)

    G_master = build_supply_graph(master_data, preserve_weights=True)
    anchor_node = find_root_node(G_master, master_data)

    # Skip full-graph all-pairs betweenness on 560k+ edges by default for speed
    summary = analyze_graph(G_master, anchor_node, compute_betweenness=False)

    print(
        f"Anchor Node: {anchor_node} | State Nodes: {summary['nodes']} | "
        f"Directed Transitions: {summary['edges']} | DAG: {summary['is_dag']}"
    )
    print("Entity Categories:", summary["entity_categories"])
    print("Node States:", summary["node_states"])
    print("Edge Types:", summary["edge_types"])
    print("Average Duration by Edge Type (days):", summary["avg_weight_days_by_edge_type"])

    print("\nTop 5 Hub/Facility State Nodes by Incoming Flows:")
    for nid, deg in summary["top_consumers_by_in_degree"][:5]:
        name = G_master.nodes[nid].get("entity_name", nid)
        state = G_master.nodes[nid].get("state", "")
        print(f"  - {name} [{state}] ({nid}): {deg} incoming transitions")

    print("\nTop 5 Hub/Facility State Nodes by Outgoing Flows:")
    for nid, deg in summary["top_suppliers_by_out_degree"][:5]:
        name = G_master.nodes[nid].get("entity_name", nid)
        state = G_master.nodes[nid].get("state", "")
        print(f"  - {name} [{state}] ({nid}): {deg} outgoing transitions")

    print("\nTop 5 Structural Hubs (PageRank):")
    for nid, score in summary["top_pagerank_nodes"][:5]:
        name = G_master.nodes[nid].get("entity_name", nid)
        state = G_master.nodes[nid].get("state", "")
        print(f"  - {name} [{state}] ({nid}): {score:.5f}")

    # Load BOM and Vendor networks for betweenness centrality, min-cut & critical-path analysis
    bom_path = Path(__file__).with_name("gpu_component_bom_hierarchy.json")
    vendor_path = Path(__file__).with_name("merged_vendor_supply_chain_network.json")
    bom_data = load_json_relative("gpu_component_bom_hierarchy.json") if bom_path.exists() else None
    vendor_data = load_json_relative("merged_vendor_supply_chain_network.json") if vendor_path.exists() else None

    # 1. Betweenness Centrality on Key Vendors & Components
    if bom_data and vendor_data:
        bc_results = compute_key_betweenness_centrality(vendor_data, bom_data, top_k=10)

        print("\n=== Key Choke-Point Vendors (Betweenness Centrality) ===")
        for item in bc_results["top_vendors"]:
            print(
                f"  - {item['name']} ({item['vendor_id']}): {item['betweenness']:.6f} "
                f"(in={item['in_degree']}, out={item['out_degree']})"
            )

        print("\n=== Key Structural Components (BOM Hierarchy Betweenness Centrality) ===")
        for item in bc_results["top_bom_components"]:
            print(
                f"  - {item['name']} [{item['component_id']}] (layer={item['bom_layer']}): "
                f"{item['betweenness']:.6f} (in={item['in_degree']}, out={item['out_degree']})"
            )

        print("\n=== Key Process/Material Flows (Vendor Component-Flow Betweenness Centrality) ===")
        for item in bc_results["top_flow_components"]:
            print(
                f"  - {item['name']} [{item['component_id']}]: {item['betweenness']:.6f} "
                f"(in={item['in_degree']}, out={item['out_degree']})"
            )

    # 2. Minimum s-t Cut Vulnerability Analysis (Vendor Network & Physical Logistics Graph)
    print("\n=== Minimum s-t Cut Vulnerability Analysis ===")
    if vendor_data:
        G_vendor = build_supply_graph(vendor_data, preserve_weights=False)
        oem_vendor = "VENDOR:msi" if "VENDOR:msi" in G_vendor else find_root_node(G_vendor, vendor_data)
        for upstream_vendor in ("VENDOR:shin_etsu_chemical", "VENDOR:tsmc", "VENDOR:bhp"):
            if upstream_vendor in G_vendor and oem_vendor in G_vendor:
                v_cut = compute_supply_min_cut(G_vendor, upstream_vendor, oem_vendor, cut_type="node")
                cut_names = [f"{c['name']} ({c['node_id']})" for c in v_cut["cut_items"]]
                print(
                    f"  [Vendor Node-Cut] {v_cut['source_name']} -> {v_cut['target_name']}: "
                    f"cut_size={v_cut['cut_size']} | critical_cut_set={cut_names}"
                )

    for src_fac in ("BASE:TSMC_FAB18__READY_TO_SHIP", "PUBLIC_SITE:76590d507653__DELIVERED"):
        if src_fac in G_master and anchor_node in G_master:
            node_cut = compute_supply_min_cut(G_master, src_fac, anchor_node, cut_type="node")
            edge_cut = compute_supply_min_cut(G_master, src_fac, anchor_node, cut_type="edge")
            node_names = [f"{c['name']} [{c['state']}] ({c['node_id']})" for c in node_cut["cut_items"][:6]]
            print(
                f"  [Facility Node-Cut] {node_cut['source_name']} -> {node_cut['target_name']}: "
                f"cut_size={node_cut['cut_size']} | sample_nodes={node_names}"
            )
            print(
                f"  [Facility Edge-Cut] {edge_cut['source_name']} -> {edge_cut['target_name']}: "
                f"cut_size={edge_cut['cut_size']} transitions"
            )

    # 3. Single facility-to-facility shortest lead-time trace
    src_node = "PUBLIC_SITE:76590d507653__DELIVERED"
    dst_node = "PUBLIC_SITE:6c6083f949bf__DELIVERED"
    if src_node in G_master and dst_node in G_master:
        try:
            total_days, path = compute_shortest_lead_time_path(G_master, src_node, dst_node)
            print(f"\nMinimum Lead-Time Path ({src_node} -> {dst_node}): {total_days} days")
            for step in path:
                print(f"  -> {step} ({G_master.nodes[step].get('entity_name', step)})")
        except Exception as exc:
            print(f"\nNo direct path found between {src_node} and {dst_node}: {exc}")

    # 4. Full end-to-end GPU critical-path lead time (including TSMC alias mapping)
    if bom_data:
        final_facility_id = anchor_node.split("__")[0]
        gpu_lead_time = compute_gpu_critical_path_lead_time(
            G_master,
            bom_data,
            vendor_data=vendor_data,
            final_assembly_facility_id=final_facility_id,
            root_bom_id="0",
        )

        print("\n=== Shortest End-to-End GPU Build Lead Time (Critical Path) ===")
        print(f"Final Assembly Plant: {gpu_lead_time['facility_name']} ({gpu_lead_time['facility_id']})")
        print(f"Total Minimum Critical-Path Lead Time: {gpu_lead_time['days']} days")
        print(f"Final Assembly Time: {gpu_lead_time['own_manufacturing_days']} days")

        print("\nParallel Direct Inputs to Final GPU Assembly (Sorted Slowest -> Fastest):")
        for branch in gpu_lead_time["all_resolved_inputs"]:
            print(
                f"  - {branch['name']}: {branch['days']} days "
                f"(supplier: {branch['supplier_name']} [{branch['supplier_facility_id']}], "
                f"upstream+mfg: {branch['upstream_and_mfg_days']}d, transit: {branch['logistics_transit_days']}d)"
            )

        print("\nFull Recursive Critical-Path Bottleneck Chain:")
        print_critical_path_chain(gpu_lead_time)

    # 5. Visualize local state-transition neighborhoods
    tsmc_fab18 = "BASE:TSMC_FAB18__DELIVERED"
    if tsmc_fab18 in G_master:
        tsmc_sub = extract_ego_supply_subgraph(
            G_master, center_node=tsmc_fab18, upstream_hops=2, downstream_hops=2, max_nodes=25
        )
        plot_left_to_right(
            tsmc_sub,
            title="TSMC Fab 18 State-Transition & Hub Neighborhood",
            highlight_node=tsmc_fab18,
            save_path="tsmc_fab18_state_neighborhood.png",
        )

    if anchor_node in G_master:
        msi_sub = extract_ego_supply_subgraph(
            G_master, center_node=anchor_node, upstream_hops=3, downstream_hops=1, max_nodes=25
        )
        plot_left_to_right(
            msi_sub,
            title="MSI Shenzhen Inbound Hub-to-Facility State Transitions",
            highlight_node=anchor_node,
            save_path="msi_shenzhen_state_neighborhood.png",
        )


def analyze_vendor_network() -> None:
    print("\n=== Vendor Supply Chain Network ===")
    vendor_data = load_json_relative("merged_vendor_supply_chain_network.json")
    G_vendor = build_supply_graph(vendor_data, preserve_weights=False)
    anchor_oem = find_root_node(G_vendor, vendor_data)
    summary = analyze_graph(G_vendor, anchor_oem, compute_betweenness=True)
    print(
        f"Anchor OEM: {anchor_oem} | Vendors: {summary['nodes']} | "
        f"Directed Edges: {summary['edges']} | DAG: {summary['is_dag']}"
    )


def main() -> None:
    analyze_vendor_network()
    analyze_master_state_graph()


if __name__ == "__main__":
    main()
