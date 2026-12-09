"""
Part 3: manufacturing edge percolation on the weighted master graph.

Part 1 (v2, ../analysis) is node percolation: a failed facility or hub loses every
edge touching it. Here only manufacturing edges fail. Each of the 565 facilities'
process edge (DELIVERED -> READY_TO_SHIP, edge type `manufacturing_time`) is removed
independently with probability f. Every transport edge, every hub and every
customs/dwell edge stays. A facility whose process edge is cut can still receive and
forward goods, but it can no longer make anything.

Lead time, BOM logic and the 296.4-day baseline are reused from Part 1 v2
(analysis/kill_model.py -> Code/supply_model.py): the BOM recursion over the
unchanged site-to-site transport matrix, with the cut sites' manufacturing removed.

Draws are paired with Part 1 v2: the same seed and the same random stream over all
1,618 entities, keeping only the facility draws. So at 0.5/1/2% each edge trial cuts
exactly the facilities that the matching v2 node trial killed, minus the hubs.

    python edge_percolation.py               # 1000 trials per rate
    python edge_percolation.py --trials 100  # quick check
    python edge_percolation.py --no-node     # skip the extra node runs at 3% and 5%
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "analysis"))

from kill_model import SEED, KillModel, root_causes  # noqa: E402

OUT = HERE / "outputs"
FIG = HERE / "figures"
V2_OUT = REPO / "analysis" / "outputs"

EDGE_RATES = (0.005, 0.01, 0.02, 0.03, 0.05, 0.10)
V2_RATES = (0.005, 0.01, 0.02)          # node results already in analysis/outputs
NODE_EXTRA_RATES = (0.03, 0.05)          # node runs added here for the side-by-side
TRIALS = 1000

_M: KillModel | None = None


def _init():
    global _M
    _M = KillModel()


def draw(m: KillModel, rate: float, t: int) -> np.ndarray:
    """Same stream as analysis/run_kill_analysis.py::_trial (paired draws)."""
    rng = np.random.default_rng([SEED, int(round(rate * 10000)), t])
    return rng.random(len(m.entities)) < rate


def evaluate_edge(m: KillModel, cut: np.ndarray) -> dict:
    """cut: bool mask over the 565 facilities whose process edge is removed."""
    if not cut.any():
        res = m.base
    else:
        res = m.bom.lead_time(m.T0, m.mfg, dead_sites=cut)  # transport matrix unchanged
    total = float(res["total"])
    ok = np.isfinite(total)
    return {"buildable": bool(ok),
            "lead_time_days": total if ok else None,
            "added_days": total - m.base_total if ok else None,
            "root_causes": root_causes(m, res) if not ok else []}


def _r(x):
    return None if x is None else round(x, 3)


def _edge_trial(args):
    rate, t = args
    m = _M
    cut = draw(m, rate, t)[: m.n_fac]
    r = evaluate_edge(m, cut)
    ids = np.where(cut)[0]
    return {"model": "edge", "rate": rate, "trial": t,
            "process_edges_cut": len(ids), "bom_process_edges_cut": int(m.bom_sites[ids].sum()),
            "hubs_killed": 0, "buildable": r["buildable"],
            "lead_time_days": _r(r["lead_time_days"]), "added_days": _r(r["added_days"]),
            "root_causes": "; ".join(r["root_causes"]),
            "cut_facility_ids": "; ".join(m.entities[i] for i in ids)}


def _node_trial(args):
    rate, t = args
    m = _M
    dead = draw(m, rate, t)
    r = m.evaluate(dead)
    ids = np.where(dead[: m.n_fac])[0]
    return {"model": "node", "rate": rate, "trial": t,
            "process_edges_cut": len(ids), "bom_process_edges_cut": int(m.bom_sites[ids].sum()),
            "hubs_killed": int(dead[m.n_fac:].sum()), "buildable": r["buildable"],
            "lead_time_days": _r(r["lead_time_days"]), "added_days": _r(r["added_days"]),
            "root_causes": "; ".join(r["root_causes"]),
            "cut_facility_ids": "; ".join(m.entities[i] for i in ids)}


def _single(i):
    m = _M
    cut = np.zeros(m.n_fac, bool)
    cut[i] = True
    r = evaluate_edge(m, cut)
    e = m.entities[i]
    return {"facility_id": e, "facility_name": m.name[e], "country": m.country[e],
            "makes_bom_component": bool(m.bom_sites[i]), "buildable": r["buildable"],
            "added_days": _r(r["added_days"]), "root_causes": "; ".join(r["root_causes"])}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def summarise(rows: list[dict], base: float, spof_ids: set[str]) -> dict:
    rs = rows
    n = len(rs)
    k = sum(r["buildable"] for r in rs)
    add = np.array([r["added_days"] for r in rs if r["buildable"]], float)
    lo, hi = wilson(k, n)
    fails = [not r["buildable"] for r in rs]
    hit = [bool(spof_ids & set(filter(None, r["cut_facility_ids"].split("; ")))) for r in rs]
    rate = rs[0]["rate"]
    have = add.size > 0
    return {
        "model": rs[0]["model"], "failure_rate": rate, "trials": n,
        "mean_process_edges_cut": round(np.mean([r["process_edges_cut"] for r in rs]), 2),
        "mean_hubs_killed": round(np.mean([r["hubs_killed"] for r in rs]), 2),
        "buildable_trials": k,
        "p_buildable": round(k / n, 4),
        "p_buildable_ci95_low": round(lo, 4), "p_buildable_ci95_high": round(hi, 4),
        "p_no_spof_hit_analytic": round((1 - rate) ** len(spof_ids), 4),
        "share_of_failures_with_a_spof_cut": round(sum(h and f for h, f in zip(hit, fails)) / max(1, sum(fails)), 4),
        "baseline_lead_time_days": round(base, 2),
        "added_days_mean_if_buildable": round(float(add.mean()), 2) if have else None,
        "added_days_ci95_halfwidth": round(float(1.96 * add.std(ddof=1) / np.sqrt(add.size)), 2) if add.size > 1 else None,
        "added_days_median_if_buildable": round(float(np.median(add)), 2) if have else None,
        "added_days_p95_if_buildable": round(float(np.percentile(add, 95)), 2) if have else None,
        "added_days_max_if_buildable": round(float(add.max()), 2) if have else None,
        "p_slower_if_buildable": round(float(np.mean(add > 0.01)), 4) if have else None,
    }


def load_v2_trials() -> list[dict]:
    out = []
    with open(V2_OUT / "kill_trials.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            b = r["buildable"] == "True"
            out.append({"model": "node", "rate": float(r["rate"]), "trial": int(r["trial"]),
                        "process_edges_cut": int(r["facilities_killed"]),
                        "bom_process_edges_cut": int(r["bom_facilities_killed"]),
                        "hubs_killed": int(r["hubs_killed"]), "buildable": b,
                        "lead_time_days": float(r["lead_time_days"]) if b else None,
                        "added_days": float(r["added_days"]) if b else None,
                        "root_causes": r["root_causes"], "cut_facility_ids": r["killed_facility_ids"]})
    return out


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=TRIALS)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-node", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    FIG.mkdir(exist_ok=True)
    t0 = time.time()
    m = KillModel()
    print(f"baseline {m.base_total:.2f} d")

    with Pool(args.workers, initializer=_init) as pool:
        single = pool.map(_single, range(m.n_fac), chunksize=8)
        print(f"single process-edge cuts done ({time.time() - t0:.0f}s)")
        edge = pool.map(_edge_trial, [(r, t) for r in EDGE_RATES for t in range(args.trials)], chunksize=20)
        print(f"edge Monte Carlo done ({time.time() - t0:.0f}s)")
        node_new = [] if args.no_node else pool.map(
            _node_trial, [(r, t) for r in NODE_EXTRA_RATES for t in range(args.trials)], chunksize=10)
        print(f"node Monte Carlo at {NODE_EXTRA_RATES} done ({time.time() - t0:.0f}s)")

    node = [r for r in load_v2_trials() if r["trial"] < args.trials] + node_new

    # Paired-draw check: edge trials cut exactly the facilities v2 killed.
    v2 = {(r["rate"], r["trial"]): r["cut_facility_ids"] for r in node}
    mism = sum(1 for r in edge if (r["rate"], r["trial"]) in v2 and v2[(r["rate"], r["trial"])] != r["cut_facility_ids"])
    paired = sum(1 for r in edge if (r["rate"], r["trial"]) in v2)
    print(f"paired-draw check: {paired - mism}/{paired} trials cut the same facilities as v2")
    assert mism == 0

    spofs = [s for s in single if not s["buildable"]]
    spof_ids = {s["facility_id"] for s in spofs}
    summary = []
    for model, rows in (("edge", edge), ("node", node)):
        for rate in sorted({r["rate"] for r in rows}):
            summary.append(summarise([r for r in rows if r["rate"] == rate], m.base_total, spof_ids))

    # Paired comparison: in how many trials do edge and node disagree on buildability?
    edge_by = {(r["rate"], r["trial"]): r for r in edge}
    paired_diff = {}
    for r in node:
        e = edge_by.get((r["rate"], r["trial"]))
        if e is None:
            continue
        d = paired_diff.setdefault(r["rate"], {"trials": 0, "edge_ok_node_fail": 0, "edge_fail_node_ok": 0,
                                                "both_ok_node_slower": 0})
        d["trials"] += 1
        d["edge_ok_node_fail"] += e["buildable"] and not r["buildable"]
        d["edge_fail_node_ok"] += (not e["buildable"]) and r["buildable"]
        d["both_ok_node_slower"] += bool(e["buildable"] and r["buildable"] and r["added_days"] > e["added_days"] + 0.01)

    write_csv(OUT / "edge_trials.csv", edge)
    if node_new:
        write_csv(OUT / "node_trials_3_5pct.csv", node_new)
    write_csv(OUT / "edge_vs_node_summary.csv", summary)
    write_csv(OUT / "single_process_edge_cut.csv", single)
    result = {
        "graph": "Data/master_graph/master_supply_chain_graph_weighted.json.gz",
        "facilities": m.n_fac, "hubs": len(m.hubs),
        "baseline_lead_time_days": round(m.base_total, 2),
        "edge_rule": ("Each facility's DELIVERED -> READY_TO_SHIP manufacturing_time edge is removed "
                      "independently with probability f. All transport, hub and customs/dwell edges stay."),
        "node_rule": "Part 1 v2: each facility and hub fails with probability f and loses every edge touching it.",
        "seed": SEED, "trials_per_rate": args.trials,
        "paired_draw_check": f"{paired - mism}/{paired} edge trials cut the same facilities as the matching node trial",
        "ci_method": "Wilson score 95% interval for P(buildable); normal 95% interval for mean added days",
        "single_process_edge_cut": {
            "facilities_tested": len(single), "single_points_of_failure": len(spofs),
            "facilities_that_slow_gpu": sum(1 for s in single if s["buildable"] and s["added_days"] > 0.01),
            "top_slowdowns": [[s["facility_name"], s["added_days"]] for s in
                              sorted((s for s in single if s["buildable"]), key=lambda s: -s["added_days"])[:10]],
        },
        "summary": summary,
        "paired_differences": paired_diff,
    }
    with open(OUT / "edge_summary.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    import plot
    plot.make(result)
    for s in summary:
        print(s["model"], s["failure_rate"], s["p_buildable"], (s["p_buildable_ci95_low"], s["p_buildable_ci95_high"]),
              s["added_days_mean_if_buildable"], s["added_days_p95_if_buildable"], s["added_days_max_if_buildable"])
    print(json.dumps(paired_diff, indent=1))
    print(f"SPOFs: {len(spofs)}; done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
