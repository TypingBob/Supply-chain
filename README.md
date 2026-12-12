# General Structure:
Final code and work are in the folders called Code, analysis, analysis_part2, network_stats, part3_edge_percolation. Data analysis on the structure of the network, in terms of the basic graph statistics, we will be using Tian's code or the network_stats folder. For structural analysis sections, Robby's code was used to analyze Pagerank, Betweenness Centrality, and Max-Flow/Min-Cut. Robby's code is in Code folder with files runner_final and graph_ops_final.

# AI Usage:
Data construction: used Gemini and Claude to help compile the necessary nodes, edges, and edge weights of manufacturing facilities, components, vendors from reputable sources (BOM wiki, company public filings and websites, and thinktank reports) to help build out a master supply chain graph, with help of Gemini for the weights of the graph.

Robby: Used Gemini to help with formulating a graph from the Json to a usable graph for networkx. Used Gemini for result visualization and graph visualization. Was helped by Gemini on how to implement pagerank on unweighted edges when edges are weighted by a lead time.

**AI usage (Tina):** I used Claude (Anthropic) as an assistant on my parts of the project. It helped me:
- find and check data sources for facility locations and suppliers
- write and debug Python code for the lead-time analysis (Dijkstra shipping times, the BOM recursion, slack, and the disruption scenarios) and for the network statistics
- proofread the report and slides against our data

I chose the methods, scenarios and assumptions, reviewed and edited the outputs, and checked that the results made sense. I'm responsible for the final content.

Data creation for the supply chain is in the Data folder
# Supply-chain

GPU supply-chain graph construction and **facility disruption** baseline analysis.

## Repo layout

```text
Data/      <- core BOM / vendor JSON inputs
Code/      <- graph construction helpers (graph_ops, runner)
update/    <- reviewed structure, facilities, manufacturing times, hubs
analysis/  <- Part 1: facility + hub kill Monte Carlo on the master graph
analysis_part2/ <- Part 2: hub, route and manufacturing-delay disruption on the weighted graph
Data/master_graph/ <- weighted travel-time master graph (from the travel-time-weights branch)
```

## Part 1: facility and hub kills (`analysis/`)

Runs on the weighted master graph (`Data/master_graph`): all 565 facilities and
1,053 hubs (525 airports, 528 seaports) can fail. A killed facility or hub loses
both of its states, so its inbound transport, its process edge and its outbound
transport are all removed. Lead time counts transport + process edges (296.4-day
baseline, same model as Part 2). Monte Carlo at failure rates 0.5%, 1% and 2%.

```bash
pip install -r requirements.txt
cd analysis && python3 run_kill_analysis.py --trials 1000
```

See [`analysis/README.md`](analysis/README.md) for the model, assumptions and results.
The first version (198-node BOM, process edges only) is kept in `analysis/legacy_v1/`.

## Part 2: transport and hub disruption (`analysis_part2/`)

Runs on the weighted travel-time graph (`Data/master_graph`, built by
`Code/build_master_graph.py`) and covers Part 1's deferred items: airport/seaport
shutdowns, route destroy/alter, and manufacturing delays. Each scenario reports
buildability and added GPU lead time (baseline 296.4 days). See
[`analysis_part2/WRITEUP.md`](analysis_part2/WRITEUP.md).

## Weighted travel-time graph (`Code/`, `Data/master_graph/`)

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

**Researched additions** (`Data/additions/`, every row cites a source in `raw_material_sources.csv`):

- `raw_material_sites.csv`: 26 producer sites for 11 inputs that had no site: iron ore, cobalt ore,
  nickel ore, potash, coking coal, dolomite/magnesite, arsenic ore, EUV mask blanks,
  polyisocyanate (MDI), polyol (Anderson Development, Adrian MI: Andur CMP-pad prepolymers)
  and electronic-grade hydrogen peroxide (Solvay-Shinkong JV, Tainan). Each row has company, coordinates (with a precision note, as most are
  town proxies, not mine gates), the producer evidence and figure, and source ids.
- `raw_material_nearest_hubs.csv`: 3 nearest airports and seaports per added site, from the
  OurAirports and World Port Index snapshots in tianliu11/gpu-supply-chain-database
  (`python Code/nearest_hubs_for_additions.py <that repo>/data/raw`).
- `manufacturing_time_overrides.csv`: TSMC Fab 18 wafer fabrication set to 84 / 112 / 140 days
  (12-20 weeks; SIA 2021), replacing the 10-day general tier value.
- `unmodelled_inputs.csv`: air, water and the anthraquinone working solution (recycled
  inside each hydrogen peroxide plant) are on-site inputs with no shipment.
  Every BOM input now has a site or an on-site treatment.

**Outputs:** `Data/master_graph/` (nodes, core edges, gzipped air and sea hub edges,
sea-distance cache, assumptions, metadata) and `Data/analysis/readiness_check.json`.

**Code:**
- `Code/travel_times.py` holds the assumptions and leg-time formulas.
- `Code/build_master_graph.py` builds the graph.
- `Code/supply_model.py` provides fast site-to-site Dijkstra, BOM lead time, critical path and the site supply graph.
- `Code/check_analysis_ready.py` is the smoke test for all three analyses.
