# Part 3: manufacturing edge percolation

Part 1 v2 (`../analysis`) is **node percolation**: a failed facility or hub loses every
edge touching it. This part is **manufacturing edge percolation**: only the facilities'
process edges fail, and every transport edge and hub stays.

**Write-up for the paper: [RESULTS.md](RESULTS.md).** Figure:
`figures/edge_vs_node_percolation.png` (and `.pdf`).

## Model

- Graph: the same weighted master graph as Part 1 v2 (565 facilities, 1,053 hubs,
  561,436 edges), the same BOM logic and the same 296.4-day baseline (transport +
  process), reused from `analysis/kill_model.py` and `Code/supply_model.py`.
- Edge rule: each facility's `DELIVERED → READY_TO_SHIP` edge (`manufacturing_time`)
  is removed independently with probability *f*. Transport edges
  (`hub_to_facility_delivery`, `facility_to_hub_outbound`, `hub_to_hub_transfer`) and
  hub `customs_and_dwell_time` edges are never removed. The site-to-site transport
  matrix therefore never changes; a cut facility simply cannot make its components.
  This is the v2 counterpart of `analysis/legacy_v1/shock_model.py`, which did the same
  on the older 429-facility graph.
- Rates: 0.5, 1, 2% (as in v2) plus 3, 5 and 10%; 1,000 trials each, seed 7.
- Paired draws: each edge trial uses the same random stream as the matching v2 node
  trial and keeps only the facility draws, so at the same rate and trial number both
  models lose exactly the same facilities; the node model also loses hubs. The script
  checks this (5,000/5,000 trials matched). Node results at 3% and 5% were run here
  with the unchanged v2 model so the comparison covers every rate.
- 95% intervals: Wilson score for P(buildable), normal interval for mean added days.

## Run

```bash
python3 edge_percolation.py               # ~6 min on 4 cores (the node runs at 3/5% take most of it)
python3 edge_percolation.py --no-node     # edge only, ~15 s
python3 plot.py                           # redraw the figure from outputs/
```

## Files

| File | Contents |
| --- | --- |
| `edge_percolation.py` | Edge rule, Monte Carlo, single-edge cuts, summary |
| `plot.py` | The one figure |
| `outputs/edge_vs_node_summary.csv` | One row per model and rate: P(buildable) with CI, added days (mean with CI, median, p95, max) |
| `outputs/edge_summary.json` | Same plus rules, paired-draw check, single-edge SPOF count, paired differences |
| `outputs/edge_trials.csv` | Every edge trial: edges cut, buildable, lead time, added days, root causes, cut facilities |
| `outputs/node_trials_3_5pct.csv` | Node trials at 3% and 5% (v2 model; 0.5–2% are in `analysis/outputs/kill_trials.csv`) |
| `outputs/single_process_edge_cut.csv` | Each of the 565 process edges cut alone |
