"""Play real orders, one after the other, against the shelves of one warehouse.

The plan in stock.py assumes that every product keeps selling as it did. Real customers move on to
other products, so the share of orders that find their goods is counted here instead of assumed.

The rules
  - On the opening day every product of the first list lies on the shelf, up to its level.
  - A unit that leaves is ordered again at once and arrives after `lead_days`.
  - Every later list is fixed some days before it comes into force. From the day on which it is fixed,
    goods are only ordered for the new list. On the first day of the new list, goods that are no
    longer listed go back to their sellers.
  - An order leaves from the warehouse only if all its units are on the shelf at that moment.
    Otherwise the seller ships it, and the shelf keeps its units.

All times are days since the opening day.
"""
import heapq
from dataclasses import dataclass

import numpy as np


@dataclass
class Played:
    found: np.ndarray     # per order: all units were on the shelf
    listed: np.ndarray    # per order: all products were on the list of that day
    # the goods, counted from the day `since` on
    unit_days: dict       # per product: units on the shelf, added up over all days
    arrivals: list        # (day, product, units) for everything that arrived after that day
    sent_back: list       # (day, product, units) for everything that went back to its seller
    sold: int             # units
    left: dict            # per product: units on the shelf on the last day


def play(orders, lists, lead_days, end, closed=None, since=0):
    """
    orders     [(day, {product: units}), ...] in time order
    lists      [(day on which it is fixed, first day, {product: units to keep}), ...] in time order; the first one opens the warehouse
    end        last day; only needed for the stock
    closed     (first day, day of reopening): no parcel leaves in between
    since      the goods are counted from this day on, if the warehouse has been open for longer
    """
    shelf, coming, listed_now, wanted_now = {}, {}, {}, {}
    unit_days, changed, arrived, sent_back, sold = {}, {}, [], [], 0
    arrivals, number = [], 0                                    # a heap: (day, number, product, units)
    changes = sorted([(fixed, 0, i) for i, (fixed, _, _) in enumerate(lists)] + [(first, 1, i) for i, (_, first, _) in enumerate(lists)], reverse=True)

    def change(product, units, now):
        days = max(0.0, now - max(since, changed.get(product, now)))
        unit_days[product] = unit_days.get(product, 0.0) + shelf.get(product, 0) * days
        shelf[product] = shelf.get(product, 0) + units
        changed[product] = now

    def order_missing(product, now, days):
        nonlocal number
        missing = wanted_now.get(product, 0) - shelf.get(product, 0) - coming.get(product, 0)
        if missing > 0:
            number += 1
            coming[product] = coming.get(product, 0) + missing
            heapq.heappush(arrivals, (now + days, number, product, missing))

    def send_back(product, now):
        if now >= since:
            sent_back.append((now, product, shelf[product]))
        change(product, -shelf[product], now)

    def catch_up(now):
        """New stock and new lists up to this moment."""
        nonlocal listed_now, wanted_now
        while True:
            next_arrival = arrivals[0][0] if arrivals else np.inf
            next_change = changes[-1][0] if changes else np.inf
            if min(next_arrival, next_change) > now:
                return
            if next_arrival <= next_change:
                day, _, product, units = heapq.heappop(arrivals)
                coming[product] -= units
                change(product, units, day)
                if day > max(since, lists[0][1]):
                    arrived.append((day, product, units))
                if product not in listed_now and product not in wanted_now:
                    send_back(product, day)                     # it was late, and the list has changed since
            else:
                day, starts, i = changes.pop()
                if starts:
                    listed_now = lists[i][2]
                    for product in [p for p, units in shelf.items() if units and p not in listed_now]:
                        send_back(product, day)
                else:
                    wanted_now = lists[i][2]
                    for product in wanted_now:
                        order_missing(product, day, lead_days if i else lists[0][1] - day)

    found, listed = np.zeros(len(orders), dtype=bool), np.zeros(len(orders), dtype=bool)
    for i, (now, wanted) in enumerate(orders):
        catch_up(now)
        listed[i] = all(product in listed_now for product in wanted)
        shut = closed is not None and closed[0] <= now < closed[1]
        found[i] = not shut and all(shelf.get(product, 0) >= units for product, units in wanted.items())
        if found[i]:
            for product, units in wanted.items():
                change(product, -units, now)
                order_missing(product, now, lead_days)
                sold += units if now >= since else 0
    catch_up(end)
    for product in shelf:
        change(product, 0, end)
    return Played(found, listed, unit_days, arrived, sent_back, sold, shelf)
