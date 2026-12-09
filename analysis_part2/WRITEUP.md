# Part 2: transport, hub and manufacturing-delay disruption

**Bottom line.** The transport network is robust to scattered damage but fragile to
three things: losing air freight, a country being cut off, and slower wafer fabs.
No single airport or seaport stops GPU production. The worst one adds 2.6 days.
Production still works with about 5% of hubs failing at random. But grounding air
freight adds **185 days** to the 296-day baseline. Cutting off any one of 11
countries makes the GPU impossible to build. And manufacturing sets most of the lead
time: 249 of the 296 days on the critical path are factory time, and 47 are
transport.

## Where this fits

| | Part 1 (teammate, `analysis/`) | Part 2 (this folder) |
| --- | --- | --- |
| What breaks | Facilities (factories, mines) | Airports, seaports, road/air/sea legs, factory speed |
| Graph | Weighted master graph: 565 facilities + 1,053 hubs (v2 rerun; v1 used a 198-node BOM) | Weighted travel-time master graph (3,236 nodes, 561,436 edges) tied to the same BOM |
| Question | Can a GPU still be built? | Can it still be built, and **how many extra days** does it take? |
| Baseline lead time | 296.4 days (v2, transport + process; v1 used 249 days, process edges only) | 296.4 days (249 manufacturing + 47.4 transport on the critical path) |

Part 1's first version listed three items as deferred: transport edges that are
destroyed or slowed, airport and seaport shutdowns, and manufacturing delays. Part 2
covers all three. Part 1 v1 reported a 249-day baseline from process edges only; that is
exactly the manufacturing share of our critical path. Part 1 has since been rerun on
this same master graph (`../analysis/`), so both parts now share the 296.4-day
transport + process baseline.

## Shared setup (all steps)

**Model.** Every site has a `DELIVERED` and a `READY_TO_SHIP` state. Goods move from a
site to one of its 3 nearest airports or 3 nearest seaports by road. They then pass
hub dwell (customs), take an air leg to another airport or a sea leg to another
seaport, pass dwell again, and go by road to the buying site. Sites that mine or refine
metals ship by sea only. `Code/supply_model.py` runs Dijkstra from every site to get a
565 × 565 matrix of the fastest site-to-site times. It then walks the BOM to get the
earliest finish time of every part at every site that makes it. All of a part's inputs
are needed (AND). For a material family, any one member will do (OR). For each input,
the fastest-finishing supplier is chosen.

**What every scenario reports**

- **Buildable?** Whether a finished card can still be made at all (a finite lead time).
- **Added days.** How many extra days it takes to build one GPU in a scenario,
  compared with the normal case where nothing is broken. It is the scenario's
  end-to-end GPU lead time minus the 296.4-day baseline. For example, closing
  Shenzhen airport raises the lead time from 296.4 to 299.0 days, so added days
  = +2.6. Zero means no delay. It is only defined when the GPU is still buildable;
  if it isn't, the scenario counts as "not buildable" instead.
- **Supply links broken.** We count 4,484 real supplier→buyer pairs: a site that makes
  input *i* and a site that makes a part using *i*. This is how many of those have no
  route left.
- **Mean added days per link.** The network-wide slowdown, beyond the one critical chain.
- **First parts lost.** When the GPU can't be built, the parts that fail first. These
  are parts whose own inputs are fine but which can no longer be made or delivered.

**Baseline critical path (296.4 days):** natural gas (ExxonMobil Baytown) → ethylene
(LyondellBasell Channelview) → ion-exchange resin (LANXESS Leverkusen) → ultrapure
water (Kurita Kumamoto) → sulfuric acid (Olin Niagara Falls) → photoacid generators
(San-Apro Kyoto) → photoresist (Kempur, China) → **GPU die (TSMC Fab 18, 112 days)** →
package assembly and test (Tongfu Xiamen) → packaged GPU (Amkor Incheon) → PCB
assembly (PC Partner Dongguan) → finished card (MSI Shenzhen).

---

## Step 1: Which airports, seaports and countries matter?

**Motivation.** Part 1 found the factories that are single points of failure. Step 1
asks the same thing for logistics. If one hub closes, or one country is cut off
from world trade, does production stop or just slow down?

**Method.**
- *1a, single hub:* close each of the 1,053 hubs (525 airports and 528 seaports) one at
  a time by removing every edge that touches it. Then rerun Dijkstra and the BOM.
  That is 1,053 full runs, about 15 minutes.
- *1b, country cut off:* for each country, remove every air and sea leg between its
  hubs and foreign hubs. Domestic legs stay, so its factories still supply each other.
  Foreign sites can't use its hubs to leave or enter the country. This models an
  embargo, blockade or border closure, not a factory shutdown.

**Result.**

![Step 1a](figures/step1_top_hubs.png)

- **1a.** None of the 1,053 hub closures stops GPU production. Only 7 change the GPU
  lead time at all. The largest is **Shenzhen Bao'an Airport, +2.6 days**: it serves
  25 sites, including the final card and PCB assembly plants. Next is Kumamoto Airport
  at +0.09 days. Across the whole network, no single closure adds more than 0.011 days
  per link on average. The worst hit to any one link is about +14 days, at Tokyo
  Haneda and Shinshu-Matsumoto, for a few Japanese suppliers.
- **1b.** Cutting off any one of **11 countries makes the GPU impossible to build**:
  the United States, Japan, China, South Korea, Taiwan, Canada, Australia, Germany,
  Italy, the United Kingdom and Peru. In every other country the lead time does not
  change at all (+0 days).

![Step 1b](figures/step1_country_hubs.png)

Examples of parts lost first when a country is cut off (`outputs/step1_country_hubs.csv`):

| Country cut off | Sites in it | Examples of parts lost first |
| --- | --- | --- |
| Taiwan | 26 | Bare GPU die (TSMC Fab 18), Nuvoton microcontroller die, polyimide-enamelled magnet wire (Taya Tainan) |
| South Korea | 27 | Packaged and tested GPU (Amkor Incheon), sputtering targets, tungsten powder |
| Japan | 101 | Copper-clad FR-4 laminate, dry-film photoresist, oxygen-free copper, alumina |
| Australia | 11 | Copper and copper cathode, alumina, FR-4 prepreg |
| Peru | 2 | Refined tin (feeding solder, the VRM power stage and the microcontroller) |
| Italy | 4 | Ceria abrasive, copper alloy strip, card backplate |

**Interpretation.**
- *Hubs are redundant; countries are not.* Each site can reach 6 hubs, and any airport
  can fly to any other. So when a hub closes, freight moves to the next-nearest one,
  a few hours further by road. That is why single closures barely register.
- *The danger is single sourcing by country.* A country matters when it holds the
  only site for some input. The result is all-or-nothing: either another country
  makes the input at once, or the GPU cannot be built. Lead time never just
  "slows a bit".
- *Small countries can be critical.* Peru (refined tin) and Italy (ceria, copper
  alloy) each have 2–4 sites in our data, but they are the only sources we found
  for those inputs. As in Part 1, some of these are gaps in our research rather than
  real monopolies. These are the first inputs to check for a second source.
- *Model caveat.* There are no capacity limits. Moving all of Shenzhen's air
  freight to Guangzhou costs only the extra road time. In reality, the airports
  that take over would get congested.

---

## Step 2: Random hub failures

**Motivation.** This is the transport-layer twin of Part 1's facility Monte Carlo.
It asks: if hubs fail at random, for example from weather, strikes or local
outages, at what failure rate does the network stop being able to build a GPU? Using
the same "P(buildable) vs failure rate" curve lets you put the two parts side by side.

**Method.** At each rate f = 1, 2, 5, 10, 15 and 20%, run 200 trials (1,200 in all,
seed 168). In each trial, every hub fails independently with probability f, and all
its edges are removed. Factories and manufacturing times are untouched. For each
trial, record whether a GPU is buildable, the added days, and the links broken.

**Result.**

![Step 2](figures/step2_hub_rate.png)

| Hub failure rate | Hubs down (mean) | P(buildable) | Added days when buildable (median / 95th pct) | Supply links broken (mean) |
| --- | --- | --- | --- | --- |
| 1% | 10 | 0.99 | 0.00 / 0.00 | 0.2 |
| 2% | 21 | 0.995 | 0.00 / 0.05 | 1.0 |
| 5% | 53 | 0.97 | 0.00 / 0.13 | 1.6 |
| 10% | 106 | 0.69 | 0.01 / 2.6 | 15 |
| 15% | 158 | 0.58 | 0.04 / 2.7 | 37 |
| 20% | 211 | 0.28 | 0.08 / 17 | 78 |

In the 300 trials where the GPU could not be built, the parts lost first were mostly
late-stage parts made at a single site. The most common were PCB assembly (only PC
Partner Dongguan; 120 trials), the RGB lighting control circuit (only TI Richardson;
90), RGB LEDs (65), and the packaged and tested GPU (only Amkor Incheon; 62). Per-trial
detail is in `outputs/step2_trials.csv`.

**Interpretation.**
- *Far more tolerant than factories.* In Part 1, with 1% of facilities failing, a GPU
  can be built only 53% of the time. With 1% of hubs failing, it can still be built 99%
  of the time. To get down to about 50% buildable, roughly 15% of all hubs must fail,
  over 150 at once.
- *The network either delivers or fails.* In trials where a GPU can still be built,
  the delay is almost always under 3 days. Production stops when a single-source site
  loses its **3 nearest seaports**. Many inputs are ores, metals or other raw
  materials that can only travel by sea. A site that needs one of them, and whose 3
  seaports are all down, can no longer get it, even though its airports still work.
  We checked this directly: closing just the 3 seaports of PC Partner Dongguan,
  Amkor Incheon or TI Richardson stops GPU production, while closing their 3
  airports does not. Part 1 found the same weakness, single-source sites, through
  factory loss instead of logistics.
- *For the report:* to protect GPU supply, focus on factory redundancy (Part 1) before
  hub redundancy. The one cheap logistics fix is to give single-source sites a
  fallback seaport further away.

---

## Step 3: Random route closures and delays

**Motivation.** Part 1 kept edges either on or off and left "destroy / alter" for
later. Step 3 does both to the routes themselves. Some routes disappear (a lane
suspended, a road cut). Others stay open but get slower (storms, congestion, a slow
customs process).

**Method.** At each rate p = 5, 10, 20 and 30%, run 100 trials (seed 168).
- *3a, destroy:* every transport leg (road, air or sea) is removed with probability p.
- *3b, alter:* every leg and every hub dwell edge is slowed with probability p, by a
  factor drawn uniformly from 1.5× to 3×.

**Result.**

![Step 3](figures/step3_routes.png)

| p | Destroy: P(buildable) | Destroy: added days when buildable (median / p95) | Alter: P(buildable) | Alter: added days (median / p95) |
| --- | --- | --- | --- | --- |
| 5% | 0.94 | 0.02 / 2.5 | 1.00 | 0.02 / 0.5 |
| 10% | 0.63 | 0.05 / 2.6 | 1.00 | 0.16 / 2.0 |
| 20% | 0.15 | 0.14 / 27.8 | 1.00 | 0.73 / 4.0 |
| 30% | 0.00 | – | 1.00 | 1.83 / 5.6 |

In the 228 destroy trials where the GPU could not be built, the same single-site parts
failed first: PCB assembly (81 trials), the packaged GPU (75), RGB LEDs (69), the RGB
control circuit (65) and the VRM power stage (60).

**Interpretation.**
- *Delays are absorbed, closures are not.* Even with 30% of all routes running 1.5–3×
  slower, the GPU is late by under 2 days in a typical trial and under 6 days in the
  worst 5%. That is because Dijkstra reroutes around the slow legs. Removing routes
  is different. At 10% removed, production fails in about a third of trials, and
  at 30% it always fails.
- *Why closures fail:* road legs are the bottleneck. Hub-to-hub links are a complete
  graph with hundreds of alternatives. But each site has only 3 road legs to seaports
  each way. Sea-only inputs (ores and metals) can only use those 3. If all 3 are
  lost for a single-source site, such as the only PCB assembly plant, the GPU cannot
  be built. A destroyed road leg has no
  detour in this model.
- *Model caveat:* rerouting here is instant and free. In practice, shippers take
  days to rebook, so these delays are a lower bound.

---

## Step 4: Manufacturing delays and what sets the lead time

**Motivation.** This is Part 1's third deferred item. It also checks how much our
estimated times drive the answer. If factory times dominate the lead time, then our
assumed transport speeds matter less, and the tier times in
`manufacturing_time_edges.json` matter more.

**Method.**
- *4a, layers:* make every manufacturing time 25% longer, then every transport time,
  then both.
- *4b, tiers:* make one manufacturing tier at a time 50% slower, and also 25% faster.
- *4c, slack:* for each of the 565 sites, find by binary search how many days its
  manufacturing can slip before the GPU lead time moves. This is the critical-path
  "float". These runs reuse the baseline transport matrix and take 17 seconds in all.

**Result.**

| 4a. Scenario | GPU lead time | Added days |
| --- | --- | --- |
| Baseline | 296.4 | 0 |
| Manufacturing +25% | 358.6 | **+62.3** |
| Transport +25% | 308.2 | +11.8 |
| Both +25% | 370.4 | +74.1 |

![Step 4b](figures/step4_tiers.png)

| 4b. Tier | Sites | +50% slower | 25% faster |
| --- | --- | --- | --- |
| Front-end wafer fab | 65 | +56.0 d | −28.0 d |
| Specialty chemicals and materials | 117 | +24.0 d | −12.0 d |
| Back-end packaging and substrates | 35 | +21.0 d | −10.5 d |
| General industrial manufacturing | 136 | +15.0 d | −7.5 d |
| PCB and electronics assembly | 38 | +5.0 d | −2.5 d |
| Raw material extraction | 97 | +3.5 d | −1.75 d |
| Metals refining | 59 | 0 | 0 |
| Thermal / electromechanical | 18 | 0 | 0 |

![Step 4c](figures/step4_slack.png)

- **4c.** 12 sites have zero slack. Any delay at 9 of them passes straight through to
  the GPU: if one is 30 days late, the GPU is 25 to 30 days late. These 9 are TSMC Fab
  18, Amkor Incheon, PC Partner Dongguan, MSI Shenzhen, LyondellBasell Channelview,
  LANXESS Leverkusen, San-Apro Kyoto, Kurita Kumamoto and ExxonMobil Baytown. The other
  3 are Olin Niagara Falls, Kempur and Tongfu Xiamen. They are on the critical path,
  but a near-identical backup takes over almost immediately (+0 to 0.1 days for a
  30-day delay). Only 71 of 565 sites have any finite slack. For the other 494, no
  delay up to a year changes the GPU lead time: either another site can replace them,
  or their part is not needed. Aramco Fadhili is the closest to becoming critical,
  with 12.6 days of slack.

**Interpretation.**
- *The lead time is manufacturing-driven.* A 25% change in factory times moves the
  lead time about 5 times as much as a 25% change in transport. This is because
  manufacturing is 249 of the 296 critical-path days. So the speed and detour
  assumptions in `travel_time_assumptions.csv` matter less than the tier times. The
  priority for better data is the manufacturing tiers, especially wafer fab and
  specialty chemicals.
- *Wafer fab is the lever.* TSMC Fab 18's 112 days (from the SIA 12–20 week range) is
  38% of the whole lead time. Running it at the slow end (140 days) or the fast end
  (84 days) moves the lead time by ±28 days.
- *Metals and thermal parts have slack.* Slowing those tiers by 50% changes nothing.
  Their chains finish long before the die is ready.
- *Where to put buffer stock.* Inventory helps most where slack is zero and a delay
  passes straight through. Those are the 9 sites listed above, which also matches
  Part 1's single-point-of-failure logic.

---

## Step 5: Named scenarios

**Motivation.** Random failures show how robust the network is in general. Named
scenarios turn that into concrete, reportable stories, each tied to a real-world
event. Factories keep running in all of them, so every effect comes from transport.

**Method.** One deterministic run per scenario, at likely weights:

| Scenario | What changes |
| --- | --- |
| Air freight grounded | All air legs removed; road and sea only (like the 2020 collapse of passenger-belly cargo) |
| Global port congestion | Seaport dwell ×3 (5 → 15 days) and sea legs +25% (like the 2021 container crisis) |
| Air grounded + port congestion | Both together |
| East Asia hub congestion | Airport and seaport dwell ×3 in China, Taiwan, Korea, Japan and Hong Kong |
| Taiwan sea blockade | Taiwan's international sea legs removed; its airports still work |
| Taiwan cut off | Taiwan's international air and sea legs removed |
| 10 busiest hubs closed | The 10 hubs serving the most sites (Haneda, Narita, Shenzhen Bao'an, Ibaraki, Cheongju, Wuxi Sunan Shuofang, Nagoya Komaki, Shanghai Hongqiao, Taichung, Taicang port) |

**Result.**

![Step 5](figures/step5_scenarios.png)

| Scenario | Buildable | Added GPU days | Mean added days per link | Transport days on critical path |
| --- | --- | --- | --- | --- |
| Baseline | yes | 0 | 0 | 47.4 |
| Air freight grounded | yes | **+184.9** | +16.2 | 232.2 |
| Global port congestion | yes | +14.0 | +9.1 | 93.3 |
| Air grounded + port congestion | yes | **+398.1** | +40.9 | 445.4 |
| East Asia hub congestion | yes | +31.1 | +3.7 | 78.4 |
| Taiwan sea blockade | **no** | – | – | – |
| Taiwan cut off | **no** | – | – | – |
| 10 busiest hubs closed | yes | +2.6 | +1.0 | 47.4 |

Parts lost first:
- **Taiwan sea blockade:** magnet wire (Taya Tainan), the Nuvoton microcontroller die,
  and the PCB assembly that depends on them. The GPU die itself survives, because its
  inputs can still arrive by air.
- **Taiwan cut off:** also the bare GPU die (TSMC Fab 18).

**Interpretation.**
- *Air freight carries the lead time.* Without it, the lead time goes from 296 to
  481 days. The critical path has about a dozen shipping legs, and each one goes from about
  4–5 days by air to about 15–20 days by sea once port dwell is included. This is the
  biggest number in Part 2. It is also the clearest case of the factory-stock
  assumption flagged earlier: the model has no inventory, so every leg's transit time
  adds up in series. Real plants hold weeks of stock, which would absorb much of
  this. So read +185 days as an upper bound on what pure transit adds.
- *Congestion costs weeks, not months.* Port congestion like 2021 adds 14 days.
  Congestion across East Asia adds 31 days, because the die, packaging and assembly
  steps all pass through East Asian hubs.
- *Taiwan matters even without a fab outage.* A sea blockade alone stops production.
  This is not because of the GPU die. It is because Taiwanese plants that need
  bulk metals, which can't fly, are the only sources of the magnet wire and
  microcontroller die. A full cut-off also strands TSMC's dies. This adds a
  transport-only version of the Taiwan result to Part 1's factory-kill view.
- *Big hubs are not the weak point.* Closing the 10 busiest hubs at once adds only 2.6
  days, which again shows that hub redundancy is high.

---

## Limitations

- **No capacity.** Rerouted freight is never slowed by congestion at the hubs that
  take it over (Steps 1–3 understate delays).
- **No inventory.** Lead time is from raw material to finished card with no safety
  stock, so transport shocks (Step 5) are upper bounds.
- **Instant rerouting.** Shippers are assumed to switch to the best remaining route at once.
- **Data gaps look like monopolies.** Several single-country failures (for example Peru
  for tin, Italy for ceria) come from finding only one source. Check these before
  reporting them as real chokepoints.
- **Sea routes are fixed.** Canal or strait closures (Suez, Panama, Malacca) would need
  sea distances recomputed with `searoute` restrictions. This is a natural next step.
- **Road legs only reach the 3 nearest hubs of each type.** This makes the road layer
  the thinnest part of the network (Step 3), partly by construction.

## Reproduce

```bash
pip install -r requirements.txt
cd analysis_part2
python step1_hub_knockout.py           # ~15 min (1,053 hub closures + country cut-offs)
python step2_random_hub_failures.py    # ~15 min (1,200 trials)
python step3_route_disruption.py       # ~12 min (800 trials)
python step4_manufacturing_sensitivity.py   # ~20 s
python step5_named_scenarios.py        # ~15 s (reads step 1's CSV)
```

All outputs are in `outputs/`, and all figures are in `figures/`. Every random step uses
seed 168.
