"""What the later steps share: the real data, one decision day, and a plan played with real orders."""
from functools import cached_property, lru_cache

import duckdb
import numpy as np
import pandas as pd

import _path  # noqa: F401
from ecomnet import data, demand, formulas, network, reroute, shelf_replay, stock
from ecomnet.settings import WORK, base_values, load_config, load_states, read_json

FIRST_WEEK, LAST_WEEK = "2017-01-02", "2018-08-13"   # full weeks only; later weeks are incomplete
OPENING_WEEKS = 13                                   # trial of the shelves before the decision day


def days_ahead(assume):
    """A list is fixed this many days before it comes into force, because new goods need so long to arrive."""
    return round(7 * assume["replenish_weeks"])


class World:
    """All real data, and look-ups that only use what was known on a given day."""

    def __init__(self):
        self.config, self.states = load_config(), load_states()
        self.assume = base_values(self.config)
        self.con = duckdb.connect(str(WORK / "orders.duckdb"), read_only=True)
        self.orders = formulas.add_labels(data.table(self.con, "orders"), self.states)
        self.capitals = data.table(self.con, "capitals")[["state", "lat", "lng"]].to_dict("records")
        self.places = [c["state"] for c in self.capitals]
        self.kept = {}

    @cached_property
    def weekly(self):
        """All orders per week and state, whether they can be used for the formulas or not."""
        rows = data.query(self.con, "09_weekly_demand.sql")
        return demand.weekly_table(rows, [s["state"] for s in self.states], FIRST_WEEK, LAST_WEEK)

    def stocked(self, orders, assume):
        """Orders x places: would a warehouse there stock every product of the order? All of them must be on the
        list of that month, and none of their sellers may sit in the state of the warehouse."""
        key = ("popular", assume["popular_min_units"], days_ahead(assume))
        if key not in self.kept:
            rows = data.query(self.con, "11_popular_orders.sql", min_units=key[1], days_ahead=key[2]).set_index("order_id")
            column = {state: number for number, state in enumerate(self.places)}
            for name in ("seller_state", "other_seller_state"):
                rows[name] = rows[name].map(column).fillna(-1).astype(int)
            self.kept[key] = rows.astype(int)
        rows, column = self.kept[key].reindex(orders.order_id, fill_value=0), np.arange(len(self.places))
        near = [rows[name].to_numpy()[:, None] == column for name in ("seller_state", "other_seller_state")]
        return (rows.popular.to_numpy() == 1)[:, None] & ~near[0] & ~near[1]

    def sales_before(self, day):
        """What every product sold in the 90 days before this day, and the states of the sellers."""
        if ("sales", day) not in self.kept:
            sold = data.query(self.con, "10_product_sales.sql", day=day)
            known = ["kg", "lat", "lng"]                          # a few products lack a weight or a known post code
            sold[known] = sold[known].fillna(sold[known].median())
            self.kept["sales", day] = sold, set(sold.seller_state)
        return self.kept["sales", day]

    def list_of(self, first_day, assume, place):
        """Products that a warehouse in the state `place` stocks from `first_day` on, and the shelves for them.

        The list is fixed early enough for new goods to arrive in time, so it only uses the sales known by then.
        Goods of sellers in the same state are left out: they are near these customers without a warehouse."""
        fixed = str((pd.Timestamp(first_day) - pd.Timedelta(days=days_ahead(assume))).date())
        sold, states = self.sales_before(fixed)
        place = place if place in states else None                # states without sellers share one list
        key = ("list", fixed, place, assume["popular_min_units"], assume["in_stock_rate"], assume["replenish_weeks"])
        if key not in self.kept:
            goods = sold[(sold.units >= assume["popular_min_units"]) & (sold.seller_state != place)].reset_index(drop=True)
            self.kept[key] = goods, stock.Shelves(goods.units, goods.price, assume["in_stock_rate"], assume["replenish_weeks"])
        return self.kept[key]

    def order_list(self, first, end):
        """Real orders of a period in time order: ids, states, and (days since `first`, {product: units})."""
        lines = data.query(self.con, "12_order_lines.sql", first=first, end=end)
        ids, states, orders = [], [], []
        since = (lines.bought_at - pd.Timestamp(first)).dt.total_seconds() / 86400.0
        for order, state, day, product, units in zip(lines.order_id, lines.state, since, lines.product_id, lines.units):
            if not ids or ids[-1] != order:
                ids.append(order), states.append(state), orders.append((day, {}))
            orders[-1][1][product] = units
        return np.array(ids), np.array(states), orders


class Case:
    """One decision day: the orders known by then, the formulas fitted on them, and the forecast."""

    def __init__(self, world, day=None):
        self.world, self.assume, self.places, self.capitals = world, world.assume, world.places, world.capitals
        periods = world.config["periods"] if day is None else self.periods_for(day)
        self.day = pd.Timestamp(periods["decision_day"])
        self.learn, self.test = data.split_periods(world.orders, periods)
        self.freight, self.days = formulas.fit_freight(self.learn), formulas.fit_days(self.learn)
        self.moved = reroute.ship_from_all(self.learn, self.capitals, self.freight, self.days)
        past = world.weekly[world.weekly.index < self.day]
        forecast = demand.METHODS[read_json("demand.json")["chosen_method"]](past[self.places], 1)[0]
        self.weekly = np.maximum(forecast, 0.1)       # a state without orders in the last weeks still gets a sensible plan
        self.kept = {}

    @staticmethod
    def periods_for(day):
        """The same rule for any decision day: learn from the 12 months that end one month before its month."""
        until = pd.Timestamp(day).to_period("M").to_timestamp() - pd.DateOffset(months=1)
        return {"learn_from": until - pd.DateOffset(years=1), "learn_until": until, "decision_day": day, "test_until": day}

    @property
    def share(self):
        return dict(zip(self.places, self.weekly / self.weekly.sum()))

    def tables(self, assume, leaves=None):
        """What a warehouse changes for an average order; `leaves` replaces the planned in-stock rate."""
        used = {**assume, "in_stock_rate": assume["in_stock_rate"] if leaves is None else leaves}
        return network.averages(self.learn, self.world.stocked(self.learn, assume), self.moved, self.places, used)

    def goods(self, assume):
        """Reais per month for the goods of a warehouse, depending on its size, one number per place: the money
        tied up on the shelves, moving in the products that are new on the list every month, and sending back
        what is left of those that dropped out. Returns the exact curve and the straight line for the programme."""
        key = tuple(assume[k] for k in ("popular_min_units", "in_stock_rate", "replenish_weeks", "holding_rate_year", "shared_truck_tonne_km", "handling_per_unit"))
        if key not in self.kept:
            month_ago, rows = self.day - pd.DateOffset(months=1), []
            for place in self.capitals:
                (now, shelves), (before, old) = (self.world.list_of(day, assume, place["state"]) for day in (self.day, month_ago))
                moving = lambda goods, stay: np.where(goods.product_id.isin(stay.product_id), 0.0, reroute.moving_in(goods, place, assume) + assume["handling_per_unit"])
                rows.append((shelves, old, moving(now, before), moving(before, now)))

            def curve(size):
                return np.array([shelves.value(size) * assume["holding_rate_year"] / 12.0 + shelves.cheapest_levels(size) @ moving_in + old.on_the_shelf(size) @ moving_out
                                 for shelves, old, moving_in, moving_out in rows])
            self.kept[key] = curve, stock.straight_line(curve)
        return self.kept[key]

    def problem(self, tables=None, leaves=None, **changes):
        """The planning problem, with some assumptions changed."""
        assume = {**self.assume, **changes}
        return network.build_problem(tables or self.tables(assume, leaves), self.places, self.weekly, assume, *self.goods(assume))


@lru_cache(maxsize=1)                      # a worker process loads the data only once
def load_case():
    return Case(World())


def ladder():
    """The plans of the decision day with 1, 2, 3 ... warehouses."""
    return read_json("plan.json")["ladder"]


class Shop:
    """The shelves of all warehouses of a plan, played with real orders.

    serve   state -> its warehouse, or None if it ships directly
    share   state -> its forecast share of the country's orders; fixes how large each warehouse is planned
    since   costs are only counted from this day on, if the warehouses have been open for longer
    times   the shelves are planned for so many times the orders (stress test)
    slower  new stock takes so many times as long to arrive (stress test)
    """

    def __init__(self, world, assume, serve, share, first, end, since=None, times=1.0, slower=1.0):
        self.world, self.assume, self.serve = world, assume, serve
        self.first, self.end = pd.Timestamp(first), pd.Timestamp(end)
        self.days, self.since = (self.end - self.first).days, (pd.Timestamp(since or first) - self.first).days
        self.lead = 7.0 * assume["replenish_weeks"] * slower
        self.sizes = {w: times * sum(share[s] for s in share if serve[s] == w) for w in sorted({w for w in serve.values() if w})}
        self.lists, self.goods = self.monthly_lists()
        place = {c["state"]: c for c in world.capitals}           # what a share of a truck costs for one unit of every product
        self.truck = {w: dict(zip(self.goods.index, reroute.moving_in(self.goods, place[w], assume))) for w in self.sizes}

    def monthly_lists(self):
        """Per warehouse the list of the opening day and of the first day of every later month: when it is fixed,
        when it starts, products and units to keep. Also one table with price, weight and seller of every product,
        as on its first list."""
        months = [d for d in pd.date_range(self.first, self.end, freq="MS") if self.first < d < self.end]
        lists, tables = {w: [] for w in self.sizes}, []
        for day in [self.first, *months]:
            start = (day - self.first).days
            for w, size in self.sizes.items():
                goods, shelves = self.world.list_of(day.date(), self.assume, w)
                tables.append(goods)
                lists[w].append((max(0, start - days_ahead(self.assume)), start, dict(zip(goods.product_id, shelves.cheapest_levels(size).tolist()))))
        return lists, pd.concat(tables).drop_duplicates("product_id").set_index("product_id")

    def play(self, states, orders, closed=None):
        """Returns per order whether it left from a warehouse and whether all its goods were listed there,
        and per warehouse what happened to its goods. `closed`: (warehouse, first day, day of reopening)."""
        where = np.array([self.serve[s] or "" for s in states])
        found, listed, goods = np.zeros(len(orders), dtype=bool), np.zeros(len(orders), dtype=bool), {}
        price, kg, seller = (self.goods[k].to_dict() for k in ("price", "kg", "seller_id"))
        worth = lambda units: sum(n * price[p] for p, n in units.items())
        for w in self.sizes:
            mine = np.flatnonzero(where == w)
            shut = closed[1:] if closed is not None and closed[0] == w else None
            played = shelf_replay.play([orders[i] for i in mine], self.lists[w], self.lead, self.days, shut, self.since)
            found[mine], listed[mine] = played.found, played.listed
            truck, handling, opening = self.truck[w], self.assume["handling_per_unit"], self.lists[w][0][2]
            count = lambda moves: sum(n for _, _, n in moves)
            goods[w] = {
                "value": worth(played.unit_days) / (self.days - self.since), "value_on_the_last_day": worth(played.left),
                "units_opening": sum(opening.values()), "units_moved_in": count(played.arrivals), "units_sent_back": count(played.sent_back),
                "units_sold": played.sold, "units_left": sum(played.left.values()),
                "kg_moved_in": sum(n * kg[p] for _, p, n in played.arrivals), "trucks": sum(n * truck[p] for _, p, n in played.arrivals),
                "sending_back": sum(n * (truck[p] + handling) for _, p, n in played.sent_back),
                "pick_ups": len({(int(day // 7), seller[p]) for day, p, _ in played.arrivals}),     # one stop per seller and week
                "opening": sum(n * (truck[p] + handling) for p, n in opening.items()),
            }
        return found, listed, goods

    def leaving_the_list(self):
        """Average share of the listed products that are no longer listed in the next month."""
        lists = [set(products) for _, _, products in next(iter(self.lists.values()))]
        return float(np.mean([len(old - new) / len(old) for old, new in zip(lists, lists[1:])]))

    def costs(self, goods, monthly_orders):
        """What the warehouses cost besides the fee per parcel, in reais per order of the country. Trucks and receiving
        are paid for every unit that was moved in after the opening day, sold or not, and once more for what goes back.
        Filling the shelves for the first time is a one-off (`opening`) and is reported separately."""
        a, months = self.assume, (self.days - self.since) / 7 / network.WEEKS_PER_MONTH
        total = lambda key: sum(g[key] for g in goods.values())
        month = {
            "trucks": total("trucks") / months, "handling": total("units_moved_in") * a["handling_per_unit"] / months,
            "sending_back": total("sending_back") / months, "stock": total("value") * a["holding_rate_year"] / 12.0,
            "monthly_fee": len(goods) * a["monthly_fee"],
        }
        return {name: float(reais / monthly_orders) for name, reais in month.items()}
