"""Step 8: collect the numbers for the web page (web/data.js) and the volume question on held-out orders."""
import json
from functools import lru_cache

import duckdb
import numpy as np

from common import load_case
from ecomnet import data, network, reroute
from ecomnet.settings import WEB, WORK, read_json, save_json
from step5_replay import PLAN, QUICK_SELLERS, TODAY

VOLUMES = (1, 2, 3, 5, 10, 20, 40, 100)
FEES = (1000, 6000, 20000, 60000)
PARTS = ("parcel_freight", "linehaul", "handling", "building", "stock")


class HeldOutCosts:
    """Cost per order of the frozen plans with 1 to 8 warehouses, for any volume and site fee.

    Freight and handling are those of the held-out replay. The trucks fill up as the volume grows.
    Buildings and stock are planned with the forecast of the decision day and spread over the real
    number of orders.
    """

    def __init__(self, case, plans, replay):
        self.case, self.replay = case, replay
        self.monthly = replay["all_orders_per_month"]
        self.weekly = self.monthly / network.WEEKS_PER_MONTH
        self.plans = {p["count"]: network.frozen_plan(case.places, p["serve_by_state"]) for p in plans}
        self.lanes = {int(n): np.array(list(rows.values())).T for n, rows in replay["lanes_tonnes_and_tonne_km_per_week"].items()}
        self.problem = lru_cache(maxsize=4)(lambda volume, fee: case.problem(volume=volume, site_fee_month=fee))

    def parts(self, count, volume=1.0, fee=None):
        problem = self.problem(volume, self.case.assume["site_fee_month"] if fee is None else fee)
        plan, real = self.plans[count], self.replay["by_count"][str(count)]["cost_parts"]
        tonnes, tonne_km = self.lanes[count]
        trucks = float((tonne_km * reroute.truck_price(tonnes * volume, self.case.assume)).sum()) / self.weekly
        orders = self.monthly * volume
        return [real["parcel_freight"], trucks, real["handling"],
                network.building_month(problem, plan) / orders, network.stock_month(problem, plan) / orders]

    def lowest(self, volume, counts):
        return min(sum(self.parts(n, volume)) for n in counts)

    def without_end(self, count):
        """What the cost approaches at an endless volume: full trucks and buildings, no fee, no stock."""
        a, real = self.case.assume, self.replay["by_count"][str(count)]["cost_parts"]
        trucks = float(self.lanes[count][1].sum()) / self.weekly * float(reroute.truck_price(np.inf, a))
        rent = self.case.weekly.sum() / self.weekly * a["capacity_headroom"] / a["block_orders_week"] * a["block_rent_month"] / network.WEEKS_PER_MONTH
        return real["parcel_freight"] + trucks + real["handling"] + rent


def volume_answers(costs, today, recommended):
    """At which volume do more warehouses, or the whole network, pay on the held-out orders?"""
    counts = list(costs.plans)
    orders = lambda volume: None if volume is None else round(costs.monthly * volume)
    pays = {str(n): orders(network.first_volume(
        lambda v: costs.lowest(v, [k for k in counts if k >= n]) - costs.lowest(v, [k for k in counts if k < n]))) for n in counts[1:5]}
    even = network.first_volume(lambda v: costs.lowest(v, counts) - today)
    ours = network.first_volume(lambda v: costs.lowest(v, [recommended]) - today)
    return {
        "today_cost": today, "recommended_count": recommended,
        "orders_per_month_from_which_this_many_warehouses_or_more_are_cheapest": pays,
        "orders_per_month_when_some_network_costs_no_more_than_today": orders(even),
        "warehouses_of_that_network": None if even is None else min(counts, key=lambda n: sum(costs.parts(n, even))),
        "orders_per_month_when_the_recommended_plan_costs_no_more_than_today": orders(ours),
        "lowest_possible_cost_of_the_recommended_plan": round(costs.without_end(recommended), 3),
        "best_count_by_volume": {str(v): min(counts, key=lambda n: sum(costs.parts(n, v))) for v in VOLUMES},
        "recommended_cost_by_volume": {str(v): round(sum(costs.parts(recommended, v)), 3) for v in VOLUMES},
    }


def main():
    case = load_case()
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    points = data.query(con, "15_map_points.sql")
    con.close()
    plan_network, replay, stress = (read_json(f"{name}.json") for name in ("network", "replay", "stress"))
    plans, recommended = plan_network["plans"], read_json("plan.json")["recommended"]["count"]
    today = replay["networks"][TODAY]
    costs = HeldOutCosts(case, plans, replay)
    answers = volume_answers(costs, today["cost_per_order"], recommended)
    save_json("volume_on_held_out_orders.json", answers)

    origin = {r["state"]: r["order_share"] for r in read_json("current_state.json")["by_origin"]}
    keep = ("avg_days", "p90_days", "share_in_time", "promise_kept", "avg_km", "cost_per_order", "cost_parts")
    three = lambda rows, name: {k: rows[name][k] for k in ("avg_days", "share_in_time", "cost_per_order")}
    page = {
        "states": [{"code": s["state"], "name": s["state_zh"], "city": s["capital_zh"], "region": s["region"],
                    "lat": round(c["lat"], 2), "lng": round(c["lng"], 2), "origin_share": origin.get(s["state"], 0)}
                   for s, c in zip(case.states, case.capitals)],
        "points": [[float(p.lat), float(p.lng), case.places.index(p.state)] for p in points.itertuples()],
        "service_days": case.assume["service_days"], "recommended": recommended,
        "target": plan_network["target_share_in_time"],
        "targets": [{k: t.get(k) for k in ("target", "is_ours", "warehouses", "cost_per_order")} for t in plan_network["targets"]],
        "hand_over": [{k: t.get(k) for k in ("ready_days", "pickup_days_per_week", "warehouses", "cost_per_order")} for t in plan_network["hand_over"]],
        "choices": [{"count": 0, "warehouses": [], "serve": {}, **{k: today[k] for k in keep}}] + [
            {"count": p["count"], "warehouses": p["warehouses"], "serve": p["serve_by_state"], "meets_target": p["meets_target"],
             "order_share": p["order_share"],
             "capacity_use": {w: u["average"] for w, u in replay["by_count"][str(p["count"])]["capacity_use"].items()},
             "popular_only": replay["by_count_popular_only"][str(p["count"])],
             **{k: replay["by_count"][str(p["count"])][k] for k in keep}} for p in plans],
        "popular_share": replay["popular_coverage"][str(case.assume["popular_min_units"])],
        "regions": replay["by_region_and_count"],
        "quick_sellers": {k: replay["networks"][QUICK_SELLERS][k] for k in keep},
        "gain_after_step_one": {"days": replay["after_step_one"][PLAN]["avg_days"]["average"], "cost": replay["after_step_one"][PLAN]["extra_cost_per_order"]},
        "by_state": replay["by_state"],
        "stress": {name: [three(rows, n) for n in ["今天"] + [f"{p['count']} 个仓" for p in plans]] for name, rows in stress["results"].items()},
        "stress_quick_sellers": {name: three(rows, QUICK_SELLERS.replace(TODAY, "今天")) for name, rows in stress["results"].items()},
        "futures": stress["futures"],
        "volumes": VOLUMES, "fees": FEES, "parts": PARTS,
        "costs": {f"{v}|{fee}": [[round(x, 3) for x in costs.parts(p["count"], v, fee)] for p in plans] for v in VOLUMES for fee in FEES},
        "never_as_cheap_as_today": answers["orders_per_month_when_the_recommended_plan_costs_no_more_than_today"] is None,
        "lowest_possible_cost": answers["lowest_possible_cost_of_the_recommended_plan"],
        "monthly_orders": replay["all_orders_per_month"], "test_orders": replay["orders"],
    }
    text = json.dumps(page, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=lambda v: v.item())
    WEB.mkdir(exist_ok=True)
    (WEB / "data.js").write_text("// 由 scripts/step8_web.py 生成，不要手改\nwindow.DATA = " + text + ";\n", encoding="utf-8", newline="\n")
    print("points", len(points), "data.js bytes", (WEB / "data.js").stat().st_size)
    print({k: v for k, v in answers.items()})


if __name__ == "__main__":
    main()
