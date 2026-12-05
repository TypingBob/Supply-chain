# Part 2: transport, hub and manufacturing-delay disruption

Part 1 (`../analysis/`) removes facilities. Part 2 keeps every facility running and
breaks or slows what connects them, on the weighted travel-time graph
(`../Data/master_graph`, via `../Code/supply_model.py`). It covers the three items
Part 1 deferred: hub shutdowns, route destroy/alter, and manufacturing delays.
Every scenario reports whether a GPU can still be built, and if so the added lead time
against the 296.4-day baseline.

**Full write-up (motivation, method, result, interpretation per step): [WRITEUP.md](WRITEUP.md)**

| Step | Script | Question |
| --- | --- | --- |
| 1 | `step1_hub_knockout.py` | Which single airport/seaport, or which country cut off from international freight, hurts most? |
| 2 | `step2_random_hub_failures.py` | At what random hub failure rate does production break? |
| 3 | `step3_route_disruption.py` | What if routes are destroyed, or just slowed (x1.5–3)? |
| 4 | `step4_manufacturing_sensitivity.py` | Does manufacturing or transport set the lead time, and which sites have zero slack? |
| 5 | `step5_named_scenarios.py` | Air freight grounded, port congestion, Taiwan blockade, busiest hubs closed |

`common.py` loads the graph once and defines the shared metrics. Outputs go to
`outputs/` (CSV/JSON) and `figures/` (PNG). Random steps use seed 168.

```bash
pip install -r ../requirements.txt
python step1_hub_knockout.py && python step2_random_hub_failures.py && \
python step3_route_disruption.py && python step4_manufacturing_sensitivity.py && \
python step5_named_scenarios.py
```
