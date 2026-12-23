"""Load everything the later steps share: orders, formulas, places, forecast."""
from dataclasses import dataclass, field
from functools import lru_cache

import duckdb
import numpy as np
import pandas as pd

import _path  # noqa: F401
from ecomnet import data, formulas, network, reroute, stock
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
    kept: dict = field(default_factory=dict)    # tables and stock curves that several problems share

    def tables(self, assume):
        """Averages per state and warehouse; they only depend on the assumptions about time."""
        key = tuple(assume[k] for k in ("warehouse_dispatch_days", "pickup_days_per_week", "service_days"))
        if key not in self.kept:
            self.kept[key] = network.average_tables(self.learn, self.moved, self.places, assume)
        return self.kept[key]

    def shelves(self, assume=None, popular_only=False):
        """The stock curve for all products, or only for those that sell well."""
        assume = assume or self.assume
        key = ("shelves", assume["in_stock_rate"], assume["replenish_weeks"], popular_only)
        if key not in self.kept:
            few = self.products[self.products.units >= assume["popular_min_units"]] if popular_only else self.products
            self.kept[key] = stock.Shelves(few.units, few.price, assume["in_stock_rate"], assume["replenish_weeks"])
        return self.kept[key]

    def problem(self, volume=1.0, with_stock=True, **changes):
        """The planning problem with some assumptions changed."""
        assume = {**self.assume, **changes}
        return network.build_problem(self.tables(assume), self.places, self.weekly, assume,
                                     self.shelves(assume) if with_stock else None, volume)


@lru_cache(maxsize=1)                      # a worker process loads the data only once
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
