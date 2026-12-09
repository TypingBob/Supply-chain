| Statistic (entity graph) | Value |
|---|---|
| Nodes (entities) | 1,618 |
| facilities / seaports / airports | 565 / 528 / 525 |
| Directed edges (collapsed) | 559,818 |
| Stored state-graph nodes / edges | 3,236 / 561,436 |
| Density m / n(n−1) | 0.2140 |
| Mean in-degree (= mean out-degree) | 346.0 |
| Max in-degree / max out-degree | 552 / 552 |
| Median in+out degree: facility / hub | 12 / 1056 |
| Reciprocity | 1.0000 |
| Degree assortativity (undirected) | -0.0188 |
| Weakly / strongly connected components | 1 / 1 |
| Average clustering coefficient | 0.7830 |
| Transitivity (global) | 0.9884 |
| Mean shortest path (hops, undirected) | 2.116 |
| Diameter (undirected / directed) | 3 / 3 |
| Facility→facility hops: mean / max | 2.98 / 3 |
| Door-to-door days, fastest: med / mean / max | 5.0 / 5.0 / 9.8 |
| Top PageRank node | Tokyo Haneda International Airport |
| Top betweenness node (weighted) | Tokyo Haneda International Airport |

Entity graph: both states of each facility / hub merged into one node, parallel edges collapsed (fastest `weight_days` kept), self-loops dropped. Betweenness uses fastest-time routes (weight = days). See `graph_stats/graph_stats.md` for the SNAP-style table.
