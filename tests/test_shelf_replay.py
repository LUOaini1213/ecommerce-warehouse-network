"""Real orders against the shelves of one warehouse: every rule on a small timeline by hand."""
import numpy as np
import pytest

from ecomnet import stock
from ecomnet.shelf_replay import play


def ahead(*lists):
    """(first day, products) -> every list after the first one is fixed 14 days before it comes into force."""
    return [(max(0, first - 14), first, products) for first, products in lists]


def found(orders, *lists, lead=14, end=100, closed=None):
    return play(orders, ahead(*lists), lead, end, closed).found.tolist()


def test_the_shelf_is_full_on_the_opening_day_and_refilled_after_the_lead_time():
    """One unit. Sold on day 1, ordered again at once, back on day 15."""
    orders = [(1, {"p": 1}), (2, {"p": 1}), (14.9, {"p": 1}), (15, {"p": 1}), (28.9, {"p": 1}), (29, {"p": 1})]
    assert found(orders, (0, {"p": 1})) == [True, False, False, True, False, True]


def test_an_order_that_finds_nothing_takes_nothing():
    """The order for p and q fails because q is missing. The unit of p stays for the next customer."""
    orders = [(1, {"p": 1, "q": 1}), (2, {"p": 1})]
    assert found(orders, (0, {"p": 1})) == [False, True]


def test_all_units_of_an_order_must_be_there():
    assert found([(1, {"p": 2}), (2, {"p": 1})], (0, {"p": 1})) == [False, True]
    assert found([(1, {"p": 2}), (2, {"p": 1})], (0, {"p": 2})) == [True, False]


def test_goods_of_a_new_list_are_there_on_its_first_day():
    """The list of day 30 is fixed on day 16: two more units of p and one of q are ordered then and arrive on day 30."""
    orders = [(29.9, {"p": 2}), (29.9, {"q": 1}), (30, {"p": 3}), (30, {"q": 1})]
    assert found(orders, (0, {"p": 1}), (30, {"p": 3, "q": 1})) == [False, False, True, True]


def test_units_on_the_way_are_not_ordered_twice():
    """Sold on day 10, ordered again, due on day 24. The list fixed on day 16 has the same level, so nothing is added."""
    result = play([(10, {"p": 1})], ahead((0, {"p": 2}), (30, {"p": 2})), 14, 100)
    assert result.left == {"p": 2} and result.arrivals == [(24, "p", 1)]


def test_a_product_that_will_leave_the_list_is_not_ordered_again_and_the_rest_goes_back():
    """Two units. The one sold on day 10 is replaced on day 24. On day 16 the next list is fixed without p: the one
    sold on day 20 is not replaced. The last unit goes back on day 30, so the customer of day 31 finds nothing."""
    result = play([(10, {"p": 1}), (20, {"p": 1}), (31, {"p": 1})], ahead((0, {"p": 2}), (30, {"q": 1})), 14, 100)
    assert result.found.tolist() == [True, True, False] and result.listed.tolist() == [True, True, False]
    assert result.sent_back == [(30, "p", 1)] and result.arrivals == [(24, "p", 1), (30, "q", 1)]
    assert result.sold == 2 and result.left == {"p": 0, "q": 1}


def test_goods_that_arrive_after_the_list_has_changed_go_straight_back():
    """New stock takes 20 days. p was ordered on day 15, one day before the next list was fixed without it."""
    result = play([(15, {"p": 1})], ahead((0, {"p": 1}), (30, {"q": 1})), 20, 100)
    assert result.arrivals == [(35, "p", 1), (36, "q", 1)] and result.sent_back == [(35, "p", 1)]
    assert result.unit_days == pytest.approx({"p": 15, "q": 64}) and result.left == {"p": 0, "q": 1}


def test_listed_means_on_the_list_of_that_day():
    """The list of day 30 is already known on day 20, but it counts from day 30 on."""
    orders = [(1, {"p": 1}), (20, {"q": 1}), (30, {"q": 1}), (31, {"p": 1, "q": 1})]
    assert play(orders, ahead((0, {"p": 5}), (30, {"q": 5})), 14, 100).listed.tolist() == [True, False, True, False]


def test_a_closed_warehouse_ships_nothing_but_keeps_its_stock():
    orders = [(9, {"p": 1}), (10, {"p": 1}), (19.9, {"p": 1}), (20, {"p": 1})]
    assert found(orders, (0, {"p": 3}), closed=(10, 20)) == [True, False, False, True]


def test_unit_days_by_hand():
    """Three units for 10 days, two until the new unit comes on day 24, then three until day 40: 30 + 28 + 48.
    q arrives on day 34 and lies there for 6 days."""
    result = play([(10, {"p": 1})], ahead((0, {"p": 3}), (34, {"p": 3, "q": 2})), 14, 40)
    assert result.unit_days == pytest.approx({"p": 30 + 28 + 48, "q": 12}) and result.left == {"p": 3, "q": 2}


def test_everything_that_is_moved_in_after_the_opening_is_recorded():
    """The two units of the opening day are no arrivals. One is sold on day 5 and replaced on day 19. The list of
    day 30 asks for q, which is never sold. What is ordered on day 95 arrives too late."""
    result = play([(5, {"p": 1}), (95, {"q": 1})], ahead((0, {"p": 2}), (30, {"p": 2, "q": 3})), 14, 100)
    assert result.arrivals == [(19, "p", 1), (30, "q", 3)] and result.sent_back == [] and result.sold == 2


def test_goods_can_be_counted_from_a_later_day_on():
    """Only what happens from day 35 on: two units of p until day 40, one until the new one comes on day 54, then two
    until day 60. The sale of day 5 and the return of q on day 30 came before."""
    lists, orders = ahead((0, {"p": 2, "q": 1}), (30, {"p": 2})), [(5, {"p": 1}), (40, {"p": 1})]
    late, all_days = play(orders, lists, 14, 60, since=35), play(orders, lists, 14, 60)
    assert late.unit_days == pytest.approx({"p": 10 + 14 + 12, "q": 0}) and all_days.unit_days["q"] == 30
    assert (late.arrivals, late.sent_back, late.sold) == ([(54, "p", 1)], [], 1)
    assert (all_days.arrivals, all_days.sent_back, all_days.sold) == ([(19, "p", 1), (54, "p", 1)], [(30, "q", 1)], 2)
    assert late.found.tolist() == all_days.found.tolist() and late.left == all_days.left


def test_the_last_day_ends_the_count_even_without_orders():
    assert play([], ahead((0, {"p": 2})), 14, 50).unit_days == {"p": 100}


def simple_bookkeeping(orders, lists, lead, end, closed, since):
    """The same rules, written a second time: every unit is one entry with the day on which it reaches the
    shelf. Slow, but without heaps, counters and running totals."""
    units, listed_now, wanted_now = {}, {}, {}
    found, listed, unit_days, arrivals, sent_back, sold = [], [], {}, [], [], 0

    def leaves(product, unit, now):
        units[product].remove(unit)
        unit_days[product] = unit_days.get(product, 0) + max(0, now - max(since, unit[0]))

    def fill(product, now, days):
        new = max(0, wanted_now.get(product, 0) - len(units.setdefault(product, [])))
        units[product].extend([now + days, False] for _ in range(new))

    def look_at_new_arrivals(now):
        for product in units:
            for unit in [u for u in units[product] if u[0] <= now and not u[1]]:
                unit[1] = True
                if unit[0] > since:
                    arrivals.append((unit[0], product))
                if product not in listed_now and product not in wanted_now:
                    leaves(product, unit, unit[0])
                    sent_back.extend([(unit[0], product)] * (unit[0] >= since))

    events = [(fixed, 0, i) for i, (fixed, _, _) in enumerate(lists)] + [(first, 1, i) for i, (_, first, _) in enumerate(lists)] + [(day, 2, i) for i, (day, _) in enumerate(orders)]
    for now, kind, i in sorted(events):
        look_at_new_arrivals(now)
        if kind == 0:
            wanted_now = lists[i][2]
            for product in wanted_now:
                fill(product, now, lead if i else 0)
        elif kind == 1:
            listed_now = lists[i][2]
            for product in [p for p in units if p not in listed_now]:
                for unit in [u for u in units[product] if u[0] <= now]:
                    leaves(product, unit, now)
                    sent_back.extend([(now, product)] * (now >= since))
        else:
            wanted = orders[i][1]
            there = {p: [u for u in units.get(p, []) if u[0] <= now] for p in wanted}
            listed.append(all(p in listed_now for p in wanted))
            found.append(not (closed and closed[0] <= now < closed[1]) and all(len(there[p]) >= n for p, n in wanted.items()))
            if found[-1]:
                for p, n in wanted.items():
                    sold += n * (now >= since)
                    for unit in there[p][:n]:
                        leaves(p, unit, now)
                    fill(p, now, lead)
    look_at_new_arrivals(end)
    left = {p: sum(u[0] <= end for u in us) for p, us in units.items()}
    for p, us in units.items():
        unit_days[p] = unit_days.get(p, 0) + sum(max(0, end - max(since, u[0])) for u in us)
    return found, listed, unit_days, left, arrivals, sent_back, sold


@pytest.mark.parametrize("seed", range(24))
def test_two_ways_of_keeping_the_books_agree(seed):
    """Random orders, lists, waiting times (also longer than the lists are fixed ahead), closed weeks and late counts."""
    rng = np.random.default_rng(seed)
    end, lead = 120, float(rng.integers(3, 25))
    lists = ahead(*[(day, {int(p): int(rng.integers(1, 5)) for p in rng.choice(8, rng.integers(1, 8), replace=False)}) for day in (0, 30, 61, 91)])
    orders = [(day, {int(p): int(rng.integers(1, 3)) for p in rng.choice(8, rng.integers(1, 3), replace=False)}) for day in np.sort(rng.uniform(0, end, 150)).tolist()]
    closed, since = (40, 68) if seed % 3 == 0 else None, 50 if seed % 4 == 1 else 0
    fast, slow = play(orders, lists, lead, end, closed, since), simple_bookkeeping(orders, lists, lead, end, closed, since)
    assert (fast.found.tolist(), fast.listed.tolist(), fast.sold) == (slow[0], slow[1], slow[6]) and 0.02 < fast.found.mean() < 0.95
    assert {p: v for p, v in fast.unit_days.items() if v > 1e-9} == pytest.approx({p: v for p, v in slow[2].items() if v > 1e-9})
    assert {p: n for p, n in fast.left.items() if n} == {p: n for p, n in slow[3].items() if n}
    one_by_one = lambda moves: sorted((day, p) for day, p, n in moves for _ in range(n))
    assert one_by_one(fast.arrivals) == sorted(slow[4]) and one_by_one(fast.sent_back) == sorted(slow[5])


def test_steady_demand_reaches_the_planned_rate():
    """If customers really come at random at the planned speed, the planned in-stock rate comes true."""
    units = np.array([200, 60, 20, 6, 3, 3])
    shelves = stock.Shelves(units, [20.0, 30.0, 50.0, 40.0, 90.0, 60.0], 0.95, 2.0)
    levels = shelves.cheapest_levels(0.5)
    rng, days = np.random.default_rng(4), 6000
    times = [(day, {p: 1}) for p, n in enumerate(units) for day in rng.uniform(0, days, rng.poisson(n / 90 * 0.5 * days))]
    played = play(sorted(times, key=lambda t: t[0]), ahead((0, dict(enumerate(levels.tolist())))), 14, days)
    planned = shelves.found(0.5, levels)
    assert planned >= 0.95 and played.found.mean() == pytest.approx(planned, abs=0.01)
    average = sum(n * shelves.price[p] for p, n in played.unit_days.items()) / days
    assert average == pytest.approx(shelves.value(0.5), rel=0.02)


def test_the_plan_foresees_how_much_goes_back():
    """A product is ordered for the last time 14 days before its list ends. What is left then goes back: on average
    as many units as always lie on the shelf."""
    shelves = stock.Shelves([45], [20.0], 0.95, 2.0)
    level = int(shelves.cheapest_levels(1.0)[0])
    rng, back = np.random.default_rng(8), []
    for _ in range(1500):
        times = np.sort(rng.uniform(0, 60, rng.poisson(45 / 90 * 60))).tolist()
        back.append(sum(n for _, _, n in play([(day, {"p": 1}) for day in times], ahead((0, {"p": level}), (60, {"q": 1})), 14, 61).sent_back))
    assert np.mean(back) == pytest.approx(shelves.on_the_shelf(1.0)[0], rel=0.03)
