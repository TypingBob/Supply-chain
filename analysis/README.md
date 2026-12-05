# GPU Supply-Chain Disruption Analysis

Facility-disruption Monte Carlo on the reviewed GPU supply graph.

**Kill facilities, not vendors.** A vendor is the company; a facility is the
site (or an `ATOMIC:{provider}` stand-in when no site is documented).

## Kill rule (this baseline)

> Kill facility at random: remove all process edges  
> `DELIVERED → READY_TO_SHIP` / `READY_TO_SENT_OUT` for that facility.

That is **keep/remove only**. Facility kill does **not** alter edge weights.
Weight changes belong to **edge percolation** (deferred).

Also: the killed facility is dropped from BOM supply options (same event).

## Folder layout

```text
analysis/
  README.md
  config.py
  graph_scope.py            <- BOM scope + facility process edges
  shock_model.py            <- facility kill (remove process edges)
  plots.py
  run_facility_analysis.py
  figures/
  outputs/
```

## Quick start

```bash
cd analysis
pip install -r requirements.txt
python3 run_facility_analysis.py --quick
python3 run_facility_analysis.py --trials 1000
```

## What this baseline does

1. Scope ~198-node BOM graph (kept dependency relationships).
2. Attach facilities as supply options (real sites + atomic stand-ins).
3. Attach process edges from `update/manufacturing_time_edges.json`
   (atomic facilities get a synthetic `DELIVERED→READY_TO_SHIP` edge).
4. Monte Carlo at facility fail rate `f`:
   - kill ⇒ remove that facility’s process edges
   - buildable iff every required BOM node still has ≥1 living facility
   - lead time uses **original** process-edge weights (no alter on kill)
5. Sweep `f ∈ {0.0025, 0.005, 0.01, 0.02, 0.03}`.

## Model rules

| Topic | Rule |
|---|---|
| Shock unit | **Facility** (not vendor company) |
| Kill | Remove all `DELIVERED→READY_*` process edges for that facility |
| Weight alter on kill | **None** |
| Buildable | Every required node keeps ≥1 living facility |
| Lead time | Baseline CP from original weights; kill does not change weights |
| SPOF | Facility that uniquely covers a required node |

Invariant: **facility dead ⟺ all of its process edges removed.**

## Deferred (edge percolation / extras)

Not in this push (keep baseline simple):

- Destroy/alter transport edges (sea–sea, air–air, facility–hub)
- Airport / seaport node shutdowns
- Manufacturing delay factors that increase process-edge weights
- Weather slowdowns that increase travel lead time

Those are the layer that should **alter or kill edges by route class**.

## Outputs

| Path | Contents |
|---|---|
| `outputs/facility_grid.csv` | P(buildable), edges removed, etc. vs `f` |
| `outputs/facility_summary.json` | Inventory + default + sweep |
| `outputs/default_uncovered_nodes.csv` | Nodes that break the GPU path |
| `outputs/default_spof_facilities.csv` | Residual SPOF facilities |
| `figures/facility_rate_curves.png` | Buildability + edges removed |
| `figures/failure_nodes.png` / `spof_facilities.png` | Failure / SPOF ranks |

## Interpretation

Structural fragility under facility keep/remove shocks — not a calibrated
outage forecast.
