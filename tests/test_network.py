"""The choice of warehouses: small cases by hand, the solver against brute force, the ladder of prices."""
import itertools

import numpy as np
import pandas as pd
import pytest

from ecomnet import network as net

DIRECT = net.DIRECT


def problem(cost, saved, orders=None, **changes):
    """States x places: `cost` is the extra cost and `saved` the days saved, both per order of the state."""
    cost, saved = np.asarray(cost, dtype=float), np.asarray(saved, dtype=float)
    orders = np.full(len(cost), 12 / 52 * 100) if orders is None else np.asarray(orders, dtype=float)     # 100 a month from every state
    base = dict(states=[f"s{i}" for i in range(cost.shape[0])], places=[f"w{i}" for i in range(cost.shape[1])], weekly_orders=orders,
                through=np.ones(cost.shape), days_saved=saved, parts={"parcels": cost}, monthly_fee=100.0)
    return net.Problem(**{**base, **changes})


def random_problem(rng, states=5, places=4):
    return problem(rng.uniform(-3, 12, (states, places)), rng.uniform(-1, 4, (states, places)), rng.uniform(10, 100, states), through=rng.uniform(0.3, 1, (states, places)),
                   monthly_fee=rng.uniform(40, 2400), goods_fixed=rng.uniform(0, 300, places), goods_growing=rng.uniform(0, 900, places))


def brute_force(p, price):
    """Every state tries every place and shipping directly."""
    plans = (net.Plan(serve) for serve in itertools.product(range(DIRECT, len(p.places)), repeat=len(p.states)))
    return min(net.net_cost(p, plan, price) for plan in plans)


# ---------- every state may stay direct ----------

TWO = dict(cost=[[1.0, 9.0], [9.0, 1.0]], saved=[[2.0, 0.0], [0.0, 1.0]])
# Two states with half of the orders each. A warehouse costs 100 a month, or 0.5 per order of the country.
# Warehouse 0 saves state 0 two days for 1 real: 1 day per order for 0.5 + 0.5 = 1 real. Worth it from 1 real per day.
# Warehouse 1 saves state 1 one day for 1 real: 0.5 days for 1 real. Worth it from 2 reais per day.


def test_nothing_is_opened_if_speed_is_worth_nothing():
    plan = net.solve(problem(**TWO), 0.0)
    assert plan.open == [] and plan.serve == (DIRECT, DIRECT)
    assert net.extra_cost(problem(**TWO), plan) == 0 and net.days_saved(problem(**TWO), plan) == 0


@pytest.mark.parametrize("price, serve", [(0.99, (DIRECT, DIRECT)), (1.01, (0, DIRECT)), (1.99, (0, DIRECT)), (2.01, (0, 1))])
def test_each_state_uses_a_warehouse_only_if_it_is_worth_it(price, serve):
    """Between 1 and 2 reais per day state 1 stays with its sellers although warehouse 0 is open."""
    assert net.solve(problem(**TWO), price).serve == serve


def test_a_warehouse_that_is_slower_is_never_used():
    p = problem([[1.0], [-5.0]], [[3.0], [-1.0]])
    assert net.solve(p, 50.0).serve == (0, DIRECT)                      # 5 reais cheaper, but a day slower: not worth it at 50 per day
    assert net.solve(p, 4.0).serve == (0, 0)                            # at 4 per day the saving counts more than the day


def test_a_warehouse_can_open_because_it_is_cheaper():
    assert net.solve(problem([[-3.0]], [[0.0]]), 0.0).open == [0]       # saves 3 reais per order and costs 1


# ---------- the numbers of a plan ----------

def test_costs_and_days_by_hand():
    """State 0 has three quarters of 400 orders a month and uses warehouse 1, state 1 ships directly."""
    p = problem([[9.0, 2.0], [9.0, 9.0]], [[0.0, 1.5], [0.0, 0.0]], np.array([300, 100]) * 12 / 52, goods_fixed=[5.0, 80.0], goods_growing=[5.0, 40.0])
    plan = net.Plan((1, DIRECT))
    assert net.days_saved(p, plan) == pytest.approx(0.75 * 1.5)
    assert net.warehouse_sizes(p, plan) == {1: pytest.approx(0.75)}
    parts = net.cost_parts(p, plan, exact=False)
    assert parts == pytest.approx({"parcels": 0.75 * 2.0, "monthly_fee": 100 / 400, "goods": (80 + 0.75 * 40) / 400})
    assert net.net_cost(p, plan, 10.0) == pytest.approx(sum(parts.values()) - 10 * 0.75 * 1.5)


def test_planned_orders_depend_on_the_warehouse():
    """Every warehouse stocks other goods. State 1 could send 20% of its 500 orders from warehouse 0, but 40% from
    warehouse 1, which it uses."""
    p = problem(np.ones((3, 2)), np.ones((3, 2)), [100, 500, 60], through=np.array([[0.5, 0.1], [0.2, 0.4], [0.3, 0.1]]))
    assert net.planned_orders(p, net.Plan((0, 1, 0))) == pytest.approx({0: 50 + 18, 1: 200})
    assert net.planned_orders(p, net.Plan((0, DIRECT, DIRECT))) == pytest.approx({0: 50})


def test_the_monthly_fee_is_paid_for_every_warehouse():
    """200 orders a month. The second warehouse is worth it from 2 reais per day at 100 reais a month, from 3 at 200."""
    p, plan = problem(**TWO, monthly_fee=200.0), net.Plan((0, 1))
    assert net.cost_parts(p, plan)["monthly_fee"] == pytest.approx(2 * 200 / 200)
    assert [round(price, 6) for price, _ in net.ladder(p, 20, 2)] == [1.5, 3.0]


@pytest.mark.parametrize("seed", range(24))
def test_solver_equals_brute_force(seed):
    rng = np.random.default_rng(seed)
    p, price = random_problem(rng), rng.uniform(0, 12)
    assert net.net_cost(p, net.solve(p, price), price) == pytest.approx(brute_force(p, price), abs=1e-7)


# ---------- the goods inside the programme and afterwards ----------

def test_the_fixed_part_of_the_goods_counts_for_every_warehouse():
    """Without costs for the goods the second warehouse is worth it from 2 reais per day. A fixed 50 reais a
    month makes it 2.5, costs that only grow with the orders of the warehouse 2.25."""
    opens = lambda **goods: [round(price, 6) for price, plan in net.ladder(problem(**TWO, **goods), 20, 2)]
    assert opens() == [1.0, 2.0]
    assert opens(goods_fixed=50.0) == [1.25, 2.5]
    assert opens(goods_growing=50.0) == [1.125, 2.25]


def test_goods_can_cost_more_in_a_far_place():
    """Bringing goods to warehouse 0 costs 150 reais a month more: now warehouse 1 is worth it first."""
    steps = net.ladder(problem(**TWO, goods_fixed=[150.0, 0.0]), 20, 2)
    assert [(round(price, 6), plan.open) for price, plan in steps] == [(1.75, [0]), (2.0, [0, 1])]
    steps = net.ladder(problem(**TWO, goods_fixed=[250.0, 0.0]), 20, 2)
    assert [(round(price, 6), plan.open) for price, plan in steps] == [(2.0, [1]), (2.25, [0, 1])]


def test_the_curve_is_used_afterwards_and_the_line_inside():
    p = problem(**TWO, goods_fixed=50.0, goods_growing=100.0, goods_curve=lambda size: np.array([1000.0, 5.0]) * size ** 2)
    plan = net.Plan((0, DIRECT))
    assert net.cost_parts(p, plan, exact=False)["goods"] == pytest.approx((50 + 100 * 0.5) / 200)
    assert net.cost_parts(p, plan)["goods"] == pytest.approx(1000 * 0.25 / 200)
    assert net.net_cost(p, plan, 0.0) == pytest.approx(net.extra_cost(p, plan, exact=False))


# ---------- the ladder ----------

def test_turning_points_by_hand():
    p = problem(**TWO)
    assert [(round(price, 9), plan.serve) for price, plan in net.turning_points(p, 10.0)] == [(1.0, (0, DIRECT)), (2.0, (0, 1))]
    assert list(net.turning_points(p, 0.5)) == []                      # nothing is worth it up to half a real
    assert [plan.open for _, plan in net.ladder(p, 10.0, 1)] == [[0]]  # no more than one warehouse asked for


def test_the_ladder_skips_plans_that_only_add_a_state():
    """State 1 joins warehouse 0 from 8 reais per day on. That is a turning point, but no new warehouse."""
    p = problem([[1.0, 50.0], [4.0, 50.0]], [[2.0, 0.0], [0.5, 0.0]])
    assert [(round(price, 9), plan.serve) for price, plan in net.turning_points(p, 20.0)] == [(1.0, (0, DIRECT)), (8.0, (0, 0))]
    assert [plan.serve for _, plan in net.ladder(p, 20.0, 3)] == [(0, DIRECT)]


@pytest.mark.parametrize("seed", range(6))
def test_between_two_turning_points_nothing_is_better(seed):
    """With seed 4 the first warehouse already pays at a price of 0, because it is cheaper than shipping directly."""
    p = random_problem(np.random.default_rng(100 + seed), 7, 5)
    points = list(net.turning_points(p, 25.0))
    assert (points[0][0] == 0) == bool(net.solve(p, 0.0).open) == (seed == 4)
    points = points if seed == 4 else [(0.0, net.solve(p, 0.0)), *points]
    assert [price for price, _ in points] == sorted(price for price, _ in points)
    for (start, plan), end in zip(points, [price for price, _ in points[1:]] + [25.0]):
        middle = (start + end) / 2
        assert net.net_cost(p, plan, middle) == pytest.approx(net.net_cost(p, net.solve(p, middle), middle), abs=1e-6)


def test_only_some_cities_may_be_used():
    p = net.only(problem(**TWO, goods_curve=lambda size: np.array([7.0, 11.0]) * size, through=np.array([[0.9, 0.8], [0.7, 0.6]])), [1])
    assert net.cost_parts(p, net.Plan((DIRECT, 0)))["goods"] == pytest.approx(11 * 0.5 / 200)
    assert net.planned_orders(p, net.Plan((DIRECT, 0))) == pytest.approx({0: 0.6 * p.weekly_orders[1]})
    assert p.places == ["w1"] and [(round(price, 9), plan.serve) for price, plan in net.ladder(p, 10, 2)] == [(2.0, (DIRECT, 0))]


def test_best_finished_plan_for_every_price():
    """Extra cost and days saved of step one and four plans. Plan 1: 10 reais per day. Plan 3 costs 20
    more than plan 1 and saves one more day. Plan 2 is dearer than the way between them, plan 4 is slower than plan 3."""
    assert net.best_by_price([0, 10, 28, 30, 31], [0, 1, 1.5, 2, 1.9]) == [(0.0, 0), (10.0, 1), (20.0, 3)]
    assert net.best_by_price([0, 5], [0, -1]) == [(0.0, 0)]


# ---------- other ways to find the best plan ----------

@pytest.mark.parametrize("seed", range(8))
def test_trying_all_sets_finds_the_same(seed):
    rng = np.random.default_rng(200 + seed)
    p, price = random_problem(rng, 7, 5), rng.uniform(0, 15)
    lowest, tried = net.try_all_sets(p, price, 5)
    assert lowest == pytest.approx(net.net_cost(p, net.solve(p, price), price), abs=1e-7) and tried == 2 ** 5


def test_greedy_adds_the_best_warehouse_first_and_can_be_wrong():
    """Warehouse 2 is a compromise and the best single choice. Together, 0 and 1 are better without it."""
    p = problem([[0.0, 50, 0.6], [50, 0.0, 0.6]], [[3.0, 0, 2.6], [0, 3.0, 2.6]])
    assert net.greedy(p, 1.0).serve == (2, 2) and net.solve(p, 1.0).serve == (0, 1)
    assert net.greedy(problem(**TWO), 1.5).serve == (0, DIRECT) and net.greedy(problem(**TWO), 3.0).serve == (0, 1)


def test_greedy_is_never_better_than_the_solver():
    gaps = []
    for seed in range(20):
        rng = np.random.default_rng(300 + seed)
        p, price = random_problem(rng, 8, 8), rng.uniform(2, 15)
        gaps.append(net.net_cost(p, net.greedy(p, price), price) - net.net_cost(p, net.solve(p, price), price))
    assert min(gaps) > -1e-7 and max(gaps) > 1e-3


# ---------- from orders to the tables of the programme ----------

ASSUME = {"service_days": 7, "warehouse_dispatch_days": 1.0, "pickup_days_per_week": 5, "in_stock_rate": 0.8, "shared_truck_tonne_km": 2.0, "handling_per_unit": 1.5, "fee_per_parcel": 20.0, "monthly_fee": 150.0}
EVERYWHERE = np.ones((4, 2), dtype=bool)


@pytest.fixture()
def few_orders():
    """Three orders to A and one to B, all from sellers in B, paid on a Monday. The sellers need 3, 0.5, 1 and 1 days."""
    orders = pd.DataFrame({"to_state": ["A", "A", "A", "B"], "from_state": "B", "freight": [20.0, 30.0, 40.0, 10.0], "kg": [1.0, 2.0, 3.0, 4.0], "items": [1, 2, 1, 1],
                           "pay_days": 0.0, "prep_days": [3.0, 0.5, 1.0, 1.0], "transit_days": [8.0, 6.0, 7.0, 1.0], "bought_at": pd.Timestamp("2018-05-07")})
    moved = {"transit": np.array([[2.0, 8], [3, 6], [1, 7], [4, 1]]), "freight": np.array([[15.0, 20], [24, 30], [25, 40], [12, 10]]), "seller_km": np.array([[100.0, 0]] * 4)}
    return orders, moved


def test_only_stocked_orders_can_leave_from_a_warehouse(few_orders):
    """The third order to A contains a product that is not stocked: it changes nothing. The others save
    8 + 1 - (2 + 1) = 6 and 6 + 0.5 - (3 + 1) = 2.5 days, and 80% of them find their goods."""
    orders, moved = few_orders
    t = net.averages(orders, EVERYWHERE & np.array([[True], [True], [False], [True]]), moved, ["A", "B"], ASSUME)
    assert t["through"] == pytest.approx(np.array([[0.8 * 2 / 3] * 2, [0.8] * 2]))
    assert t["direct_days"] == pytest.approx([(9 + 6.5 + 8) / 3, 2])     # step one: the first seller needs one day instead of three
    assert t["days_saved"][0] == pytest.approx([0.8 * (6 + 2.5) / 3, 0.8 * (0 - 0.5) / 3])
    assert t["parcels"][0] == pytest.approx([0.8 * (-5 - 6) / 3, 0])
    assert t["tonne_km"][0] == pytest.approx([0.8 * (0.1 + 0.2) / 3, 0])
    assert t["units"][0] == pytest.approx([0.8 * (1 + 2) / 3] * 2)      # the second order has two units


def test_every_warehouse_stocks_other_goods(few_orders):
    """All sellers sit in B, so a warehouse there would leave their goods out. Only warehouse A changes something."""
    orders, moved = few_orders
    t = net.averages(orders, EVERYWHERE & np.array([True, False]), moved, ["A", "B"], ASSUME)
    assert t["through"] == pytest.approx(np.array([[0.8, 0], [0.8, 0]]))
    assert all((t[key][:, 1] == 0).all() and (t[key][0, 0] != 0) for key in ("days_saved", "parcels", "tonne_km", "units"))


def test_weights_count_an_order_several_times(few_orders):
    orders, moved = few_orders
    t = net.averages(orders, EVERYWHERE & np.array([[True], [True], [False], [True]]), moved, ["A", "B"], ASSUME, weight=np.array([2.0, 0, 1, 1]))
    assert t["through"][0, 0] == pytest.approx(0.8 * 2 / 3) and t["days_saved"][0, 0] == pytest.approx(0.8 * 6 * 2 / 3)


def test_a_state_without_past_orders_is_reported(few_orders):
    orders, moved = few_orders
    with pytest.raises(ValueError, match="C"):
        net.averages(orders, np.ones((4, 3)), {k: np.column_stack([v, v[:, 0]]) for k, v in moved.items()}, ["A", "B", "C"], ASSUME)


def test_the_assumptions_reach_the_programme(few_orders):
    orders, moved = few_orders
    tables = net.averages(orders, EVERYWHERE, moved, ["A", "B"], ASSUME)
    curve = lambda size: np.array([100.0, 300.0]) + 50 * size ** 2
    p = net.build_problem(tables, ["A", "B"], [30.0, 10.0], ASSUME, curve, (np.array([90.0, 290.0]), np.array([55.0, 65.0]), 0.1))
    assert p.parts["trucks"] == pytest.approx(2.0 * tables["tonne_km"]) and p.parts["handling"][0] == pytest.approx([0.8 * (1 + 2 + 1) / 3 * 1.5] * 2)
    assert p.goods_month(1, 0.4) == pytest.approx(300 + 50 * 0.16) and p.goods_month(1, 0.4, exact=False) == pytest.approx(290 + 65 * 0.4)
    assert p.parts["fee"] == pytest.approx(np.full((2, 2), 0.8 * 20)) and p.monthly_fee == 150.0
