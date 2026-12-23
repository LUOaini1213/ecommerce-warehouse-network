"""Step 8: collect the numbers for the web page (web/data.js). Nothing is computed here, only picked."""
import json

from common import World, ladder
from ecomnet import data
from ecomnet.settings import WEB, read_json


def main():
    world, replay, stress = World(), read_json("replay.json"), read_json("stress.json")
    serve = {step["count"]: step["serve_by_state"] for step in ladder()}
    points = data.query(world.con, "14_map_points.sql")
    short = lambda row: {k: row[k] for k in ("avg_days", "share_in_time", "cost_per_order")}
    nobody = {"count": 0, "warehouses": [], "serve": dict.fromkeys(world.places), "extra_cost": 0, "days_saved": 0, "customers": {}, **short(replay["step_one"])}
    page = {
        "states": [{"code": s["state"], "name": s["state_zh"], "city": s["capital_zh"], "lat": round(c["lat"], 2), "lng": round(c["lng"], 2)}
                   for s, c in zip(world.states, world.capitals)],
        "points": [[float(p.lat), float(p.lng), world.places.index(p.state)] for p in points.itertuples()],
        "service_days": world.assume["service_days"], "highest_price": world.config["price_of_speed"]["on_the_page"], "test_orders": replay["orders"],
        "today": short(replay["today"]), "step_one": short(replay["step_one"]),
        "half": {k: replay["step_one_if_half_of_the_late_orders_comply"][k] for k in ("avg_days", "share_in_time")}, "already_quick": replay["already_quick"],
        "plans": [nobody] + [{"count": r["count"], "warehouses": r["warehouses"], "serve": serve[r["count"]], **short(r),
                              **{k: r[k] for k in ("extra_cost", "days_saved", "reais_per_day")},
                              "customers": {w: {"share": c["served_states"]["share_of_all_orders"], "step_one": c["served_states"]["step_one"],
                                                "with_warehouse": c["served_states"]["with_warehouse"],
                                                "through": round(c["parcels_from_the_warehouse"]["orders"] / c["served_states"]["orders"], 4)}
                                            for w, c in replay["customers"][str(r["count"])].items()}} for r in replay["steps"]],
        "by_price": replay["best_by_price"], "by_state": replay["by_state"],
        "second_cities": [{k: r[k] for k in ("city", "reais_per_day_last_step")} for r in replay["second_cities"]],
        "first_warehouse": {"parcels_per_month": replay["steps"][0]["parcels_per_month"], "own_building_per_parcel": replay["third_party"]["own_building_per_parcel"],
                            **next(r for r in replay["third_party"]["by_fee"] if r["fee"] == 20)},
        "stress": {count: {name: {k: r[k] for k in ("step_one", "with_warehouses", "days_saved")} for name, r in cases.items()} for count, cases in stress["results"].items()},
    }
    text = json.dumps(page, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=lambda v: v.item())
    WEB.mkdir(exist_ok=True)
    (WEB / "data.js").write_text("// 由 scripts/step8_web.py 生成，不要手改\nwindow.DATA = " + text + ";\n", encoding="utf-8", newline="\n")
    print("points", len(points), "data.js bytes", (WEB / "data.js").stat().st_size)


if __name__ == "__main__":
    main()
