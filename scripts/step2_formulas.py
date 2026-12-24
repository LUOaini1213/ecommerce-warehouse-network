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
    capitals = data.table(con, "capitals")[["state", "lat", "lng"]].to_dict("records")
    con.close()
    return *data.split_periods(orders, config["periods"]), capitals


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
        route_error, routes = formulas.route_average_error(test, actual, formulas.same_level(actual, guess))
        out.append({"method": name, **formulas.errors(actual, guess), "same_level_route_error": route_error, "routes": routes})
    return out


def distance_share(freight, orders):
    """Which share of the average freight depends on the distance?"""
    distance = freight.per_1000km * orders.km.mean() / 1000 + freight.per_kg_1000km * (orders.kg * orders.km).mean() / 1000
    return float(distance / freight.predict(orders.km, orders.same_state, orders.kg, orders["items"]).mean())


def local_deliveries(learn, test, days):
    """The check that decides whether the days formula may be used for new warehouses."""
    power = float(np.polyfit(np.log(learn.km + formulas.SHORT_KM), np.log(learn.transit_days), 1)[0])
    distance_only = formulas.DaysFormula(power, 1.0)
    out = {}
    for name, frame in (("learning", learn), ("held_out", test)):
        table, simple = formulas.local_check(frame, days), formulas.local_check(frame, distance_only)
        outside, inside = table[table.place != "SP"], table[table.place == "SP"]
        out[name] = {"outside_sao_paulo": formulas.weighted_summary(outside), "sao_paulo": formulas.weighted_summary(inside),
                     "outside_sao_paulo_distance_only": formulas.weighted_summary(simple[simple.place != "SP"])}
    return out


def main():
    learn, test, capitals = load_orders()
    freight, days = formulas.fit_freight(learn), formulas.fit_days(learn)
    freight_guess = freight.predict(test.km, test.same_state, test.kg, test["items"])
    days_guess = days.predict(test.km, test.same_state, test.zone)
    planned = [formulas.local_parcels(test, place, freight, days) for place in capitals]
    slower = lambda fitted: round(fitted.zone_level["里约热内卢州"] / fitted.zone_level["米纳斯吉拉斯州"] - 1, 4)
    results = {
        "freight": {k: round(v, 4) for k, v in asdict(freight).items()},
        "freight_share_that_depends_on_distance": round(distance_share(freight, learn), 4),
        "days": {"power": round(days.power, 4), "same_state": round(days.same_state, 4),
                 "zone_level": {k: round(v, 4) for k, v in days.zone_level.items()},
                 "days_when_distance_halves": round(0.5 ** days.power, 4)},
        "rio_slower_than_minas_at_the_same_distance": {"learning": slower(days), "held_out": slower(formulas.fit_days(test))},
        "freight_errors": compare(learn, test, "freight", freight_guess),
        "days_errors": compare(learn, test, "transit_days", days_guess),
        "local_check": local_deliveries(learn, test, days),
        "planned_against_real_local_parcels": [row for row in planned if row],
    }
    save_json("formulas.json", results)
    print("freight:", freight)
    print("days:", days)
    for row in results["planned_against_real_local_parcels"]:
        print(row)


if __name__ == "__main__":
    main()
