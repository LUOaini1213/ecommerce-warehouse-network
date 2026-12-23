"""Step 2: fit the freight and days formulas on early orders, test them on later ones."""
from dataclasses import asdict

import duckdb
import numpy as np

import _path  # noqa: F401
from ecomnet import data, formulas
from ecomnet.settings import WORK, load_config, load_states, save_json


def load_orders():
    config, states = load_config(), load_states()
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    orders = formulas.add_labels(data.table(con, "orders"), states)
    con.close()
    return data.split_periods(orders, config["periods"])


def compare(learn, test, column, formula_guess):
    """The formula against simple baselines and against boosted trees, on held-out orders."""
    actual = test[column].to_numpy()
    guesses = {
        "所有线路用同一个中位数": np.full(len(test), learn[column].median()),
        "同线路中位数（州到州）": formulas.route_median(learn, test, column),
        "只看距离的直线": formulas.distance_only(learn, test, column),
        "本项目的公式": formula_guess,
        "梯度提升树（机器学习参照）": formulas.boosted_trees(learn, test, column),
    }
    out = []
    for name, guess in guesses.items():
        level = formulas.same_level(actual, guess)
        route_error, routes = formulas.route_average_error(test, actual, level)
        out.append({
            "method": name, **formulas.errors(actual, guess),
            "same_level_average_error": formulas.errors(actual, level)["average_error"],
            "same_level_route_error": route_error, "routes": routes,
        })
    return out


def main():
    learn, test = load_orders()
    freight = formulas.fit_freight(learn)
    days = formulas.fit_days(learn)

    freight_guess = freight.predict(test.km, test.same_state, test.kg, test["items"])
    days_guess = days.predict(test.km, test.same_state, test.zone)

    # does volume add anything to weight?
    def design(frame, with_litres):
        k = frame.km / 1000.0
        cols = [np.ones(len(frame)), k, frame.kg, frame.kg * k, frame["items"] - 1.0, frame.same_state.astype(float)]
        if with_litres:
            cols += [frame.litres, frame.litres * k]
        return np.column_stack(cols)
    volume = {}
    for with_litres in (False, True):
        b, *_ = np.linalg.lstsq(design(learn, with_litres), learn.freight, rcond=None)
        volume["with_volume" if with_litres else "weight_only"] = formulas.errors(test.freight, design(test, with_litres) @ b)["average_error"]

    # prices rose in March 2018: rescale with the last month known on the decision day
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    march = con.execute("SELECT km, from_state = to_state AS same_state, kg, items, freight FROM orders "
                        "WHERE bought_at >= '2018-03-01' AND bought_at < '2018-04-02'").df()
    con.close()
    level = float(march.freight.sum() / freight.predict(march.km, march.same_state, march.kg, march["items"]).sum())
    levelled = formulas.errors(test.freight, freight_guess * level)

    parts = {
        "start": freight.start,
        "distance": float(freight.per_1000km * learn.km.mean() / 1000),
        "weight": float(freight.per_kg * learn.kg.mean()),
        "weight_x_distance": float(freight.per_kg_1000km * (learn.kg * learn.km).mean() / 1000),
        "extra_items": float(freight.per_extra_item * (learn["items"] - 1).mean()),
        "same_state": float(freight.same_state * learn.same_state.mean()),
    }
    total = sum(parts.values())
    distance_part = (parts["distance"] + parts["weight_x_distance"]) / total

    # the check that decides whether the formulas may be used for new warehouses
    checks = {}
    for name, frame in (("learning", learn), ("held_out", test)):
        table = formulas.local_check(frame, days)
        outside = table[table.place != "SP"]
        local = frame[(frame.km < 300) & frame.same_state & (frame.to_state != "SP")]
        checks[name] = {
            "by_state": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()} for r in table.to_dict("records")],
            "outside_sao_paulo": formulas.weighted_summary(outside),
            "local_freight_outside_sao_paulo": {
                "local_orders": len(local),
                "real_avg_freight": round(float(local.freight.mean()), 3),
                "formula_avg_freight": round(float(freight.predict(local.km, True, local.kg, local["items"]).mean()), 3),
            },
        }
    naive_power = float(np.polyfit(np.log(learn.km + formulas.SHORT_KM), np.log(learn.transit_days), 1)[0])
    naive = formulas.DaysFormula(naive_power, 1.0)
    for name, frame in (("learning", learn), ("held_out", test)):
        table = formulas.local_check(frame, naive)
        checks[f"{name}_with_distance_only_power"] = formulas.weighted_summary(table[table.place != "SP"])
    checks["distance_only_power"] = round(naive_power, 3)

    # real parcels that left from Rio or from Minas Gerais, against parcels from Sao Paulo to the same states
    for name, origin in (("rio_as_origin", "RJ"), ("minas_gerais_as_origin", "MG")):
        checks[name] = {"learning": formulas.origin_check(learn, days, origin, "SP"),
                        "held_out": formulas.origin_check(test, days, origin, "SP")}

    # the Northeast has few local orders, so it is reported separately
    northeast = {}
    for name, frame in (("learning", learn), ("held_out", test)):
        part = frame[frame.region == "东北部"]
        table = formulas.local_check(part, days, near_km=400, far_km=1200, by="region")
        northeast[name] = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()} for r in table.to_dict("records")]
    checks["northeast"] = northeast

    save_json("formulas.json", {
        "learning_orders": len(learn), "test_orders": len(test),
        "freight": {k: round(v, 4) for k, v in asdict(freight).items()},
        "freight_parts_average": {k: round(v, 3) for k, v in parts.items()},
        "freight_share_that_depends_on_distance": round(distance_part, 4),
        "days": {"power": round(days.power, 4), "same_state": round(days.same_state, 4),
                 "zone_level": {k: round(v, 4) for k, v in days.zone_level.items()},
                 "days_when_distance_halves": round(0.5 ** days.power, 4)},
        "freight_errors": compare(learn, test, "freight", freight_guess),
        "freight_errors_after_price_level": {"level": round(level, 4), **levelled},
        "freight_volume_check": volume,
        "days_errors": compare(learn, test, "transit_days", days_guess),
        "local_check": checks,
    })
    print("freight:", freight)
    print("days:", days)
    print("local check, held-out months:", checks["held_out"]["outside_sao_paulo"])
    print("Rio as origin:", checks["rio_as_origin"])
    print("Minas Gerais as origin:", checks["minas_gerais_as_origin"])


if __name__ == "__main__":
    main()
