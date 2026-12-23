"""Whole units on the shelf: chances by hand, and the cheapest stock against every other stock."""
import itertools

import numpy as np
import pytest

from ecomnet import stock

ONE_A_WEEK = 90 / 7                 # units sold in 90 days that make one unit a week


def shelves(units, price, rate=0.95, weeks=1.0):
    return stock.Shelves(units, price, rate, weeks)


def test_chances_by_hand():
    exactly, up_to = stock.demand_table([1.0])
    assert exactly[0, :3] == pytest.approx([0.3679, 0.3679, 0.1839], abs=1e-4)
    assert up_to[0, :4] == pytest.approx([0.3679, 0.7358, 0.9197, 0.9810], abs=1e-4)
    assert up_to[0, -1] == pytest.approx(1.0, abs=1e-4)


def test_one_product_needs_four_whole_units():
    """One unit a week, one week of waiting. A customer finds a unit if at most three others came
    first: 98.1% with four units, but only 92.0% with three."""
    s = shelves([ONE_A_WEEK], [10.0])
    assert s.cheapest_levels(1.0).tolist() == [4] == s.equal_levels(1.0).tolist()
    assert s.found(1.0, np.array([4])) == pytest.approx(0.9810, abs=1e-4)
    assert s.found(1.0, np.array([3])) == pytest.approx(0.9197, abs=1e-4)
    # units on the shelf, on average: 4 less the 0, 1, 2, 3 units that are being replaced
    assert s.exact_value(1.0, np.array([4])) == pytest.approx(10 * (0.3679 + 0.7358 + 0.9197 + 0.9810), abs=0.01)


def test_slow_products_need_a_unit_in_every_warehouse():
    """200 products that sell one unit in 90 days: two warehouses need twice the stock of one. The
    square-root rule, which allows fractions of a unit, would say 1.41 times."""
    s = shelves(np.ones(200), np.full(200, 50.0), rate=0.85, weeks=2.0)
    assert set(s.cheapest_levels(0.5)) <= {0, 1}
    assert 2 * s.value(0.5) / s.value(1.0) == pytest.approx(2.0, abs=0.03)


def test_fast_products_follow_the_square_root_rule():
    s = shelves([9000.0], [1.0], weeks=2.0)
    assert 4 * s.value(0.25) / s.value(1.0) == pytest.approx(2.0, abs=0.05)


@pytest.mark.parametrize("seed", range(5))
def test_no_other_stock_with_the_same_in_stock_rate_is_cheaper(seed):
    rng = np.random.default_rng(seed)
    s = shelves(rng.integers(1, 20, 3), rng.uniform(5, 300, 3), rate=float(rng.uniform(0.6, 0.95)), weeks=2.0)
    best = s.cheapest_levels(0.5)
    reached, value = s.found(0.5, best), s.exact_value(0.5, best)
    assert reached >= s.rate and best.max() < 7
    for other in itertools.product(range(8), repeat=3):
        levels = np.array(other)
        assert s.found(0.5, levels) < reached - 1e-12 or s.exact_value(0.5, levels) >= value - 1e-9


def test_money_goes_where_it_serves_most_orders():
    """Same sales, very different prices: the cheap product gets more units."""
    cheap, dear = shelves([ONE_A_WEEK] * 2, [10.0, 1000.0], rate=0.8).cheapest_levels(1.0)
    assert cheap > dear


def test_the_stricter_promise_costs_more():
    rng = np.random.default_rng(2)
    s = shelves(rng.integers(1, 30, 40), rng.uniform(5, 300, 40), weeks=2.0)
    strict, cheapest = s.equal_levels(0.4), s.cheapest_levels(0.4)
    for i, (units, price) in enumerate(zip(s.per_week * stock.SALES_WEEKS, s.price)):
        alone = shelves([units], [price], weeks=2.0)
        assert alone.found(0.4, strict[i: i + 1]) >= 0.95 > alone.found(0.4, strict[i: i + 1] - 1)
    assert s.exact_value(0.4, strict) > s.exact_value(0.4, cheapest)
    assert s.found(0.4, strict) > s.found(0.4, cheapest) >= 0.95


def test_late_new_stock_lowers_the_in_stock_rate():
    s = shelves([90, 9, 1], [10.0, 20.0, 30.0], weeks=2.0)
    levels = s.cheapest_levels(0.5)
    rates = [s.found(0.5, levels, slower) for slower in (1.0, 1.3, 1.7, 2.5)]
    assert rates[0] >= 0.95 and rates == sorted(rates, reverse=True) and rates[-1] < 0.8


def test_the_curve_agrees_with_the_exact_value():
    rng = np.random.default_rng(3)
    s = shelves(rng.integers(1, 60, 400), rng.uniform(5, 300, 400), weeks=2.0)
    for size in (0.02, 0.27, 0.61, 1.0, 7.7, 60.0):
        assert s.value(size) == pytest.approx(s.exact_value(size, s.cheapest_levels(size)), rel=0.004)


def test_very_fast_products_are_not_forgotten():
    """At 40 times the volume the best seller sells 1,456 units while it waits: the chance to sell
    none is too small for the computer, and the first units must still be stocked."""
    s = shelves([1, 3, 234], [50.0, 80.0, 20.0], weeks=2.0)
    levels = s.cheapest_levels(40.0)
    assert levels[2] > 1456 and s.found(40.0, levels) >= 0.95
