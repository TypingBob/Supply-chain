# GPU Supply-Chain Disruption Analysis

> **Superseded.** This is v1 (198-node BOM, process edges only). The current analysis is in `../` (see `../README.md`).

Facility-disruption Monte Carlo on the reviewed GPU supply graph.

**Kill facilities, not vendors.** Vendors are companies; facilities are sites
(or `ATOMIC:{provider}` when no site is documented).

## Kill rule

> Kill facility at random: remove all process edges  
> `DELIVERED → READY_TO_SHIP` (or `READY_TO_SENT_OUT`) for that facility.

Keep/remove only — **no edge-weight changes** on kill.  
The facility is also dropped from BOM supply options.

Weight changes belong to **edge percolation** (not in this baseline).

## Layout

```text
analysis/
  config.py                 paths + rates
  graph_scope.py            BOM scope + facility process edges
  shock_model.py            facility kill + Monte Carlo
  plots.py                  figures
  run_facility_analysis.py  CLI
  figures/  outputs/
```

## Run

```bash
cd analysis
pip install -r requirements.txt
python3 run_facility_analysis.py --quick
python3 run_facility_analysis.py --trials 1000
```

## Logic

1. Scope ~198-node BOM DAG from reviewed structure.
2. Attach facilities as supply options; load `DELIVERED→READY_*` process edges
   (synthetic edge for each atomic facility).
3. Each trial: kill facilities at rate `f` ⇒ remove their process edges.
4. Buildable iff every required BOM node still has ≥1 living facility.
5. Report P(buildable), edges removed, residual SPOFs, uncovering nodes.

`baseline_lead_time_days` (~249) is a **no-shock reference** from original
process-edge weights. This kill layer does not change lead time.

## Deferred

- Transport edge destroy/alter (storms, congestion, facility↔hub)
- Airport / seaport shutdowns
- Manufacturing delay factors that increase process-edge weights

## Outputs

| File | Contents |
|---|---|
| `outputs/facility_grid.csv` | Metrics vs `f` |
| `outputs/facility_summary.json` | Inventory + default + sweep |
| `outputs/default_uncovered_nodes.csv` | Nodes that break the path |
| `outputs/default_spof_facilities.csv` | Residual SPOF facilities |
| `figures/facility_rate_curves.png` | P(buildable) + edges removed |
