# Network statistics of the master supply chain graph

Paper-ready figures (300 dpi PNG + vector PDF) and a summary table for
`master_supply_chain_graph_weighted.json`, computed on the **entity graph**
(both states of each facility / hub merged into one node, parallel edges
collapsed keeping the fastest `weight_days`).

| File | Content |
|---|---|
| `summary_table.md/.png/.pdf` | Size, density, degree, reciprocity, assortativity, components, clustering, path lengths, top nodes |
| `figures/fig1_composition` | Nodes by type, facilities by type, edges by type/mode |
| `figures/fig2_degree_distribution` | Degree distribution, facility and hub access degree |
| `figures/fig3_centrality_top_nodes` | Top 15 by PageRank and weighted betweenness |
| `figures/fig4_centrality_distributions` | PageRank / betweenness CCDFs |
| `figures/fig5_clustering` | Local clustering |
| `figures/fig6_path_lengths` | Hop distances and fastest door-to-door days |
| `figures/fig7_geographic_layout` | World map, hubs sized by facilities served |
| `figures/fig8_facilities_by_country` | Top 15 countries |
| `top_nodes_centrality.csv` | Top 50 nodes by PageRank with degree and betweenness |

Regenerate (needs `igraph`, `matplotlib`, `numpy`, `cartopy`):

```
python network_stats/network_stats.py path/to/master_supply_chain_graph_weighted.zip network_stats_out
```

The script writes all files flat into the output folder.
