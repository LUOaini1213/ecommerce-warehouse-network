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
    assert s.cheapest_levels(1.0).tolist() == [4]
    assert s.found(1.0, np.array([4])) == pytest.approx(0.9810, abs=1e-4)
    assert s.found(1.0, np.array([3])) == pytest.approx(0.9197, abs=1e-4)
    assert s.found(1.0, np.array([0])) == 0.0
    # units on the shelf, on average: 4 less the 0, 1, 2, 3 units that are being replaced
    assert s.on_the_shelf(1.0, np.array([4])) == pytest.approx([0.3679 + 0.7358 + 0.9197 + 0.9810], abs=1e-3)
    assert s.value(1.0, np.array([4])) == pytest.approx(10 * (0.3679 + 0.7358 + 0.9197 + 0.9810), abs=0.01)
    assert s.value(1.0) == s.value(1.0, np.array([4])) and s.on_the_shelf(1.0) == s.on_the_shelf(1.0, np.array([4]))     # without levels: the cheapest ones


def test_levels_of_different_sizes_are_kept_apart():
    """The answers are remembered per size. Asking for another size in between must not mix them up."""
    s, fresh = shelves([40, 7, 3], [10.0, 30.0, 80.0]), lambda size: shelves([40, 7, 3], [10.0, 30.0, 80.0]).cheapest_levels(size).tolist()
    small, large = fresh(0.1), fresh(1.0)
    assert small != large and [s.cheapest_levels(size).tolist() for size in (0.1, 1.0, 0.1)] == [small, large, small]
    assert s.on_the_shelf(0.1).sum() < s.on_the_shelf(1.0).sum()


def test_slow_products_need_a_unit_in_every_warehouse():
    """200 products that sell one unit in 90 days: two warehouses need twice the stock of one."""
    s = shelves(np.ones(200), np.full(200, 50.0), rate=0.85, weeks=2.0)
    assert set(s.cheapest_levels(0.5)) <= {0, 1}
    assert 2 * s.value(0.5) / s.value(1.0) == pytest.approx(2.0, abs=0.03)


@pytest.mark.parametrize("seed", range(5))
def test_no_other_stock_with_the_same_in_stock_rate_is_cheaper(seed):
    rng = np.random.default_rng(seed)
    s = shelves(rng.integers(1, 20, 3), rng.uniform(5, 300, 3), rate=float(rng.uniform(0.6, 0.95)), weeks=2.0)
    best = s.cheapest_levels(0.5)
    reached, value = s.found(0.5, best), s.value(0.5, best)
    assert reached >= s.rate and best.max() < 7
    for other in itertools.product(range(8), repeat=3):
        levels = np.array(other)
        assert s.found(0.5, levels) < reached - 1e-12 or s.value(0.5, levels) >= value - 1e-9


def test_money_goes_where_it_serves_most_orders():
    """Same sales, very different prices: the cheap product gets more units."""
    cheap, dear = shelves([ONE_A_WEEK] * 2, [10.0, 1000.0], rate=0.8).cheapest_levels(1.0)
    assert cheap > dear


def test_the_straight_line_finds_a_straight_line_for_every_place():
    fixed, growing, error = stock.straight_line(lambda size: np.array([300 + 700 * size, 20 + 5 * size]))
    assert fixed == pytest.approx([300, 20]) and growing == pytest.approx([700, 5]) and error == pytest.approx(0, abs=1e-9)


def test_the_error_of_the_straight_line_by_hand():
    """Values 100, 210 and 300 at sizes 0, 1 and 2. In shares of the values the best line misses the
    middle by a little less than 5% and the ends by a little more than 2%."""
    values = {0.0: 100.0, 1.0: 210.0, 2.0: 300.0}
    fixed, growing, error = stock.straight_line(lambda size: np.array([values[float(size)], 50.0]), np.array([0.0, 1.0, 2.0]))
    gaps = [(fixed[0] + growing[0] * size) / value - 1 for size, value in values.items()]
    assert error == pytest.approx(max(abs(g) for g in gaps)) and 0.01 < error < 0.05
    assert gaps[0] > 0 > gaps[1] and gaps[2] > 0


def test_the_line_fits_the_real_shape_of_the_stock_curve():
    rng = np.random.default_rng(3)
    s = shelves(rng.integers(3, 60, 400), rng.uniform(5, 300, 400), weeks=2.0)
    (fixed,), (growing,), error = stock.straight_line(lambda size: np.array([s.value(size)]))
    assert fixed > 0 and growing > 0 and error < 0.2
    for size in (0.05, 0.3, 1.0):
        assert abs((fixed + growing * size) / s.value(size) - 1) <= error + 1e-9
