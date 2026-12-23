"""Step 4: choose the warehouses, compare with simple rules, and sweep every assumption."""
import itertools
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common import load_case
from ecomnet import network as net
from ecomnet import reroute
from ecomnet.settings import save_json

LARGEST = 8


def names(problem, plan):
    return [problem.places[w] for w in plan.open] if plan else None


def short(problem, plan):
    if plan is None:
        return {"warehouses": None}
    return {"warehouses": names(problem, plan), "count": len(plan.open),
            "cost_per_order": round(net.total_cost(problem, plan), 3),
            "share_in_time": round(net.service(problem, plan.serve), 4)}


def today_numbers(case, problem):
    """Today's network and the no-building option, weighted by the forecast like every plan."""
    share, today = problem.share, problem.detail["today"]
    fast = reroute.fast_seller_days(case.learn)
    code = {s: i for i, s in enumerate(problem.places)}
    weight = share[case.learn.to_state.map(code).to_numpy()]
    weight = weight / case.learn.groupby("to_state").to_state.transform("size").to_numpy()
    limit = case.assume["service_days"]
    freight = float((share * today["freight"]).sum())
    return {
        "today": {"cost_per_order": round(freight, 3), "avg_days": round(float((share * today["days"]).sum()), 3),
                  "share_in_time": round(float((share * today["within"]).sum()), 4),
                  "avg_km": round(float((share * today["km"]).sum()), 1)},
        "sellers_hand_over_in_one_day": {
            "cost_per_order": round(freight, 3), "avg_days": round(float((weight * fast).sum()), 3),
            "share_in_time": round(float((weight * (fast <= limit)).sum()), 4),
            "avg_km": round(float((share * today["km"]).sum()), 1)},
    }


def check_small_cases(cases=60, seed=11):
    """The solver against trying every assignment, on small random problems."""
    rng = np.random.default_rng(seed)
    same = infeasible = 0
    worst = 0.0
    for _ in range(cases):
        states, places = 5, 4
        problem = net.Problem(
            states=list(range(states)), places=list(range(places)), weekly_orders=rng.uniform(10, 100, states),
            order_cost=rng.uniform(10, 40, (states, places)), within=rng.uniform(0.1, 0.9, (states, places)),
            site_fee=rng.uniform(50, 3000), block_rent=rng.uniform(50, 2000), block_orders=rng.uniform(60, 250),
            headroom=1.0)
        target = rng.uniform(0.4, 0.75)
        count = int(rng.integers(1, 4)) if rng.random() < 0.5 else None
        solver, truth = net.solve(problem, count, target), net.brute_force(problem, count, target)
        if truth is None or solver is None:
            infeasible += truth is None and solver is None
            same += truth is None and solver is None
            continue
        gap = abs(net.running_cost(problem, solver) - net.running_cost(problem, truth))
        worst = max(worst, gap)
        same += gap < 1e-6
    return {"cases": cases, "same_answer": int(same), "of_which_no_plan_possible": int(infeasible),
            "largest_cost_gap": round(worst, 9)}


def check_full_case(problem, largest=4):
    """With plenty of space and no speed target, trying every set of cities gives the true best."""
    free = net.Problem(**{**problem.__dict__, "block_orders": 1e9})
    table = problem.share[:, None] * problem.order_cost
    out = []
    for count in range(1, largest + 1):
        sets = np.array(list(itertools.combinations(range(len(problem.places)), count)))
        cost = np.zeros(len(sets))
        for s in range(len(problem.states)):
            cost += table[s][sets].min(axis=1)
        truth = float(cost.min()) + count * (problem.site_fee + problem.block_rent) / problem.monthly_orders
        solver = net.running_cost(free, net.solve(free, count))
        out.append({"count": count, "sets_tried": len(sets), "gap": round(abs(solver - truth), 9)})
    return out


def compare_rules(case, multiple, runs=100, seed=5):
    """Greedy rule and local search against the integer programme under random assumptions.

    The stock term is switched off here, so the integer programme gives the true minimum.
    """
    rng = np.random.default_rng(seed)
    ranges = case.config["assumptions"]
    log = lambda low, high: float(np.exp(rng.uniform(np.log(low), np.log(high))))
    out = {"greedy": [], "local_search": []}
    same_sites = missed = 0
    for _ in range(runs):
        problem = case.problem(
            volume=log(1, 20),
            site_fee_month=log(ranges["site_fee_month"]["low"], ranges["site_fee_month"]["high"]),
            block_rent_month=log(ranges["block_rent_month"]["low"], ranges["block_rent_month"]["high"]),
            linehaul_per_tonne_km=log(ranges["linehaul_per_tonne_km"]["low"], ranges["linehaul_per_tonne_km"]["high"]),
            block_orders_week=log(ranges["block_orders_week"]["low"], ranges["block_orders_week"]["high"]),
            warehouse_dispatch_days=rng.uniform(0.5, 1.5))
        problem.stock_single = 0.0
        today = float((problem.share * problem.detail["today"]["within"]).sum())
        target = today * rng.uniform(1.4, 2.3)
        best = net.solve(problem, None, target)
        if best is None:
            continue
        exact = net.running_cost(problem, best)
        first = net.greedy(problem, target)
        if first is None:
            missed += 1
            continue
        second = net.local_search(problem, first, target)
        same_sites += set(first.open) == set(best.open)
        out["greedy"].append(net.running_cost(problem, first) / exact - 1)
        out["local_search"].append(net.running_cost(problem, second) / exact - 1)
    summary = {"cases_solved": len(out["greedy"]), "greedy_found_no_plan": missed, "greedy_same_cities": int(same_sites)}
    for key, gaps in out.items():
        gaps = np.array(gaps)
        summary[key] = {"same_cost": int((gaps < 1e-5).sum()), "average_gap": round(float(gaps.mean()), 5),
                        "largest_gap": round(float(gaps.max()), 5)}
    return summary


def swap_one_city(problem, plan, target, keep):
    """How much dearer the plan gets if one city is replaced (all other cities fixed)."""
    out = []
    best = net.total_cost(problem, plan)
    for w in plan.open:
        if problem.places[w] == keep:
            continue
        others = [v for v in plan.open if v != w]
        for new in range(len(problem.places)):
            if new in plan.open:
                continue
            other = net.assign_states(problem, others + [new], None)
            if other is None or len(other.open) != len(plan.open):
                continue
            out.append({"instead_of": problem.places[w], "city": problem.places[new],
                        "extra_cost": round(net.total_cost(problem, other) - best, 3),
                        "share_in_time": round(net.service(problem, other.serve), 4),
                        "meets_target": net.service(problem, other.serve) >= target})
    return sorted(out, key=lambda r: r["extra_cost"])


def pairs_that_can_meet(problem, target):
    """Every pair of cities whose fastest possible assignment reaches the speed target."""
    out = []
    for a, b in itertools.combinations(range(len(problem.places)), 2):
        fastest = float((problem.share * problem.within[:, [a, b]].max(axis=1)).sum())
        if fastest >= target:
            out.append({"cities": [problem.places[a], problem.places[b]], "fastest_share_in_time": round(fastest, 4)})
    return {"pairs_tried": len(problem.places) * (len(problem.places) - 1) // 2, "pairs_that_can": out}


def borderline_states(problem, plan):
    """Extra cost and speed per order if a state were moved to its second-cheapest open warehouse."""
    out = []
    for s, now in enumerate(plan.serve):
        others = [w for w in plan.open if w != now]
        if not others:
            return []
        second = min(others, key=lambda w: problem.order_cost[s, w])
        out.append({"state": problem.states[s], "now": problem.places[now], "other": problem.places[second],
                    "order_share": round(float(problem.share[s]), 4),
                    "extra_cost_per_order": round(float(problem.order_cost[s, second] - problem.order_cost[s, now]), 3),
                    "change_in_time_share": round(float(problem.within[s, second] - problem.within[s, now]), 4)})
    return sorted(out, key=lambda r: r["extra_cost_per_order"])


def volume_table(case, multiple, largest=16):
    """From which volume does another warehouse, or the whole network, pay for itself?"""
    rows = []
    for volume in (1, 1.3, 1.5, 2, 2.5, 3, 4, 5, 7, 10, 15, 20, 25, 30, 35, 40):
        problem = case.problem(volume=volume)
        today = problem.detail["today"]
        target = multiple * float((problem.share * today["within"]).sum())
        rows.append({
            "volume": volume, "monthly_orders": round(problem.monthly_orders),
            "today_cost": round(float((problem.share * today["freight"]).sum()), 3),
            "cheapest": short(problem, net.best_plan(problem, None, largest)),
            "cheapest_that_meets_target": short(problem, net.best_plan(problem, target, largest)),
        })
    first = lambda test: next((r["monthly_orders"] for r in rows if test(r)), None)
    return {
        "rows": rows,
        "orders_per_month_when_second_warehouse_pays": first(lambda r: r["cheapest"]["count"] >= 2),
        "orders_per_month_when_network_costs_no_more_than_today": first(
            lambda r: r["cheapest"]["cost_per_order"] <= r["today_cost"]),
    }


def one_at_a_time(case, multiple):
    """Move one assumption to its low or high end and plan again."""
    out = []
    for key, item in case.config["assumptions"].items():
        if key == "popular_min_units":
            continue
        for end in ("low", "high"):
            problem = case.problem(**{key: item[end]})
            target = multiple * float((problem.share * problem.detail["today"]["within"]).sum())
            out.append({"assumption": item["name"], "key": key, "value": item[end], "unit": item["unit"],
                        **short(problem, net.best_plan(problem, target, LARGEST))})
    return out


def wide_grid(case, multiple):
    """Site fee x line-haul rate x volume, all far from the base values."""
    rows = []
    for fee in (1000, 6000, 60000):
        for rate in (0.1, 0.5, 2.0):
            for volume in (1, 3, 10, 30):
                problem = case.problem(volume=volume, site_fee_month=fee, linehaul_per_tonne_km=rate)
                today = problem.detail["today"]
                target = multiple * float((problem.share * today["within"]).sum())
                plan = net.best_plan(problem, target, LARGEST)
                rows.append({"site_fee": fee, "linehaul": rate, "volume": volume, **short(problem, plan),
                             "dearer_than_today": net.total_cost(problem, plan) > float((problem.share * today["freight"]).sum())})
    total = len(rows)
    share = lambda test: round(sum(test(r) for r in rows) / total, 4)
    return {
        "cases": total,
        "share_with_sao_paulo": share(lambda r: "SP" in r["warehouses"]),
        "share_with_rio": share(lambda r: "RJ" in r["warehouses"]),
        "share_with_two_warehouses": share(lambda r: r["count"] == 2),
        "share_dearer_than_today": share(lambda r: r["dearer_than_today"]),
        "sample_volume_cases": sum(r["volume"] == 1 for r in rows),
        "sample_volume_cases_dearer_than_today": sum(r["volume"] == 1 and r["dearer_than_today"] for r in rows),
        "rows": rows,
    }


HEAVY = {"volume": volume_table, "one_at_a_time": one_at_a_time, "wide_grid": wide_grid, "rules": compare_rules}


def heavy(name):
    """Runs in a worker process, so it loads its own copy of the data."""
    case = load_case()
    return HEAVY[name](case, case.assume["service_multiple"])


def main():
    began = time.time()
    pool = ProcessPoolExecutor(max_workers=2)
    waiting = {name: pool.submit(heavy, name) for name in ("volume", "rules", "wide_grid", "one_at_a_time")}
    case = load_case()
    problem = case.problem()
    multiple = case.assume["service_multiple"]
    base = today_numbers(case, problem)
    target = multiple * float((problem.share * problem.detail["today"]["within"]).sum())

    plans, objects = [], {}
    for count in range(1, LARGEST + 1):
        plan = net.solve(problem, count, target)
        reached = plan is not None
        if not reached:                      # too few warehouses to be fast enough: show the fastest
            plan = net.solve(problem, count, fastest=True)
        objects[count] = plan
        plans.append({**net.describe(problem, plan), "meets_target": reached,
                      "serve_by_state": {s: problem.places[w] for s, w in zip(problem.states, plan.serve)}})
    chosen = net.best_plan(problem, target, LARGEST)
    single = net.assign_states(problem, [problem.places.index("SP")])

    # what the integer programme loses because the stock cost is added afterwards
    polished = {}
    for count, plan in objects.items():
        searched = net.local_search(problem, plan, target) if count == len(chosen.open) else None
        if searched is not None:
            polished = {"plan": names(problem, searched), "cost_per_order": round(net.total_cost(problem, searched), 3),
                        "saving_found": round(net.total_cost(problem, plan) - net.total_cost(problem, searched), 4)}
    greedy = net.greedy(problem, target)

    print("base plans", round(time.time() - began, 1), "s", names(problem, chosen))
    region = {s["state"]: s["region"] for s in case.states}
    rows = np.arange(len(problem.states))
    by_region = []
    for name in ("东南部", "南部", "中西部", "东北部", "北部"):
        mask = np.array([region[s] == name for s in problem.states])
        weight = problem.share[mask] / problem.share[mask].sum()
        pick = lambda table: float((weight * table[rows, chosen.serve][mask]).sum())
        now = lambda key: float((weight * problem.detail["today"][key][mask]).sum())
        by_region.append({"region": name, "order_share": round(float(problem.share[mask].sum()), 4),
                          "today_days": round(now("days"), 2), "plan_days": round(pick(problem.detail["days"]), 2),
                          "today_freight": round(now("freight"), 2), "plan_freight": round(pick(problem.detail["freight"]), 2),
                          "today_in_time": round(now("within"), 4), "plan_in_time": round(pick(problem.within), 4)})

    targets = [{"target": t, **short(problem, net.best_plan(problem, t, LARGEST))}
               for t in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60)]
    print("own part", round(time.time() - began, 1), "s")
    sweeps = {name: job.result() for name, job in waiting.items()}
    pool.shutdown()

    where = {c["state"]: c for c in case.capitals}
    apart = float(reroute.distance_km(where["SP"]["lat"], where["SP"]["lng"], where["RJ"]["lat"], where["RJ"]["lng"]))
    save_json("network.json", {
        "km_sao_paulo_to_rio": round(apart, 1),
        "target_share_in_time": round(target, 4), "service_days": case.assume["service_days"],
        "monthly_orders_in_sample": round(problem.monthly_orders, 1),
        "today": base["today"], "sellers_hand_over_in_one_day": base["sellers_hand_over_in_one_day"],
        "plans": plans,
        "methods": {
            "圣保罗单仓": net.describe(problem, single), "贪心法": short(problem, greedy),
            "整数规划": short(problem, chosen), "局部搜索（含库存费用）": polished,
        },
        "by_region": by_region,
        "swap_one_city_two_warehouses": swap_one_city(problem, chosen, target, "SP")[:10],
        "pairs_against_target": pairs_that_can_meet(problem, target),
        "borderline_states": borderline_states(problem, chosen),
        "targets": targets,
        "volume": sweeps["volume"], "one_at_a_time": sweeps["one_at_a_time"], "wide_grid": sweeps["wide_grid"],
        "small_case_check": check_small_cases(), "full_case_check": check_full_case(problem),
        "rules_against_integer_programme": sweeps["rules"],
    })
    save_json("plan.json", {
        "note": "决策日定死的方案，后面的检验和压力测试都用它，不再改动。",
        "decision_day": case.config["periods"]["decision_day"],
        "recommended": {**net.describe(problem, chosen),
                        "serve_by_state": {s: problem.places[w] for s, w in zip(problem.states, chosen.serve)}},
        "by_count": {str(p["count"]): p["serve_by_state"] for p in plans},
    })
    print("done", round(time.time() - began, 1), "s")


if __name__ == "__main__":
    main()
