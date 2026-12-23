"""Play real orders, one after the other, against the shelves of one warehouse.

The plan in stock.py assumes that every product keeps selling as it did. Real customers move on to
other products, so the share of orders that find their goods is counted here instead of assumed.

The rules
  - On the opening day every product of the first list lies on the shelf, up to its level.
  - A unit that leaves is ordered again at once and arrives after `lead_days`.
  - A new list replaces the old one on its day. Products that need a higher level are ordered at once.
    Products that are no longer listed are not ordered again; what is left of them is sold off.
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
    unit_days: dict       # per product: units on the shelf, added up over all days
    arrivals: list        # (day, product, units) for everything that arrived after the opening day
    left: dict            # per product: units on the shelf on the last day
    level: dict           # the last list


def play(orders, lists, lead_days, end, closed=None):
    """
    orders     [(day, {product: units}), ...] in time order
    lists      [(day, {product: units to keep}), ...] in time order; the first one opens the warehouse
    end        last day; only needed for the stock
    closed     (first day, day of reopening): no parcel leaves in between
    """
    shelf, coming, level = {}, {}, {}
    unit_days, since, arrived = {}, {}, []
    arrivals, number = [], 0                                    # a heap: (day, number, product, units)
    to_come = list(lists)[::-1]                                 # the next list is the last element

    def change(product, units, now):
        unit_days[product] = unit_days.get(product, 0.0) + shelf.get(product, 0) * (now - since.get(product, now))
        shelf[product] = shelf.get(product, 0) + units
        since[product] = now

    def order_missing(product, now, days):
        nonlocal number
        missing = level.get(product, 0) - shelf.get(product, 0) - coming.get(product, 0)
        if missing > 0:
            number += 1
            coming[product] = coming.get(product, 0) + missing
            heapq.heappush(arrivals, (now + days, number, product, missing))

    def catch_up(now):
        """New stock and new lists up to this moment."""
        nonlocal level
        while True:
            next_arrival = arrivals[0][0] if arrivals else np.inf
            next_list = to_come[-1][0] if to_come else np.inf
            if min(next_arrival, next_list) > now:
                return
            if next_arrival <= next_list:
                day, _, product, units = heapq.heappop(arrivals)
                coming[product] -= units
                change(product, units, day)
                if day > lists[0][0]:
                    arrived.append((day, product, units))
            else:
                opening = len(to_come) == len(lists)
                day, level = to_come.pop()
                for product in level:
                    order_missing(product, day, 0.0 if opening else lead_days)

    found, listed = np.zeros(len(orders), dtype=bool), np.zeros(len(orders), dtype=bool)
    for i, (now, wanted) in enumerate(orders):
        catch_up(now)
        listed[i] = all(product in level for product in wanted)
        shut = closed is not None and closed[0] <= now < closed[1]
        found[i] = not shut and all(shelf.get(product, 0) >= units for product, units in wanted.items())
        if found[i]:
            for product, units in wanted.items():
                change(product, -units, now)
                order_missing(product, now, lead_days)
    catch_up(end)
    for product in shelf:
        change(product, 0, end)
    return Played(found, listed, unit_days, arrived, shelf, level)
