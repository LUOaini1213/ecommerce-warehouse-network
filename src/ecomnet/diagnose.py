"""Regular check of every route (state to state): is it unusually slow, and what is the likely cause?

Rule, in words: take the last six months of the same route, leaving out months that already raised
a flag. Normally 20% of the parcels take longer than X days. If clearly more than 20% of this
month's parcels take longer than X, raise a flag. This is done twice: for the days the seller
needs, and for the days on the road. Small routes jump around more, so they need a bigger excess.
A month contains the orders delivered in it, and only past months are used for comparison, so the
check can run on the last day of the month. The same rule also works week by week on large routes;
the code therefore says "period".
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

PAST_PERIODS, FEWEST_PAST_PERIODS = 6, 3
FEWEST_ORDERS, FEWEST_PAST_ORDERS = 30, 100
NORMAL_SLOW_SHARE = 0.20
COLUMNS = ["prep_days", "transit_days", "total_days", "km"]
PREP, TRANSIT, TOTAL, KM = range(4)

SELLER, PEAK, FARTHER, TRANSPORT = "卖家交货晚", "单量高峰", "发货距离变远", "运输途中变慢"


@dataclass
class Rule:
    smallest_excess: float = 0.10   # at least 10 percentage points more slow parcels than normal
    noise_width: float = 3.0        # and at least 3 standard errors
    peak: float = 1.5               # parcels of the period against the average of the last 3
    farther: float = 1.15           # average distance against the past


def excess_needed(orders, rule):
    noise = np.sqrt(NORMAL_SLOW_SHARE * (1 - NORMAL_SLOW_SHARE) / orders)
    return max(rule.smallest_excess, rule.noise_width * noise)


def slow_share(now, past):
    """Share of this period's parcels beyond the past 80% point, and that point in days."""
    limit = float(np.quantile(past, 1 - NORMAL_SLOW_SHARE))
    return float((now > limit).mean()), limit


def likely_cause(now, past, seller_share, road_share, volume_ratio, rule):
    """The part with the larger excess is to blame; for the road, look for a reason in the data."""
    if seller_share > road_share:
        return SELLER
    if now[:, KM].mean() >= rule.farther * past[:, KM].mean():
        return FARTHER
    if volume_ratio >= rule.peak:
        return PEAK
    return TRANSPORT


def group_periods(orders):
    """{route: {period: array with one row per parcel}}; `orders` needs the columns route and period."""
    values = orders[COLUMNS].to_numpy(dtype=float)
    out = {}
    for (route, period), rows in orders.groupby(["route", "period"]).indices.items():
        out.setdefault(route, {})[period] = values[rows]
    return out


def check_routes(routes, rule=Rule()):
    """One row per route and period that has enough parcels now and in the past."""
    out = []
    for route in sorted(routes):
        periods, flagged_before = routes[route], set()
        for period in sorted(periods):
            now = periods[period]
            window = [period - k for k in range(1, PAST_PERIODS + 1) if period - k in periods]
            quiet = [p for p in window if p not in flagged_before]
            used = quiet if len(quiet) >= FEWEST_PAST_PERIODS else window
            if len(now) < FEWEST_ORDERS or len(used) < FEWEST_PAST_PERIODS:
                continue
            past = np.concatenate([periods[p] for p in used])
            if len(past) < FEWEST_PAST_ORDERS:
                continue
            seller_share, seller_limit = slow_share(now[:, PREP], past[:, PREP])
            road_share, road_limit = slow_share(now[:, TRANSIT], past[:, TRANSIT])
            recent = [len(periods[period - k]) for k in (1, 2, 3) if period - k in periods]
            volume_ratio = len(now) / np.mean(recent) if recent else 1.0
            flagged = max(seller_share, road_share) >= NORMAL_SLOW_SHARE + excess_needed(len(now), rule)
            if flagged:
                flagged_before.add(period)
            out.append({
                "route": route, "period": period, "orders": len(now), "flagged": bool(flagged),
                "seller_slow_share": seller_share, "seller_limit_days": seller_limit,
                "road_slow_share": road_share, "road_limit_days": road_limit,
                "median_days": float(np.median(now[:, TOTAL])), "past_median_days": float(np.median(past[:, TOTAL])),
                "volume_ratio": float(volume_ratio),
                "cause": likely_cause(now, past, seller_share, road_share, volume_ratio, rule) if flagged else None,
            })
    return pd.DataFrame(out)


def naive_rule(routes, more=1.2):
    """For comparison: flag if the average is 20% above the average of the last three periods."""
    flags = set()
    for route, periods in routes.items():
        average = {p: rows[:, TOTAL].mean() for p, rows in periods.items()}
        for period in periods:
            past = [average[period - k] for k in (1, 2, 3) if period - k in average]
            if past and average[period] >= more * np.mean(past):
                flags.add((route, period))
    return flags


# ---------- a test with known answers ----------

def shuffle_periods(routes, rng):
    """Deal the parcels of each route out over its periods again: every real effect of time is gone."""
    out = {}
    for route, periods in routes.items():
        order = sorted(periods)
        mixed = rng.permutation(np.concatenate([periods[p] for p in order]))
        cuts = np.cumsum([len(periods[p]) for p in order])[:-1]
        out[route] = dict(zip(order, np.split(mixed, cuts)))
    return out


@dataclass
class Sizes:
    """How large the planted problems are; every value is drawn evenly between the two ends."""
    seller_days: tuple = (2, 5)     # the seller needs so many days more
    slower: tuple = (1.4, 2.0)      # or: transport takes so many times as long,
    farther: tuple = (1.3, 2.0)     #     in one third of these cases from so many times farther away,
    peak: tuple = (1.8, 2.6)        #     in one third with so many times the parcels


CLEAR, MILD = Sizes(), Sizes(seller_days=(1, 2), slower=(1.2, 1.4), farther=(1.1, 1.3), peak=(1.3, 1.8))


def plant(routes, candidates, rng, share=0.15, sizes=CLEAR):
    """Hide known problems in some route-periods. Returns the changed parcels and the truth."""
    changed = {route: dict(periods) for route, periods in routes.items()}
    truth = {}
    for route, period in candidates:
        if rng.random() >= share:
            continue
        rows = changed[route][period].copy()
        kind = (SELLER, PEAK, FARTHER, TRANSPORT)[rng.integers(4)]
        before = rows[:, PREP] + rows[:, TRANSIT]
        if kind == SELLER:
            rows[:, PREP] += rng.uniform(*sizes.seller_days)
        else:
            rows[:, TRANSIT] *= rng.uniform(*sizes.slower)
        if kind == FARTHER:
            rows[:, KM] *= rng.uniform(*sizes.farther)
        rows[:, TOTAL] += rows[:, PREP] + rows[:, TRANSIT] - before
        if kind == PEAK:
            rows = rows[rng.integers(0, len(rows), int(len(rows) * rng.uniform(*sizes.peak)))]
        changed[route][period] = rows
        truth[(route, period)] = kind
    return changed, truth


def score(checked, truth, flags):
    planted = set(truth) & checked
    flagged = set(flags) & checked
    return {"planted": len(planted), "flagged": len(flagged), "found": len(planted & flagged),
            "clean": len(checked) - len(planted), "false_flags": len(flagged - planted)}
