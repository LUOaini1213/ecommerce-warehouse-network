"""Two simple formulas fitted on past orders: freight and transport days.

freight (reais) = start + a * distance + b * weight + c * weight * distance
                  + d * extra items - same-state discount
transport days  = zone level * (distance + 10 km) ** power * same-state factor

When an order is moved on paper to another origin, its own luck is kept:

new value = real value * formula(new origin) / formula(old origin)
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import PoissonRegressor

from .reroute import ship_from

SHORT_KM = 10.0  # keeps the power curve finite when seller and buyer share a post code


@dataclass
class FreightFormula:
    start: float
    per_1000km: float
    per_kg: float
    per_kg_1000km: float
    per_extra_item: float
    same_state: float

    def predict(self, km, same, kg, items):
        thousand = np.asarray(km) / 1000.0
        return (self.start + self.per_1000km * thousand + self.per_kg * np.asarray(kg)
                + self.per_kg_1000km * np.asarray(kg) * thousand
                + self.per_extra_item * (np.asarray(items) - 1)
                + self.same_state * np.asarray(same, dtype=float))


@dataclass
class DaysFormula:
    power: float
    same_state: float
    zone_level: dict = field(default_factory=dict)

    def shape(self, km, same):
        """The part of the formula that depends on where the parcel is sent from."""
        return (np.asarray(km) + SHORT_KM) ** self.power * np.where(same, self.same_state, 1.0)

    def predict(self, km, same, zone):
        return pd.Series(zone).map(self.zone_level).to_numpy() * self.shape(km, same)


def fit_freight(orders, weight=None):
    """Ordinary least squares: every coefficient is in reais and can be read directly.

    `weight` says how often every order counts; it is used to redraw the learning weeks.
    """
    thousand = orders.km.to_numpy() / 1000.0
    kg = orders.kg.to_numpy()
    columns = np.column_stack([np.ones(len(orders)), thousand, kg, kg * thousand, orders["items"].to_numpy() - 1.0,
                               orders.same_state.to_numpy().astype(float)])
    root = np.sqrt(np.ones(len(orders)) if weight is None else weight)
    values, *_ = np.linalg.lstsq(columns * root[:, None], orders.freight.to_numpy() * root, rcond=None)
    return FreightFormula(*map(float, values))


def fit_days(orders, weight=None):
    """Regression on the average number of days (Poisson form, so predictions stay positive)."""
    zones = sorted(orders.zone.unique())
    columns = [np.log(orders.km.to_numpy() + SHORT_KM), orders.same_state.to_numpy().astype(float)]
    columns += [(orders.zone == z).to_numpy().astype(float) for z in zones]
    model = PoissonRegressor(alpha=0.0, fit_intercept=False, solver="newton-cholesky", max_iter=200, tol=1e-9)
    model.fit(np.column_stack(columns), orders.transit_days.to_numpy(), sample_weight=weight)
    power, same, *levels = model.coef_
    return DaysFormula(float(power), float(np.exp(same)), {z: float(np.exp(v)) for z, v in zip(zones, levels)})


def add_labels(orders, states):
    """Add the zone of the customer, the region, and whether both ends are in one state."""
    zone = {s["state"]: s["zone"] for s in states}
    region = {s["state"]: s["region"] for s in states}
    orders = orders.copy()
    orders["zone"] = orders.to_state.map(zone)
    orders["region"] = orders.to_state.map(region)
    orders["same_state"] = orders.from_state == orders.to_state
    return orders


# ---------- simple baselines and one machine-learning reference ----------

def route_median(learn, orders, column, at_least=10):
    """Median of the same state-to-state route; falls back to the destination, then to all."""
    routes = learn.groupby(["from_state", "to_state"])[column].agg(["median", "size"])
    routes = routes[routes["size"] >= at_least]["median"]
    keys = pd.MultiIndex.from_frame(orders[["from_state", "to_state"]])
    guess = pd.Series(routes.reindex(keys).to_numpy(), index=orders.index)
    guess = guess.fillna(orders.to_state.map(learn.groupby("to_state")[column].median()))
    return guess.fillna(learn[column].median()).to_numpy()


def distance_only(learn, orders, column):
    slope, start = np.polyfit(learn.km / 1000.0, learn[column], 1)
    return start + slope * orders.km.to_numpy() / 1000.0


def boosted_trees(learn, orders, column, seed=7):
    names = sorted(set(learn.to_state) | set(learn.from_state))
    code = {name: i for i, name in enumerate(names)}

    def features(frame):
        return np.column_stack([
            frame.km, frame.kg, frame.litres, frame["items"], frame.to_lat, frame.to_lng,
            frame.to_state.map(code).fillna(-1), frame.from_state.map(code).fillna(-1),
        ])

    model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=300, learning_rate=0.06, random_state=seed)
    model.fit(features(learn), learn[column])
    return model.predict(features(orders))


# ---------- errors ----------

def errors(actual, guess):
    """Average absolute error and average signed error per parcel."""
    gap = np.asarray(guess) - np.asarray(actual)
    return {"average_error": round(float(np.abs(gap).mean()), 3), "bias": round(float(gap.mean()), 3)}


def same_level(actual, guess):
    """Scale a guess so that its average equals the real average.

    The later months were faster and dearer for every route at once. The plan only uses ratios
    between two origins, so what counts is whether routes are ranked and spaced correctly.
    """
    return np.asarray(guess) * (np.mean(actual) / np.mean(guess))


def route_average_error(orders, actual, guess, at_least=30):
    """How far the predicted route averages are from the real ones, weighted by orders.

    Planning only uses averages per route, so this matters more than the error of one parcel.
    """
    frame = pd.DataFrame({"from": orders.from_state.to_numpy(), "to": orders.to_state.to_numpy(),
                          "actual": np.asarray(actual), "guess": np.asarray(guess)})
    routes = frame.groupby(["from", "to"]).agg(actual=("actual", "mean"), guess=("guess", "mean"), n=("actual", "size"))
    routes = routes[routes.n >= at_least]
    gap = (routes.guess - routes.actual).abs()
    return round(float((gap * routes.n).sum() / routes.n.sum()), 3), int(len(routes))


# ---------- does the days formula hold for real local deliveries? ----------

def local_check(orders, formula, near_km=300.0, far_km=700.0, at_least=20, draws=20000, seed=3):
    """Move real far orders close to the customer on paper, compare with real near orders.

    For every state: take the orders that came from far away, give each one the distance of a
    randomly chosen local order, rescale its days with the formula, and compare the result with
    what local orders in that state really needed.
    """
    rng = np.random.default_rng(seed)
    out = []
    for name, group in orders.groupby("to_state"):
        near = group[(group.km < near_km) & group.same_state]
        far = group[(group.km > far_km) & ~group.same_state]
        if len(near) < at_least or len(far) < at_least:
            continue
        pick = far.iloc[rng.integers(0, len(far), draws)]
        new_km = near.km.to_numpy()[rng.integers(0, len(near), draws)]
        moved = (pick.transit_days.to_numpy() * formula.shape(new_km, True)
                 / formula.shape(pick.km.to_numpy(), False))
        real = near.transit_days.to_numpy()
        out.append({
            "place": name, "local_orders": len(near),
            "real_avg_days": float(real.mean()), "formula_avg_days": float(moved.mean()),
            "real_within_7": float((real <= 7).mean()), "formula_within_7": float((moved <= 7).mean()),
        })
    return pd.DataFrame(out)


def weighted_summary(check):
    weight = check.local_orders / check.local_orders.sum()
    keys = [c for c in check.columns if c.startswith(("real_", "formula_"))]
    return {"local_orders": int(check.local_orders.sum()), **{k: round(float((check[k] * weight).sum()), 3) for k in keys}}


WEIGHT_CLASSES = (0.5, 1.5, 5.0, 10.0)     # kg


def local_parcels(orders, place, freight, days, seller_km=60.0, buyer_km=150.0, per_class=5, at_least=20):
    """Are the parcels of a warehouse in this city planned as local parcels really are?

    planned  parcels for buyers near the city that today come from another state, sent from the
             warehouse instead
    real     parcels for the same kind of buyers from sellers near the city
    Only parcels of similar weight are compared, and every weight class counts as often as in the plan.
    Returns None if there are too few real parcels.
    """
    moved = ship_from(orders, place, freight, days)
    buyer = (orders.to_state == place["state"]).to_numpy() & (moved["km"] <= buyer_km)
    kind = 10 * np.searchsorted(WEIGHT_CLASSES, orders.kg.to_numpy()) + (orders["items"].to_numpy() > 1)
    table = pd.DataFrame({"kind": kind, "from_here": moved["seller_km"] <= seller_km, "same": orders.same_state.to_numpy(),
                          "real_days": orders.transit_days.to_numpy(), "real_freight": orders.freight.to_numpy(),
                          "days": moved["transit"], "freight": moved["freight"]})[buyer]
    real = table[table.from_here & table.same].groupby("kind").agg(
        days=("real_days", "mean"), freight=("real_freight", "mean"), n=("days", "size"))
    real = real[real.n >= per_class]
    planned = table[~table.same & table.kind.isin(real.index)]
    if len(planned) == 0 or real.n.sum() < at_least:
        return None
    alike = real.reindex(planned.kind)
    return {"city": place["state"], "real_parcels": int(real.n.sum()), "planned_parcels": len(planned),
            "real_days": round(float(alike.days.mean()), 2), "planned_days": round(float(planned.days.mean()), 2),
            "real_freight": round(float(alike.freight.mean()), 2), "planned_freight": round(float(planned.freight.mean()), 2)}


def origin_check(orders, formula, origin, usual, at_least=10):
    """Is another origin really as fast, compared with the usual one, as the formula says?

    For every state that received at least `at_least` real parcels from `origin`, compare them with
    the parcels from `usual` to the same state. A ratio of 0.95 means 5% fewer transport days.
    """
    rows = []
    for state, group in orders[~orders.to_state.isin([origin, usual])].groupby("to_state"):
        new, old = group[group.from_state == origin], group[group.from_state == usual]
        if len(new) >= at_least and len(old) >= at_least:
            rows.append((len(group), len(new), new.transit_days.mean(), old.transit_days.mean(),
                         formula.predict(new.km, new.same_state, new.zone).mean(),
                         formula.predict(old.km, old.same_state, old.zone).mean()))
    weight, parcels, real_new, real_old, guess_new, guess_old = map(np.array, zip(*rows))
    return {"states": len(rows), "parcels": int(parcels.sum()),
            "real_ratio": round(float((weight * real_new).sum() / (weight * real_old).sum()), 3),
            "formula_ratio": round(float((weight * guess_new).sum() / (weight * guess_old).sum()), 3)}
