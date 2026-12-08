"""
Run Part 1 (v2): random facility + hub kills on the weighted master graph.

    python run_kill_analysis.py              # 1000 trials per rate (about 10 min on 4 cores)
    python run_kill_analysis.py --trials 50  # quick check

Writes outputs/*.csv|json and figures/*.png.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from multiprocessing import Pool

import numpy as np

from kill_model import EDGE_TYPES, FIG, OUT, RATES, SEED, TRIALS, KillModel

_M: KillModel | None = None


def _init():
    global _M
    _M = KillModel()


def _trial(args):
    rate, t = args
    m = _M
    rng = np.random.default_rng([SEED, int(round(rate * 10000)), t])
    dead = rng.random(len(m.entities)) < rate
    r = m.evaluate(dead)
    dead_fac = np.where(dead[: m.n_fac])[0]
    dead_hub = np.where(dead[m.n_fac:])[0]
    return {
        "rate": rate,
        "trial": t,
        "facilities_killed": len(dead_fac),
        "bom_facilities_killed": int(m.bom_sites[dead_fac].sum()),
        "hubs_killed": len(dead_hub),
        **{f"removed_{k}": v for k, v in r["removed"].items()},
        "edges_removed": sum(r["removed"].values()),
        "buildable": r["buildable"],
        "lead_time_days": None if r["lead_time_days"] is None else round(r["lead_time_days"], 3),
        "added_days": None if r["added_days"] is None else round(r["added_days"], 3),
        "root_causes": "; ".join(r["root_causes"]),
        "killed_facility_ids": "; ".join(m.entities[i] for i in dead_fac),
        "killed_hub_ids": "; ".join(m.entities[m.n_fac + i] for i in dead_hub),
    }


def _single(i):
    m = _M
    dead = np.zeros(len(m.entities), bool)
    dead[i] = True
    r = m.evaluate(dead)
    e = m.entities[i]
    return {
        "facility_id": e,
        "facility_name": m.name[e],
        "country": m.country[e],
        "makes_bom_component": bool(m.bom_sites[i]),
        "buildable": r["buildable"],
        "lead_time_days": None if r["lead_time_days"] is None else round(r["lead_time_days"], 3),
        "added_days": None if r["added_days"] is None else round(r["added_days"], 3),
        "root_causes": "; ".join(r["root_causes"]),
    }


def verify_kill_rule(m: KillModel) -> dict:
    """Kill one facility and one hub; confirm both states are fully cut off."""
    out = {}
    fac = "PUBLIC_SITE:5e13562482aa"  # TSMC Fab 18 (on the critical path)
    hub = next(h for h in m.hubs if m.kind[h] == "airport" and "Shenzhen" in m.name[h])
    for ent in (fac, hub):
        dead = np.zeros(len(m.entities), bool)
        dead[m.ent_index[ent]] = True
        keep, dead_sites, removed = m.kill(dead)
        i = m.ent_index[ent]
        touching = (m.edge_src_ent == i) | (m.edge_dst_ent == i)
        states = sorted({m.tg.node_ids[k] for k in np.r_[m.tg.src[touching], m.tg.dst[touching]]
                         if m.tg.node_ids[k].startswith(ent + "__")})
        rec = {
            "entity": ent,
            "name": m.name[ent],
            "kind": m.kind[ent],
            "states_killed": states,
            "edges_touching_entity": int(touching.sum()) + (1 if i < m.n_fac else 0),
            "edges_removed_by_type": removed,
            "edges_left_touching_entity": int((keep & touching).sum()),
        }
        if i < m.n_fac:
            res = m.evaluate(dead)["_res"]
            rec["components_still_made_at_site"] = [c for c, r in res["ready"].items() if np.isfinite(r[i])]
        assert rec["edges_left_touching_entity"] == 0
        out[m.kind[ent]] = rec
    return out


def summarise(rows: list[dict], base: float) -> list[dict]:
    out = []
    for rate in sorted({r["rate"] for r in rows}):
        rs = [r for r in rows if r["rate"] == rate]
        n = len(rs)
        ok = [r for r in rs if r["buildable"]]
        p = len(ok) / n
        add = np.array([r["added_days"] for r in ok]) if ok else np.array([np.nan])
        lt = np.array([r["lead_time_days"] for r in ok]) if ok else np.array([np.nan])
        causes = Counter(c for r in rs if not r["buildable"] for c in r["root_causes"].split("; ") if c)
        out.append({
            "failure_rate": rate,
            "trials": n,
            "mean_facilities_killed": round(np.mean([r["facilities_killed"] for r in rs]), 2),
            "mean_bom_facilities_killed": round(np.mean([r["bom_facilities_killed"] for r in rs]), 2),
            "mean_hubs_killed": round(np.mean([r["hubs_killed"] for r in rs]), 2),
            "mean_edges_removed": round(np.mean([r["edges_removed"] for r in rs]), 1),
            **{f"mean_removed_{t}": round(np.mean([r[f"removed_{t}"] for r in rs]), 1) for t in EDGE_TYPES},
            "p_buildable": round(p, 4),
            "p_buildable_ci95_low": round(max(0.0, p - 1.96 * np.sqrt(p * (1 - p) / n)), 4),
            "p_buildable_ci95_high": round(min(1.0, p + 1.96 * np.sqrt(p * (1 - p) / n)), 4),
            "baseline_lead_time_days": round(base, 2),
            "lead_time_mean_if_buildable": round(float(np.nanmean(lt)), 2),
            "added_days_mean_if_buildable": round(float(np.nanmean(add)), 2),
            "added_days_median_if_buildable": round(float(np.nanmedian(add)), 2),
            "added_days_p95_if_buildable": round(float(np.nanpercentile(add, 95)), 2),
            "added_days_max_if_buildable": round(float(np.nanmax(add)), 2),
            "p_slower_if_buildable": round(float(np.mean(add > 0.01)), 4) if ok else None,
            "top_failure_causes": [[c, k] for c, k in causes.most_common(10)],
        })
    return out


def facility_risk(rows: list[dict], rate: float) -> list[dict]:
    """P(not buildable | facility killed) at one rate, from the Monte Carlo draws."""
    rs = [r for r in rows if r["rate"] == rate]
    killed, failed = Counter(), Counter()
    for r in rs:
        for f in filter(None, r["killed_facility_ids"].split("; ")):
            killed[f] += 1
            failed[f] += not r["buildable"]
    return [{"facility_id": f, "times_killed": k, "times_gpu_failed": failed[f],
             "p_fail_given_killed": round(failed[f] / k, 3)} for f, k in killed.items()]


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=TRIALS)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)

    t0 = time.time()
    m = KillModel()
    base = m.baseline_breakdown()
    check = verify_kill_rule(m)
    print(f"baseline {base['baseline_lead_time_days']} d "
          f"(mfg {base['critical_path_manufacturing_days']} + transport {base['critical_path_transport_days']})")

    with Pool(args.workers, initializer=_init) as pool:
        single = pool.map(_single, range(m.n_fac), chunksize=8)
        print(f"single-facility knockouts done ({time.time() - t0:.0f}s)")
        jobs = [(r, t) for r in RATES for t in range(args.trials)]
        rows = pool.map(_trial, jobs, chunksize=10)
    print(f"Monte Carlo done ({time.time() - t0:.0f}s)")

    summary = summarise(rows, m.base_total)
    spofs = sorted([s for s in single if not s["buildable"]], key=lambda s: s["facility_name"])
    slow = sorted([s for s in single if s["buildable"] and s["added_days"] > 0.01],
                  key=lambda s: -s["added_days"])

    # How much of the failure is explained by single-point-of-failure facilities?
    spof_ids = {s["facility_id"] for s in spofs}
    for s in summary:
        rs = [r for r in rows if r["rate"] == s["failure_rate"]]
        hit = [bool(spof_ids & set(r["killed_facility_ids"].split("; "))) for r in rs]
        fails = [not r["buildable"] for r in rs]
        n_fail = sum(fails)
        s["share_of_failures_with_a_spof_killed"] = round(
            sum(h and f for h, f in zip(hit, fails)) / n_fail, 4) if n_fail else None
        s["p_buildable_if_no_spof_killed"] = round(
            sum((not h) and (not f) for h, f in zip(hit, fails)) / max(1, sum(not h for h in hit)), 4)
        s["p_no_spof_killed_analytic"] = round((1 - s["failure_rate"]) ** len(spof_ids), 4)

    write_csv(OUT / "kill_trials.csv", rows)
    write_csv(OUT / "kill_summary.csv", [{k: (json.dumps(v) if isinstance(v, list) else v)
                                         for k, v in s.items()} for s in summary])
    write_csv(OUT / "single_facility_knockout.csv", single)
    risk = sorted(facility_risk(rows, 0.01), key=lambda r: (-r["p_fail_given_killed"], -r["times_killed"]))
    for r in risk:
        r["facility_name"] = m.name[r["facility_id"]]
    write_csv(OUT / "facility_risk_at_1pct.csv", risk)

    inventory = {
        "graph": "Data/master_graph/master_supply_chain_graph_weighted.json.gz",
        "state_nodes": len(m.tg.node_ids),
        "edges": len(m.tg.edges) + len(m.tg.mfg_days),
        "entities_at_risk": len(m.entities),
        "facilities": m.n_fac,
        "facilities_making_bom_components": int(m.bom_sites.sum()),
        "airports": sum(m.kind[h] == "airport" for h in m.hubs),
        "seaports": sum(m.kind[h] == "seaport" for h in m.hubs),
        "bom_components_total": len(m.bom.nodes),
        "bom_components_with_sites": len(m.bom.sites),
        "v1_scope_for_comparison": {
            "bom_nodes": 198, "facilities": 429, "of_which_placeholder_atomic": 122, "hubs": 0,
            "kill_removed": "process edge only (no transport edges)",
            "baseline_lead_time_days": 249.0,
            "baseline_definition": "manufacturing (process) edges only",
        },
    }
    result = {
        "inventory": inventory,
        "baseline": base,
        "kill_rule": ("One draw per facility/hub at rate f. A killed entity loses both states "
                      "(DELIVERED and READY_TO_SHIP / READY_TO_SENT_OUT): inbound transport, "
                      "its process (manufacturing or customs/dwell) edge, and outbound transport. "
                      "Hubs also lose every air/sea leg in or out. Weights are not changed."),
        "kill_rule_check": check,
        "failure_rate_assumption": (
            "Each facility and hub fails independently with the same probability f in "
            "{0.5%, 1%, 2%}. No industry-wide data on facility outage rates for the GPU "
            "supply chain exists, so one uniform rate is applied to every node. Low rates "
            "are realistic because most facilities in the GPU supply chain are run by "
            "reputable management teams that actively reduce operational risk."),
        "seed": SEED,
        "trials_per_rate": args.trials,
        "single_facility_knockout": {
            "facilities_tested": len(single),
            "single_points_of_failure": len(spofs),
            "spof_list": [[s["facility_name"], s["country"], s["root_causes"]] for s in spofs],
            "facilities_that_slow_gpu": len(slow),
            "top_slowdowns": [[s["facility_name"], s["added_days"]] for s in slow[:15]],
        },
        "monte_carlo": summary,
    }
    with open(OUT / "kill_summary.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)

    import plots
    plots.make_all(result, rows, single)
    print(json.dumps(summary, indent=1, default=str))
    print(f"SPOFs: {len(spofs)}; done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
