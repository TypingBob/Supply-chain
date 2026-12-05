# Supply-chain

GPU supply-chain graph construction and **facility disruption** baseline analysis.

## Repo layout

```text
Data/      <- core BOM / vendor JSON inputs
Code/      <- graph construction helpers (graph_ops, runner)
update/    <- reviewed structure, facilities, manufacturing times, hubs
analysis/  <- facility Monte Carlo baseline (inspect this for disruption results)
```

## Disruption baseline (`analysis/`)

**Kill facilities (not vendors).** Killing a facility removes all of its
`DELIVERED → READY_TO_SHIP` process edges (keep/remove only — no weight alter)
and drops it from supply options. Monte Carlo measures GPU buildability under
facility failure rate `f`.

Edge-weight delays and transport destroy/alter are deferred to edge percolation.

```bash
cd analysis
pip install -r requirements.txt
python3 run_facility_analysis.py --quick
python3 run_facility_analysis.py --trials 1000
```

See [`analysis/README.md`](analysis/README.md) for model rules and outputs.

Precomputed figures/CSVs are under `analysis/figures/` and `analysis/outputs/`.
