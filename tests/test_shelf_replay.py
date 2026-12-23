"""Real orders against the shelves of one warehouse: every rule on a small timeline by hand."""
import numpy as np
import pytest

from ecomnet import stock
from ecomnet.shelf_replay import play


def found(orders, lists, lead=14, end=100, closed=None):
    return play(orders, lists, lead, end, closed).found.tolist()


def test_the_shelf_is_full_on_the_opening_day_and_refilled_after_the_lead_time():
    """One unit. Sold on day 1, ordered again at once, back on day 15."""
    orders = [(1, {"p": 1}), (2, {"p": 1}), (14.9, {"p": 1}), (15, {"p": 1}), (28.9, {"p": 1}), (29, {"p": 1})]
    assert found(orders, [(0, {"p": 1})]) == [True, False, False, True, False, True]


def test_an_order_that_finds_nothing_takes_nothing():
    """The order for p and q fails because q is missing. The unit of p stays for the next customer."""
    orders = [(1, {"p": 1, "q": 1}), (2, {"p": 1})]
    assert found(orders, [(0, {"p": 1})]) == [False, True]


def test_all_units_of_an_order_must_be_there():
    assert found([(1, {"p": 2}), (2, {"p": 1})], [(0, {"p": 1})]) == [False, True]
    assert found([(1, {"p": 2}), (2, {"p": 1})], [(0, {"p": 2})]) == [True, False]


def test_a_higher_level_is_ordered_and_arrives_later():
    """On day 30 the level rises from 1 to 3: two units are ordered and arrive on day 44."""
    lists = [(0, {"p": 1}), (30, {"p": 3})]
    assert found([(43, {"p": 2}), (44, {"p": 3})], lists) == [False, True]


def test_units_on_the_way_are_not_ordered_twice():
    """Sold on day 25, ordered again, due on day 39. The new list of day 30 has the same level, so nothing is added."""
    result = play([(25, {"p": 1})], [(0, {"p": 2}), (30, {"p": 2})], 14, 100)
    assert result.left == {"p": 2}


def test_a_product_that_left_the_list_is_sold_off_but_not_ordered_again():
    """Two units are left on day 30. They are sold on days 40 and 41 and never come back."""
    orders = [(40, {"p": 1}), (41, {"p": 1}), (90, {"p": 1})]
    result = play(orders, [(0, {"p": 2}), (30, {"q": 1})], 14, 100)
    assert result.found.tolist() == [True, True, False]
    assert result.listed.tolist() == [False, False, False] and result.level == {"q": 1}


def test_listed_means_on_the_list_of_that_day():
    orders = [(1, {"p": 1}), (2, {"q": 1}), (31, {"q": 1}), (32, {"p": 1, "q": 1})]
    assert play(orders, [(0, {"p": 5}), (30, {"q": 5})], 14, 100).listed.tolist() == [True, False, True, False]


def test_a_new_list_counts_from_its_day_on():
    """The unit ordered on day 30 arrives on day 44, not earlier, and an order on day 30 already sees the new list."""
    assert play([(30, {"q": 1})], [(0, {}), (30, {"q": 1})], 14, 60).listed.tolist() == [True]
    assert found([(43.9, {"q": 1}), (44, {"q": 1})], [(0, {}), (30, {"q": 1})]) == [False, True]


def test_a_closed_warehouse_ships_nothing_but_keeps_its_stock():
    orders = [(9, {"p": 1}), (10, {"p": 1}), (19.9, {"p": 1}), (20, {"p": 1})]
    assert found(orders, [(0, {"p": 3})], closed=(10, 20)) == [True, False, False, True]


def test_unit_days_by_hand():
    """Three units for 10 days, two until the new unit comes on day 24, then three until day 40: 30 + 28 + 48.
    q arrives on day 34 and lies there for 6 days."""
    result = play([(10, {"p": 1})], [(0, {"p": 3}), (20, {"p": 3, "q": 2})], 14, 40)
    assert result.unit_days == pytest.approx({"p": 30 + 28 + 48, "q": 12}) and result.left == {"p": 3, "q": 2}


def test_everything_that_is_moved_in_after_the_opening_is_recorded():
    """The two units of the opening day are no arrivals. One is sold on day 5 and replaced on day 19. The list of
    day 30 asks for q, which arrives on day 44 and is never sold. What is ordered on day 95 arrives too late."""
    result = play([(5, {"p": 1}), (95, {"q": 1})], [(0, {"p": 2}), (30, {"q": 3})], 14, 100)
    assert result.arrivals == [(19, "p", 1), (44, "q", 3)]


def test_the_last_day_ends_the_count_even_without_orders():
    assert play([], [(0, {"p": 2})], 14, 50).unit_days == {"p": 100}


def simple_bookkeeping(orders, lists, lead, end, closed):
    """The same rules, written a second time: every unit is one entry with the day on which it reaches the
    shelf. Slow, but without heaps, counters and running totals."""
    units, level, found, listed, unit_days, arrivals = {}, {}, [], [], {}, []
    def fill(product, now, days):
        new = max(0, level.get(product, 0) - len(units.get(product, [])))
        units.setdefault(product, []).extend([now + days] * new)
        arrivals.extend([(now + days, product)] * (new if days and now + days <= end else 0))
    events = sorted([(day, 0, i) for i, (day, _) in enumerate(lists)] + [(day, 1, i) for i, (day, _) in enumerate(orders)])
    for now, kind, i in events:
        if kind == 0:
            level = lists[i][1]
            for product in level:
                fill(product, now, lead if i else 0)
            continue
        wanted = orders[i][1]
        there = {p: [u for u in units.get(p, []) if u <= now] for p in wanted}
        listed.append(all(p in level for p in wanted))
        found.append(not (closed and closed[0] <= now < closed[1]) and all(len(there[p]) >= n for p, n in wanted.items()))
        if found[-1]:
            for p, n in wanted.items():
                for u in there[p][:n]:
                    units[p].remove(u)
                    unit_days[p] = unit_days.get(p, 0) + now - u
                fill(p, now, lead)
    left = {p: sum(u <= end for u in us) for p, us in units.items()}
    for p, us in units.items():
        unit_days[p] = unit_days.get(p, 0) + sum(end - u for u in us if u <= end)
    return found, listed, unit_days, left, arrivals


@pytest.mark.parametrize("seed", range(20))
def test_two_ways_of_keeping_the_books_agree(seed):
    """Random orders, lists, waiting times and closed weeks."""
    rng = np.random.default_rng(seed)
    end, lead = 120, float(rng.integers(3, 25))
    lists = [(day, {int(p): int(rng.integers(1, 5)) for p in rng.choice(8, rng.integers(1, 8), replace=False)}) for day in (0, 30, 61, 91)]
    orders = [(day, {int(p): int(rng.integers(1, 3)) for p in rng.choice(8, rng.integers(1, 3), replace=False)}) for day in np.sort(rng.uniform(0, end, 150)).tolist()]
    closed = (40, 68) if seed % 3 == 0 else None
    fast, slow = play(orders, lists, lead, end, closed), simple_bookkeeping(orders, lists, lead, end, closed)
    assert (fast.found.tolist(), fast.listed.tolist()) == slow[:2] and 0.05 < fast.found.mean() < 0.95
    assert {p: v for p, v in fast.unit_days.items() if v > 1e-9} == pytest.approx({p: v for p, v in slow[2].items() if v > 1e-9})
    assert {p: n for p, n in fast.left.items() if n} == {p: n for p, n in slow[3].items() if n}
    assert sorted((day, p) for day, p, n in fast.arrivals for _ in range(n)) == sorted(slow[4])


def test_steady_demand_reaches_the_planned_rate():
    """If customers really come at random at the planned speed, the planned in-stock rate comes true."""
    units = np.array([200, 60, 20, 6, 3, 3])
    shelves = stock.Shelves(units, [20.0, 30.0, 50.0, 40.0, 90.0, 60.0], 0.95, 2.0)
    levels = shelves.cheapest_levels(0.5)
    rng, days = np.random.default_rng(4), 6000
    times = [(day, {p: 1}) for p, n in enumerate(units) for day in rng.uniform(0, days, rng.poisson(n / 90 * 0.5 * days))]
    played = play(sorted(times, key=lambda t: t[0]), [(0, dict(enumerate(levels.tolist())))], 14, days)
    planned = shelves.found(0.5, levels)
    assert planned >= 0.95 and played.found.mean() == pytest.approx(planned, abs=0.01)
    average = sum(n * shelves.price[p] for p, n in played.unit_days.items()) / days
    assert average == pytest.approx(shelves.value(0.5), rel=0.02)
