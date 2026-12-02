# Supply-chain
Here is the graph construction our supply chain project.

Structure of this repo:
Folder - data: contains the segmented supply chain visualizations (by component part, by vendor, by coordinates)
Folder - code: contains all the code: defined operations file
 and execution file 
## Weighted travel-time graph (branch `travel-time-weights`)

Rebuilds the master state graph with every edge weighted in days, ties it to the
reviewed parts list, and checks that lead-time, min-cut and Monte Carlo analyses run.

```
pip install -r requirements.txt
python Code/build_master_graph.py      # ~15 min first run (sea routes), then cached
python Code/check_analysis_ready.py --runs 200
```

**Allowed movements:** facility to nearest hub by road, hub to hub of the same type
(air to air, sea to sea), hub to facility by road. Each facility uses its 3 nearest
airports and 3 nearest seaports from `update/full_supply_chain_nearest_hubs_updated.csv`.

**Weights** (every edge has `weight_days` = likely, plus `min_days` / `max_days` for
Monte Carlo; parameters and citations in `Data/master_graph/travel_time_assumptions.csv`):

| Edge | Likely formula | Range drivers |
| --- | --- | --- |
| Road facility <-> hub | great-circle km x 1.3 detour / 60 km/h, 10 h driving per day, + 0.25 d handling | detour 1.15-1.5, 45-70 km/h, 9-11 h/day |
| Air hub -> hub | km x 1.05 / 800 km/h + 1 d handling | 700-900 km/h, 0.5-2 d |
| Sea hub -> hub | searoute sea km / 16 kn + 3.5 d waiting for a weekly sailing | 14-18 kn, 0-7 d wait |
| Airport dwell | 1.5 d | 0.5-3 d |
| Seaport dwell | 5 d | 2.7-10 d |
| Manufacturing | tier value from `manufacturing_time_edges.json` | x0.75 to x1.5 |

Sites in the raw-material extraction and metals-refining tiers ship by sea only.

**Outputs:** `Data/master_graph/` (nodes, core edges, gzipped air and sea hub edges,
sea-distance cache, assumptions, metadata) and `Data/analysis/readiness_check.json`.

**Code:**
- `Code/travel_times.py` holds the assumptions and leg-time formulas.
- `Code/build_master_graph.py` builds the graph.
- `Code/supply_model.py` provides fast site-to-site Dijkstra, BOM lead time, critical path and the site supply graph.
- `Code/check_analysis_ready.py` is the smoke test for all three analyses.
