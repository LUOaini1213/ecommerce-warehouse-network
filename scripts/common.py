"""Load everything the later steps share: orders, formulas, places, forecast."""
from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd

import _path  # noqa: F401
from ecomnet import data, formulas, network, reroute
from ecomnet.settings import WORK, base_values, load_config, load_states, read_json


@dataclass
class Case:
    config: dict
    assume: dict
    states: list            # rows of config/states.csv
    capitals: list          # candidate warehouses: state, lat, lng
    places: list            # state codes in the same order as the capitals
    learn: pd.DataFrame
    test: pd.DataFrame
    products: pd.DataFrame  # sales in the 90 days before the decision day
    freight: formulas.FreightFormula
    days: formulas.DaysFormula
    weekly: np.ndarray      # forecast orders per week and state
    moved: dict             # learning orders re-routed to every candidate warehouse

    def problem(self, volume=1.0, **changes):
        """The planning problem with some assumptions changed."""
        return network.build_problem(self.learn, self.moved, self.places, self.weekly,
                                     {**self.assume, **changes}, self.products, volume)


def load_case():
    config, states = load_config(), load_states()
    con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
    orders = formulas.add_labels(data.table(con, "orders"), states)
    capitals = data.table(con, "capitals")[["state", "lat", "lng"]].to_dict("records")
    products = data.query(con, "11_product_sales.sql", decision_day=config["periods"]["decision_day"])
    con.close()
    learn, test = data.split_periods(orders, config["periods"])
    freight, days = formulas.fit_freight(learn), formulas.fit_days(learn)
    forecast = read_json("demand.json")["forecast_per_week"]
    places = [c["state"] for c in capitals]
    return Case(
        config=config, assume=base_values(config), states=states, capitals=capitals, places=places,
        learn=learn, test=test, products=products, freight=freight, days=days,
        # a state without a single order in the last weeks still needs a sensible warehouse
        weekly=np.maximum([forecast[p] for p in places], 0.1),
        moved=reroute.ship_from_all(learn, capitals, freight, days),
    )
