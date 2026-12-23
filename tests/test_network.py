"""The integer programme against brute force and hand-made cases; costs and stock by hand."""
import numpy as np
import pandas as pd
import pytest

from ecomnet import network as net
from ecomnet import reroute, stock


def problem(cost, within=None, orders=None, **changes):
    cost = np.asarray(cost, dtype=float)
    base = dict(states=list(range(cost.shape[0])), places=list(range(cost.shape[1])),
                weekly_orders=np.asarray(orders if orders is not None else np.ones(len(cost)) * 10.0, dtype=float),
                order_cost=cost, within=np.asarray(within if within is not None else np.full(cost.shape, 0.5), dtype=float),
                site_fee=100.0, block_rent=50.0, block_orders=1000.0, headroom=1.0)
    return net.Problem(**{**base, **changes})


def random_problem(rng, states=5, places=4):
    return problem(rng.uniform(10, 40, (states, places)), rng.uniform(0.1, 0.9, (states, places)), rng.uniform(10, 100, states),
                   site_fee=rng.uniform(50, 3000), block_rent=rng.uniform(50, 2000), block_orders=rng.uniform(60, 250),
                   headroom=rng.uniform(1.0, 1.4))


def test_obvious_choice():
    """Two groups of states, each much cheaper from its own warehouse; the fee is small."""
    p = problem([[1, 90, 95], [1, 90, 95], [90, 1, 95], [90, 1, 95]], site_fee=1.0, block_rent=1.0)
    plan = net.solve(p)
    assert plan.open == [0, 1] and plan.serve == [0, 0, 1, 1]


def test_a_high_fee_leaves_one_warehouse():
    p = problem([[1, 9, 9], [9, 1, 9], [9, 9, 1]], site_fee=1e5)
    assert len(net.solve(p).open) == 1


@pytest.mark.parametrize("seed", range(24))
def test_solver_equals_brute_force(seed):
    rng = np.random.default_rng(seed)
    p = random_problem(rng)
    target = float(rng.uniform(0.4, 0.8)) if seed % 3 else None
    count = int(rng.integers(1, 5)) if seed % 2 else None
    ours, truth = net.solve(p, count, target), net.brute_force(p, count, target)
    assert (ours is None) == (truth is None)
    if ours is not None:
        assert net.running_cost(p, ours) == pytest.approx(net.running_cost(p, truth), abs=1e-6)
        assert set(ours.serve) == set(ours.open)                      # no empty warehouse, no closed one in use
        assert count is None or len(ours.open) == count
        assert target is None or net.service(p, ours.serve) >= target - 1e-7


def test_fastest_maximises_the_share_in_time():
    p = problem([[1, 50], [1, 50]], within=[[0.2, 0.9], [0.2, 0.9]])
    assert net.solve(p, 1).open == [0]
    assert net.solve(p, 1, fastest=True).open == [1]


def test_impossible_target_gives_none():
    p = problem([[1, 2], [2, 1]], within=[[0.4, 0.5], [0.5, 0.4]])
    assert net.solve(p, target=0.51) is None
    assert net.best_plan(p, target=0.51, largest=2) is None
    assert net.greedy(p, target=0.51, largest=2) is None


def test_space_is_one_block_or_in_proportion():
    p = problem(np.ones((3, 2)), orders=[100, 2000, 300], block_orders=1000, headroom=1.2)
    plan = net.Plan(open=[0, 1], serve=[0, 1, 0])
    assert net.space_needed(p, plan).tolist() == pytest.approx([1.0, 2.4])
    month = 2 * p.site_fee + 3.4 * p.block_rent
    assert net.building_cost(p, plan) == pytest.approx(month / (2400 * 52 / 12))


def test_running_cost_by_hand():
    p = problem([[10, 99], [99, 20]], orders=[30, 10])
    plan = net.Plan(open=[0, 1], serve=[0, 1])
    variable = 0.75 * 10 + 0.25 * 20
    assert net.running_cost(p, plan) == pytest.approx(variable + (2 * 100 + 2 * 50) / (40 * 52 / 12))
    assert net.service(p, [0, 1]) == pytest.approx(0.5)


def test_stock_grows_with_the_square_root_of_the_number_of_warehouses():
    assert stock.network_factor([1.0]) == pytest.approx(1.0)
    assert stock.network_factor([0.25] * 4) == pytest.approx(2.0)
    assert stock.network_factor([0.64, 0.36]) == pytest.approx(1.4)
    assert stock.network_factor([30, 10, 0]) == pytest.approx(np.sqrt(0.75) + np.sqrt(0.25))


def test_safety_stock_by_hand(assume):
    a = {**assume, "in_stock_rate": 0.95, "replenish_weeks": 4.0, "holding_rate_year": 0.24}
    # 90 units in 90 days = 7 a week; 28 units in four weeks; spare = 1.645 * sqrt(28)
    value = stock.one_warehouse_value([90], [10.0], a)
    assert value == pytest.approx(1.6449 * np.sqrt(28) * 10, rel=1e-4)
    assert stock.one_warehouse_value([90], [10.0], a, volume=4.0) == pytest.approx(2 * value)
    assert stock.cost_per_month(value, [0.25] * 4, a) == pytest.approx(2 * value * 0.24 / 12)


def test_late_new_stock_lowers_the_in_stock_rate(assume):
    a = {**assume, "in_stock_rate": 0.95}
    units = [90, 9, 1]
    assert stock.in_stock_when_late(units, 0.5, a, 1.0) == pytest.approx(0.95)
    rates = [stock.in_stock_when_late(units, 0.5, a, s) for s in (1.0, 1.3, 1.7, 2.5)]
    assert rates == sorted(rates, reverse=True) and rates[-1] < 0.8


def test_best_plan_includes_the_stock_cost():
    """Without stock two warehouses win by a little; the stock cost turns it around."""
    cost = [[1.0, 3.0], [3.0, 1.0]]
    p = problem(cost, site_fee=10.0, block_rent=10.0, orders=[100, 100])
    assert net.best_plan(p, largest=2).open == [0, 1]
    p.stock_single = 5000.0
    assert len(net.best_plan(p, largest=2).open) == 1


def test_simple_rules_are_feasible_and_never_better_than_the_solver():
    rng = np.random.default_rng(3)
    hits = 0
    for _ in range(25):
        p = random_problem(rng, 8, 6)
        target = float(rng.uniform(0.4, 0.65))
        exact = net.solve(p, None, target)
        first = net.greedy(p, target)
        if exact is None or first is None:
            continue
        second = net.local_search(p, first, target)
        for plan in (first, second):
            assert net.service(p, plan.serve) >= target - 1e-9
            assert net.running_cost(p, plan) >= net.running_cost(p, exact) - 1e-6
            assert set(plan.serve) == set(plan.open)
        assert net.running_cost(p, second) <= net.running_cost(p, first) + 1e-9
        hits += net.running_cost(p, second) < 1.02 * net.running_cost(p, exact)
    assert hits >= 15


def test_greedy_takes_the_best_city_each_time():
    """City 2 is the best single choice, city 1 the best partner; city 0 is never worth it."""
    p = problem([[8, 9, 1], [8, 9, 1], [8, 1, 9], [8, 1, 9], [9, 9, 1]], site_fee=1.0, block_rent=1.0)
    assert net.greedy(p).open == [1, 2]
    dear = problem([[2, 1], [1, 2], [2, 1]], site_fee=1e4)
    assert net.greedy(dear).open == [1]


def test_greedy_prefers_the_fastest_while_the_target_is_out_of_reach():
    """No single city reaches 60%. City 2 is the fastest start, and with city 1 the target is met."""
    p = problem([[1, 9, 5], [1, 9, 5]], within=[[0.1, 0.9, 0.5], [0.1, 0.1, 0.5]], site_fee=1.0, block_rent=1.0)
    assert net.greedy(p, target=0.6).open == [1, 2]


def test_local_search_adds_closes_and_swaps():
    cheap = problem([[1, 9, 8], [1, 9, 8], [9, 1, 8], [9, 1, 8]], site_fee=1.0, block_rent=1.0)
    assert net.local_search(cheap, net.Plan(open=[2], serve=[2] * 4)).open == [0, 1]              # add and close
    assert net.local_search(cheap, net.Plan(open=[0, 1, 2], serve=[0, 2, 1, 1])).open == [0, 1]
    # a second city is too dear and state 0 still prefers city 0, so only a swap leads to city 1
    p = problem([[1.0, 1.5], [9.0, 1.0]], site_fee=800.0)
    assert net.local_search(p, net.Plan(open=[0], serve=[0, 0])).open == [1]


def test_assign_states_takes_the_cheapest_then_buys_speed():
    p = problem([[10, 11], [10, 30]], within=[[0.1, 0.9], [0.1, 0.9]])
    assert net.assign_states(p, [0, 1]).serve == [0, 0]
    assert net.assign_states(p, [0, 1], target=0.45).serve == [1, 0]      # the cheap switch first
    assert net.assign_states(p, [0, 1], target=0.95) is None


@pytest.fixture(scope="module")
def real_shape(orders, capitals, learned):
    """The planning problem built from the invented orders with the project's own code."""
    freight, days = learned
    moved = reroute.ship_from_all(orders, capitals, freight, days)
    places = [c["state"] for c in capitals]
    weekly = orders.to_state.value_counts().reindex(places).to_numpy(dtype=float)
    products = pd.DataFrame({"units": [90, 30], "price": [50.0, 80.0]})
    return orders, moved, places, weekly, products


def test_build_problem_averages_per_state(real_shape, assume):
    orders, moved, places, weekly, products = real_shape
    p = net.build_problem(orders, moved, places, weekly, assume, products)
    s, w = places.index("BA"), places.index("PE")
    mine = (orders.to_state == "BA").to_numpy()
    keep = assume["in_stock_rate"]
    freight = keep * moved["freight"][mine, w].mean() + (1 - keep) * orders.freight[mine].mean()
    linehaul = (orders.kg[mine] / 1000 * moved["seller_km"][mine, w]).mean() * assume["linehaul_per_tonne_km"]
    assert p.order_cost[s, w] == pytest.approx(freight + keep * (linehaul + assume["handling_per_order"]), rel=1e-5)
    days = orders.pay_days[mine] + assume["warehouse_dispatch_days"] + moved["transit"][mine, w]
    late = (orders.total_days[mine] <= assume["service_days"]).mean()
    assert p.within[s, w] == pytest.approx(keep * (days <= assume["service_days"]).mean() + (1 - keep) * late, abs=1e-9)
    assert p.detail["days"][s, w] == pytest.approx(keep * days.mean() + (1 - keep) * orders.total_days[mine].mean(), rel=1e-5)


def test_description_adds_up(real_shape, assume):
    orders, moved, places, weekly, products = real_shape
    p = net.build_problem(orders, moved, places, weekly, assume, products)
    plan = net.solve(p, 3)
    d = net.describe(p, plan)
    assert d["count"] == 3 == len(d["warehouses"])
    assert sum(d["cost_parts"].values()) == pytest.approx(d["cost_per_order"], abs=0.003)
    assert d["cost_per_order"] == pytest.approx(net.total_cost(p, plan), abs=0.001)
    assert sum(d["order_share"].values()) == pytest.approx(1.0, abs=0.001)
    assert sorted(s for part in d["serves"].values() for s in part) == places


def test_more_volume_spreads_the_fixed_cost(real_shape, assume):
    orders, moved, places, weekly, products = real_shape
    small = net.build_problem(orders, moved, places, weekly, assume, products)
    large = net.build_problem(orders, moved, places, weekly, assume, products, volume=9.0)
    plan = net.solve(small, 2)
    assert net.building_cost(large, plan) < net.building_cost(small, plan)
    assert net.stock_cost(large, plan) == pytest.approx(net.stock_cost(small, plan) / 3)   # 1 / sqrt(9)
    assert np.allclose(small.order_cost, large.order_cost)


def test_a_state_without_orders_is_reported(real_shape, assume):
    orders, moved, places, weekly, products = real_shape
    keep = (orders.to_state != "RR").to_numpy()
    fewer = {k: v[keep] for k, v in moved.items()}
    with pytest.raises(ValueError, match="RR"):
        net.build_problem(orders[keep], fewer, places, weekly, assume, products)
