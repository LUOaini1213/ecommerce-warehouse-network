"""Step 8: collect the numbers for the web page (web/data.js) and the volume question on held-out orders."""
import json

import duckdb
import numpy as np

from common import load_case
from ecomnet import data, network
from ecomnet.settings import ROOT, WORK, read_json, save_json

VOLUMES = (1, 1.5, 2, 3, 5, 10, 20, 40)
FEES = (1000, 6000, 20000, 60000)
PARTS = ("parcel_freight", "linehaul", "handling", "building", "safety_stock")


def cost_table(case, plans, replay):
    """Cost per order for every number of warehouses, volume and site fee.

    Transport and handling come from the held-out replay; buildings and spare stock from the plan.
    """
    code = {p: i for i, p in enumerate(case.places)}
    monthly = replay["all_orders_per_month"]
    out = {}
    for volume in VOLUMES:
        for fee in FEES:
            problem = case.problem(volume=volume, site_fee_month=fee)
            scale = problem.monthly_orders / (monthly * volume)        # planned -> real number of orders
            rows = []
            for plan in plans:
                frozen = network.Plan(open=[code[w] for w in plan["warehouses"]],
                                      serve=[code[plan["serve_by_state"][s]] for s in case.places])
                parts = replay["by_count"][str(plan["count"])]["cost_parts"]
                rows.append([parts["parcel_freight"], parts["linehaul"], parts["handling"],
                             round(network.building_cost(problem, frozen) * scale, 3),
                             round(network.stock_cost(problem, frozen) * scale, 3)])
            out[f"{volume}|{fee}"] = rows
    return out


def thresholds(costs, today, monthly):
    """First volume at which a second warehouse, or the whole network, pays (base site fee)."""
    second = network_pays = None
    for volume in VOLUMES:
        totals = [sum(row) for row in costs[f"{volume}|6000"]]
        if second is None and int(np.argmin(totals)) >= 1:
            second = round(monthly * volume)
        if network_pays is None and min(totals) <= today:
            network_pays = round(monthly * volume)
    return {"second_warehouse_cheaper_from_orders_per_month": second, "network_no_dearer_than_today_from": network_pays}


def by_region(case, replay):
    """Average days and share in time per region, for 0 to 8 warehouses (states weighted by their orders)."""
    orders = case.test.to_state.value_counts()
    out = []
    for region in ("东南部", "南部", "中西部", "东北部", "北部"):
        codes = [s["state"] for s in case.states if s["region"] == region]
        weight = orders.reindex(codes).to_numpy(dtype=float)
        table = np.array([[replay["by_state"][str(n)][c] for c in codes] for n in range(9)])
        average = (table * weight[None, :, None]).sum(axis=1) / weight.sum()
        out.append({"name": region, "share": round(float(weight.sum() / len(case.test)), 4),
                    "days": average[:, 0].round(2).tolist(), "in_time": average[:, 1].round(3).tolist()})
    return out


def main():
    case = load_case()
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    points = data.query(con, "15_map_points.sql")
    con.close()
    plans = read_json("network.json")["plans"]
    replay, stress = read_json("replay.json"), read_json("stress.json")
    today = replay["networks"]["今天（真实）"]
    costs = cost_table(case, plans, replay)
    limits = thresholds(costs, today["cost_per_order"], replay["all_orders_per_month"])
    save_json("volume_on_held_out_orders.json", {**limits, "today_cost": today["cost_per_order"],
                                                 "best_count_by_volume": {str(v): int(np.argmin([sum(r) for r in costs[f"{v}|6000"]])) + 1 for v in VOLUMES}})

    origin = {r["state"]: r["order_share"] for r in read_json("current_state.json")["by_origin"]}
    keep = ("avg_days", "p90_days", "share_in_time", "promise_kept", "avg_km", "cost_per_order", "cost_parts")
    names = ["今天"] + [f"{p['count']} 个仓" for p in plans]
    page = {
        "states": [{"code": s["state"], "name": s["state_zh"], "city": s["capital_zh"], "region": s["region"],
                    "lat": round(c["lat"], 2), "lng": round(c["lng"], 2), "origin_share": origin.get(s["state"], 0)}
                   for s, c in zip(case.states, case.capitals)],
        "points": [[float(p.lat), float(p.lng), case.places.index(p.state)] for p in points.itertuples()],
        "service_days": case.assume["service_days"],
        "recommended": read_json("plan.json")["recommended"]["count"],
        "choices": [{"count": 0, "warehouses": [], "serve": {}, **{k: today[k] for k in keep}}] + [
            {"count": p["count"], "warehouses": p["warehouses"], "serve": p["serve_by_state"], "meets_target": p["meets_target"],
             "order_share": p["order_share"],
             "capacity_use": {w: u["average"] for w, u in replay["by_count"][str(p["count"])]["capacity_use"].items()},
             "popular_only": replay["by_count_popular_only"][str(p["count"])],
             **{k: replay["by_count"][str(p["count"])][k] for k in keep}} for p in plans],
        "popular_share": replay["popular_coverage"][str(case.assume["popular_min_units"])],
        "regions": by_region(case, replay),
        "fast_sellers": {k: replay["networks"]["今天 + 卖家 1 天内交货"][k] for k in keep},
        "by_state": replay["by_state"],
        "stress": {s: [{k: rows[n][k] for k in ("avg_days", "share_in_time", "cost_per_order")} for n in names]
                   for s, rows in stress["results"].items()},
        "futures": stress["futures"],
        "volumes": VOLUMES, "fees": FEES, "parts": PARTS, "costs": costs,
        "monthly_orders": replay["all_orders_per_month"], "test_orders": replay["orders"],
    }
    text = json.dumps(page, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=lambda v: v.item())
    (ROOT / "web").mkdir(exist_ok=True)
    (ROOT / "web" / "data.js").write_text("// 由 scripts/step8_web.py 生成，不要手改\nwindow.DATA = " + text + ";\n", encoding="utf-8", newline="\n")
    print("points", len(points), "data.js bytes", (ROOT / "web" / "data.js").stat().st_size, limits)


if __name__ == "__main__":
    main()
