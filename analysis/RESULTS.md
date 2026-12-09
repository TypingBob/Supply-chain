# Part 1 results (v2): random facility and hub failures

Numbers for the paper. Model and assumptions: [README.md](README.md).

## Setup in one paragraph

We run the Monte Carlo on the full weighted master graph: 565 facilities and 1,053
transport hubs (525 airports, 528 seaports), each with two states, joined by 561,436
weighted edges. In each trial every facility and hub fails independently with
probability *f* ∈ {0.5%, 1%, 2%} (1,000 trials per rate, seed 7). A failed node loses
both of its states, so its inbound transport, its processing/manufacturing edge and
its outbound transport are all removed. We then recompute the fastest routes and the
end-to-end GPU lead time (transport + manufacturing). The no-failure baseline is
**296.4 days** (249.0 days manufacturing + 47.4 days transport on the critical path).

**Assumption.** We apply the same failure chance (0.5%, 1% or 2%) to every facility
and hub because there is no industry data on outage rates for individual sites in the
GPU supply chain. Low rates are realistic because most facilities in this supply
chain are run by reputable management teams that actively seek to reduce risk.

## Headline numbers

| Failure rate *f* | Facilities lost (mean) | Hubs lost (mean) | Edges removed (mean) | P(GPU buildable) [95% CI] | Mean added days if buildable | 95th pct added days | Max added days |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.5% | 2.8 | 5.2 | 5,564 | **72.7%** [69.9, 75.5] | +0.3 | +0.03 | +30.3 |
| 1% | 5.6 | 10.5 | 11,092 | **50.8%** [47.7, 53.9] | +0.4 | +0.09 | +29.7 |
| 2% | 11.3 | 20.8 | 21,975 | **29.4%** [26.6, 32.2] | +1.2 | +2.6 | +32.1 |

"Added days" = the GPU lead time in that trial minus the 296.4-day baseline.

## Key findings

1. **A GPU becomes unbuildable quickly.** Losing just 1% of nodes at random gives a
   coin-flip chance (51%) that no GPU can be made at all; at 2% the chance of still
   building one is 29%.
2. **64 single-point-of-failure facilities drive almost all of it.** Killing each of
   the 565 facilities alone, 64 stop GPU production by themselves (each is the only
   modelled source of some input; 22 in the US, 15 in Japan, 4 in China, 3 each in
   South Korea, Germany and Taiwan). The chance that none of them is hit, (1 − *f*)^64,
   is 72.6% / 52.6% / 27.5%, which matches the Monte Carlo (72.7% / 50.8% / 29.4%).
   Over 99% of failed trials had at least one of these 64 killed.
3. **Hubs and redundancy absorb the rest.** Although hub losses remove ~98% of the
   deleted edges (air/sea legs), they almost never stop production: every site has
   3 nearby airports and 3 nearby seaports, consistent with Part 2 (no single hub
   closure stops production).
4. **When a GPU can still be built, it is barely slower.** The mean slowdown is
   0.3–1.2 days. Only 5% / 10% / 22% of buildable trials are slower at all. The rare
   large delays (+25 to +32 days) come from losing one of two sites on the critical
   path that have a much slower backup: AGC's EUV mask blank plant (+29.5 days alone)
   and ExxonMobil Baytown (+25.1 days alone).
5. **Compared with v1.** P(buildable) is close to v1 (74% / 53% / 30%) but for a
   different reason. In v1, 122 placeholder "atomic" vendor sites acted as single
   points of failure; v2 uses real sites and hubs, and the risk now comes from 64
   named facilities. v1's 249-day baseline was manufacturing only; v2 adds 47.4 days
   of transport.

## Single points of failure (selected)

TSMC Fab 18 (GPU die), Amkor Incheon (packaged GPU), PC Partner Dongguan (PCB
assembly), MSI Shenzhen (final card), Texas Instruments RFAB (RGB controller), Nuvoton
Hsinchu (microcontroller die), Monolithic Power Systems Chengdu (VRM power stage,
fan driver IC), Covestro Leverkusen (coating resin, PC/ABS shroud resin), Denka Omuta
(alumina and silica fillers), MP Materials Mountain Pass (rare-earth ore). Full list:
`outputs/kill_summary.json → single_facility_knockout.spof_list`.

## Figures

- `figures/kill_p_buildable.png`: P(buildable) by rate, v1 vs v2.
- `figures/kill_spof_explains_failures.png`: Monte Carlo against (1 − *f*)^64.
- `figures/kill_added_days.png`: distribution of added days when still buildable.
