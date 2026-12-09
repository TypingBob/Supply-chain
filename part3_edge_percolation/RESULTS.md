# Part 3 results: manufacturing edge percolation

Numbers for the paper. Model details: [README.md](README.md).

## Setup in one paragraph

Node percolation (Part 1 v2) removes a failed facility or hub together with all of its
edges. To separate the effect of losing production from the effect of losing
transport, we also run **manufacturing edge percolation** on the same 565-facility
master graph: in each trial every facility's manufacturing (process) edge,
DELIVERED → READY_TO_SHIP, fails independently with probability *f*, while all
transport edges and all 1,053 airports and seaports stay intact. A facility whose
process edge fails can no longer make anything. We recompute the end-to-end GPU lead
time with the same BOM logic and the same 296.4-day baseline (249.0 days manufacturing
+ 47.4 days transport on the critical path), using 1,000 trials per rate. The draws are
paired with Part 1 v2: at a given rate and trial, both models lose exactly the same
facilities, and the node model also loses hubs.

## Headline numbers

| *f* | Process edges cut (mean) | P(buildable), edge [95% CI] | P(buildable), node [95% CI] | (1 − *f*)^64 | Mean added days, edge [95% CI] | Mean added days, node [95% CI] | Buildable trials that are slower, edge / node |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.5% | 2.8 | **72.9%** [70.1, 75.6] | 72.7% [69.9, 75.4] | 72.6% | +0.28 [0.07, 0.49] | +0.30 [0.09, 0.51] | 2.9% / 5.4% |
| 1% | 5.6 | **51.0%** [47.9, 54.1] | 50.8% [47.7, 53.9] | 52.6% | +0.33 [0.07, 0.59] | +0.35 [0.09, 0.61] | 4.7% / 10.2% |
| 2% | 11.3 | **29.4%** [26.7, 32.3] | 29.4% [26.7, 32.3] | 27.5% | +1.14 [0.51, 1.77] | +1.20 [0.56, 1.84] | 10.2% / 22.1% |
| 3% | 16.9 | **12.5%** [10.6, 14.7] | 12.2% [10.3, 14.4] | 14.2% | +1.59 [0.47, 2.71] | +1.72 [0.57, 2.87] | 19.2% / 33.6% |
| 5% | 28.0 | **2.2%** [1.5, 3.3] | 2.0% [1.3, 3.1] | 3.8% | +3.44 [−0.24, 7.12] (n = 22) | +3.81 [−0.21, 7.83] (n = 20) | 31.8% / 65.0% |
| 10% | 56.4 | **0.0%** [0, 0.4] | not run | 0.1% | none buildable | | |

"Added days" = GPU lead time in that trial minus the 296.4-day baseline, over trials
where a GPU can still be built (at 5% only ~20 trials are buildable, so that mean is noisy). Node 0.5–2% are the Part 1 v2 runs (same trials; CIs
recomputed with the Wilson method, which moves them by at most 0.1 point).

![Edge vs node percolation](figures/edge_vs_node_percolation.png)

## Key findings

1. **Losing manufacturing alone is as damaging as losing whole nodes.** P(buildable)
   under edge percolation is within 0.3 points of node percolation at every rate
   (73% / 51% / 29% / 12% / 2% at 0.5 / 1 / 2 / 3 / 5%), well inside the confidence
   intervals. At 10% no GPU can be built in any of 1,000 trials.
2. **The same 64 facilities set buildability.** Cutting each of the 565 process edges
   alone, 64 stop GPU production, the same 64 single points of failure as in node
   percolation. The chance none of them is hit, (1 − *f*)^64, tracks the Monte Carlo,
   and 99.8–100% of failed edge trials had at least one of them cut.
3. **Hubs add delay, not failure.** In the paired trials, node and edge percolation
   disagree on buildability in only 0–3 of 1,000 trials per rate (each time the node
   model failed and the edge model did not, because of lost hubs). What hub losses do
   add is small delay: about twice as many buildable trials are slower under node
   percolation (e.g. 22% vs 10% at 2%), but the mean added time differs by under half
   a day.
4. **When a GPU can still be built, it is barely slower.** Mean added time is +0.3 to
   +3.4 days. Only 6 process edges slow the GPU when cut alone; the large delays
   (+25 to +31 days) come from AGC's EUV mask blank plant (+29.5 days alone) and
   ExxonMobil Baytown (+25.1 days alone), which have much slower backups.
5. **Interpretation.** The supply chain's fragility comes from production capacity,
   not from logistics: the transport network (3 nearby airports and 3 nearby seaports
   per site) is redundant enough that removing hubs on top of facilities changes
   almost nothing. Edge percolation thus isolates the manufacturing component of
   node percolation and shows it accounts for essentially all of the loss.
