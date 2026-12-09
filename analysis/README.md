# Part 1 (v2): random facility and hub kills on the master graph

Monte Carlo on the weighted master graph (`../Data/master_graph`): every facility
and every hub can fail, and each scenario reports whether a GPU can still be built
and, if so, how many extra days it takes. This replaces the first version, which is
kept in `legacy_v1/` for comparison.

**Results for the paper: [RESULTS.md](RESULTS.md).**

## What changed from v1 (teammate calibration notes)

| | v1 (`legacy_v1/`) | v2 (this folder) |
| --- | --- | --- |
| Graph | Reviewed structure: 198 BOM **component** nodes reachable from the GPU root, 429 supplier facilities (122 of them placeholder `ATOMIC:` sites for vendors with no known site). No hubs. | Master graph: 3,236 state nodes = **565 facilities + 1,053 hubs** (525 airports, 528 seaports), 561,436 weighted edges. Tied to the same reviewed BOM (189 components with known sites). |
| What can fail | 429 facilities | All 1,618 facilities and hubs |
| Kill rule | Removed only the facility's `DELIVERED → READY_TO_SHIP` process edge | Removes **both states**: inbound transport, the process edge and outbound transport (hubs also lose dwell and all air/sea legs) |
| Baseline lead time | 249 days, process edges only | **296.4 days, transport + process** (249.0 manufacturing + 47.4 transport on the critical path) |
| Failure rates | 0.25%–3% | 0.5%, 1%, 2% (1,000 trials each) |

So "198 nodes" in v1 meant BOM components (parts and materials), not facilities or hubs.

## Kill rule

One independent draw per entity at rate *f*. A killed entity loses **both** of its
states, i.e. every edge touching either node is removed:

| Entity | States | Edges removed |
| --- | --- | --- |
| Facility | `DELIVERED`, `READY_TO_SHIP` | `hub_to_facility_delivery` (inbound), `manufacturing_time` (process), `facility_to_hub_outbound` (outbound) |
| Hub | `DELIVERED`, `READY_TO_SENT_OUT` | road legs to/from facilities, `customs_and_dwell_time`, every `hub_to_hub_transfer` air/sea leg in or out |

Hitting either state therefore kills both. Weights are not changed: edges are only
kept or removed. `outputs/kill_summary.json → kill_rule_check` verifies this on TSMC
Fab 18 (11 edges removed: 5 in, 1 process, 5 out; 0 left) and Shenzhen Bao'an Airport
(1,099 edges removed; 0 left).

## Lead time

Same model as Part 2 (`../Code/supply_model.py`): Dijkstra over the surviving
transport edges gives the fastest site-to-site time, and the BOM recursion adds each
site's manufacturing days (all inputs needed, any one member of a material family is
enough, fastest supplier chosen). The total is transport + process edges.
Teammate's `compute_gpu_critical_path_lead_time` (branch `Robby---BFS`) gives 305.4
days on the same master graph; the 9-day gap comes from its different BOM file and
name-based facility matching (e.g. it routes the GPU die through TSMC Advanced Backend
Fab 5 with several 45-day steps). Both are transport + process; we use 296.4 so Part 1
and Part 2 share one baseline.

## Assumption: failure rates

Every facility and hub fails independently with the same probability *f* = 0.5%, 1%
or 2%. There is no industry-wide data on outage rates for individual sites in the
GPU supply chain, so one uniform rate is applied to all nodes. Low single-digit rates
are realistic because most facilities in the GPU supply chain are run by reputable
management teams that actively work to reduce operational risk. *f* is the chance a
facility or hub is lost as a whole (either state hit kills both).

## Run

```bash
pip install -r ../requirements.txt
python3 run_kill_analysis.py              # 1000 trials per rate, ~10 min on 4 cores
python3 run_kill_analysis.py --trials 50  # quick check
python3 plots.py                          # redraw figures from outputs/
```

## Files

| File | Contents |
| --- | --- |
| `kill_model.py` | Kill rule, lead-time evaluation, baseline breakdown |
| `run_kill_analysis.py` | Single-facility knockouts + Monte Carlo, writes outputs |
| `plots.py` | Figures |
| `outputs/kill_summary.json` | Inventory, baseline critical path, kill-rule check, assumption, SPOF list, Monte Carlo summary |
| `outputs/kill_summary.csv` | One row per failure rate |
| `outputs/kill_trials.csv` | Every trial: what was killed, edges removed by type, buildable, lead time, added days, first components lost |
| `outputs/single_facility_knockout.csv` | Each of the 565 facilities killed alone |
| `outputs/facility_risk_at_1pct.csv` | P(GPU not buildable given facility killed) at 1% |
| `figures/kill_p_buildable.png` | P(buildable) by rate, v1 vs v2 |
| `figures/kill_spof_explains_failures.png` | Monte Carlo vs (1 − f)^64 |
| `figures/kill_added_days.png` | Added days when still buildable |
