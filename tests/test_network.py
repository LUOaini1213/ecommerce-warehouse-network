"""The integer programme against brute force and hand-made cases; buildings, trucks and volumes by hand."""
import numpy as np
import pandas as pd
import pytest

from ecomnet import network as net
from ecomnet import reroute, stock
from ecomnet.formulas import DaysFormula, FreightFormula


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


class FlatShelves:
    """Stock that costs the same per warehouse, whatever its size."""
    def __init__(self, reais_per_month):
        self.reais = reais_per_month

    def value(self, size):
        return self.reais


def test_best_plan_includes_the_stock_cost():
    """Without stock two warehouses win by a little; the stock of a second warehouse turns it around."""
    cost = [[1.0, 3.0], [3.0, 1.0]]
    p = problem(cost, site_fee=10.0, block_rent=10.0, orders=[100, 100])
    assert net.best_plan(p, largest=2).open == [0, 1]
    p.shelves, p.holding_rate = FlatShelves(5000.0), 12.0            # 12 per year = 1 per month
    assert net.stock_cost(p, net.Plan([0, 1], [0, 1])) == pytest.approx(10_000 / (200 * 52 / 12))
    assert len(net.best_plan(p, largest=2).open) == 1


def test_sizes_of_the_warehouses_follow_the_volume():
    p = problem(np.ones((3, 2)), orders=[100, 200, 100], volume=5.0)
    assert net.warehouse_sizes(p, net.Plan([0, 1], [0, 1, 0])).tolist() == [2.5, 2.5]


# ---------- trucks from the sellers to the warehouses ----------

TRUCK = {"truck_km": 3.0, "truck_full_tonnes": 5.0, "shared_truck_tonne_km": 3.0}


@pytest.fixture()
def lanes():
    """Two customer states that buy from their own sellers, 2 kg per order. Every seller state is
    100 km from its own warehouse and 500 km from the other one."""
    tonnes = np.array([[0.002, 0.0], [0.0, 0.002]])
    km = np.array([[100.0, 500.0], [500.0, 100.0]])                   # seller state x warehouse
    return net.Lanes(tonnes, tonnes[:, :, None] * km[None, :, :], TRUCK)


def test_share_a_truck_or_hire_one():
    """0.2 tonnes share a truck at 3 per tonne-km. Two tonnes hire one at 3 per km: 1.5 per tonne-km. Five fill it."""
    assert reroute.truck_price(np.array([0.0, 0.2, 1.0, 2.0, 5.0, 60.0]), TRUCK).tolist() == [3.0, 3.0, 3.0, 1.5, 0.6, 0.6]
    cheap_sharing = {**TRUCK, "shared_truck_tonne_km": 0.5}
    assert reroute.truck_price(np.array([0.2, 5.0]), cheap_sharing).tolist() == [0.5, 0.5]


def test_truck_costs_by_hand(lanes):
    orders = np.array([1000.0, 250.0])                                # 2 tonnes and half a tonne a week
    everything_from_0 = 2.0 * 100 * 1.5 + 0.5 * 500 * 3.0             # the large lane hires a truck, the small one shares
    each_from_its_own = 2.0 * 100 * 1.5 + 0.5 * 100 * 3.0
    assert lanes.per_week([0, 0], orders) == pytest.approx(everything_from_0)
    assert lanes.per_week([0, 1], orders) == pytest.approx(each_from_its_own)
    assert lanes.average_price(orders) == pytest.approx(everything_from_0 / (2.0 * 100 + 0.5 * 500))
    # the average price is taken from the warehouse in the state that sends most goods
    other_way_round = 2.0 * 100 * 1.5 + 0.5 * 500 * 3.0
    assert lanes.average_price(orders[::-1] * [1.0, 2.0]) == pytest.approx((4.0 * 100 * 0.75 + 0.5 * 500 * 3.0) / (4.0 * 100 + 0.5 * 500))
    assert lanes.per_week([1, 1], orders[::-1]) == pytest.approx(other_way_round)
    # ten times the orders: the large lane needs four full trucks, the small lane fills one
    assert lanes.per_week([0, 1], 10 * orders) == pytest.approx(20.0 * 100 * 0.6 + 5.0 * 100 * 0.6)


def test_the_full_cost_uses_the_real_truck_loads(lanes):
    orders = np.array([1000.0, 250.0])
    guess = lanes.average_price(orders) * lanes.tonne_km.sum(axis=1)
    p = problem(10.0 + guess, orders=orders, lanes=lanes, detail={"linehaul": guess})
    plan = net.Plan([0, 1], [0, 1])
    assert net.linehaul_cost(p, plan) == pytest.approx(lanes.per_week([0, 1], orders) / 1250)
    assert net.total_cost(p, plan) == pytest.approx(10.0 + net.linehaul_cost(p, plan) + net.building_cost(p, plan))


# ---------- volumes at which one plan overtakes another ----------

def test_first_volume_finds_the_crossing_and_not_the_next_step():
    assert net.first_volume(lambda v: 7.3 - v) == pytest.approx(7.3, rel=1e-6)
    assert net.first_volume(lambda v: 1.0) is None
    assert net.first_volume(lambda v: -1.0) == 1.0


def test_a_third_warehouse_can_pay_before_a_second_one():
    """Cost = a + b / volume. Three warehouses beat one from volume 2 on, two alone only from volume 30."""
    cost = lambda count, volume: {1: 10.0 + 1 / volume, 2: 9.9 + 4 / volume, 3: 8.0 + 5 / volume, 4: 9.0 + 9 / volume}[count]
    pays = net.volumes_at_which_more_pay(cost, [1, 2, 3, 4])
    assert pays["2"] == pays["3"] == pytest.approx(2.0, rel=1e-6)
    assert pays["4"] is None and set(pays) == {"2", "3", "4"}


def test_a_plan_with_too_few_warehouses_is_the_fastest_and_then_the_cheapest():
    """No single city reaches 90%. Cities 1 and 2 are equally fast, city 2 is cheaper."""
    p = problem([[1, 9, 5], [1, 9, 5]], within=[[0.1, 0.5, 0.5], [0.1, 0.5, 0.5]])
    plan, reached = net.solve_or_fastest(p, 1, 0.9)
    assert plan.open == [2] and not reached
    plan, reached = net.solve_or_fastest(p, 1, 0.05)
    assert plan.open == [0] and reached


def test_plans_are_tried_until_two_more_warehouses_do_not_help():
    p = problem([[1, 9, 9, 9]] * 4, site_fee=500.0)
    tried = net.tried_plans(p, largest=4)
    assert [len(plan.open) for _, plan in tried] == [1, 2, 3]          # 2 and 3 are dearer than 1, so 4 is not tried
    assert tried[0][0] == pytest.approx(net.total_cost(p, tried[0][1]))


def test_frozen_plan_reads_the_results_file():
    plan = net.frozen_plan(["A", "B", "C"], {"A": "C", "B": "A", "C": "C"})
    assert (plan.open, plan.serve) == ([0, 2], [2, 0, 2])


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


def test_local_search_moves_single_states():
    """State 1 is a little cheaper from warehouse 1, so the solver puts it there. But then both
    warehouses are large enough to need the big stock. Only moving state 1 avoids that."""
    class LargeNeedsMore:
        def value(self, size):
            return 100.0 if size < 0.2 else 1000.0
    p = problem([[1.0, 9.0], [1.1, 1.0], [9.0, 1.0]], orders=[1000, 200, 250], within=[[0.9, 0.1], [0.5, 0.5], [0.1, 0.9]],
                site_fee=1.0, block_rent=1.0, shelves=LargeNeedsMore(), holding_rate=12.0)
    start = net.solve(p, 2, 0.8)
    assert start.serve == [0, 1, 1]
    assert net.local_search(p, start, 0.8).serve == [0, 0, 1]


def test_assign_states_takes_the_cheapest_then_buys_speed():
    p = problem([[10, 11], [10, 30]], within=[[0.1, 0.9], [0.1, 0.9]])
    assert net.assign_states(p, [0, 1]).serve == [0, 0]
    assert net.assign_states(p, [0, 1], target=0.45).serve == [1, 0]      # the cheap switch first
    assert net.assign_states(p, [0, 1], target=0.95) is None


def test_seven_days_means_seven_days():
    """Four orders to state A, paid on a Monday at midnight. The warehouse hands over a day later;
    with 5.9, 6.0, 6.1 and 7.5 days on the road they need 6.9, 7.0, 7.1 and 8.5 days in total."""
    orders = pd.DataFrame({
        "to_state": ["A"] * 4 + ["B"], "from_state": "B", "freight": 10.0, "km": 100.0, "kg": 1.0,
        "total_days": [6.0, 7.0, 7.2, 9.0, 1.0], "pay_days": 0.0, "bought_at": pd.Timestamp("2018-05-07")})
    road = np.array([5.9, 6.0, 6.1, 7.5, 1.0])
    moved = {"freight": np.full((5, 2), 9.0), "transit": np.column_stack([road, road]),
             "seller_km": np.full((5, 2), 50.0), "km": np.full((5, 2), 20.0)}
    a = {"service_days": 7, "warehouse_dispatch_days": 1.0, "pickup_days_per_week": 5}
    tables = net.average_tables(orders, moved, ["A", "B"], a)
    assert tables["within"][0].tolist() == [0.5, 0.5]
    assert tables["today"]["within"].tolist() == [0.5, 1.0]
    assert tables["days"][0] == pytest.approx([7.375, 7.375])


@pytest.fixture(scope="module")
def real_shape(orders, capitals, learned, assume):
    """The planning problem built from the invented orders with the project's own code."""
    freight, days = learned
    moved = reroute.ship_from_all(orders, capitals, freight, days)
    places = [c["state"] for c in capitals]
    weekly = orders.to_state.value_counts().reindex(places).to_numpy(dtype=float)
    shelves = stock.Shelves([90, 30, 1], [50.0, 80.0, 120.0], assume["in_stock_rate"], assume["replenish_weeks"])
    return orders, moved, places, weekly, shelves


def build(real_shape, assume, volume=1.0, **changes):
    orders, moved, places, weekly, shelves = real_shape
    assume = {**assume, **changes}
    return net.build_problem(net.average_tables(orders, moved, places, assume), places, weekly, assume, shelves, volume)


def test_build_problem_averages_per_state(real_shape, assume):
    orders, moved, places, _, _ = real_shape
    p = build(real_shape, assume)
    s, w, o = places.index("BA"), places.index("PE"), places.index("SP")
    mine = (orders.to_state == "BA").to_numpy()
    keep = assume["in_stock_rate"]
    freight = keep * moved["freight"][mine, w].mean() + (1 - keep) * orders.freight[mine].mean()
    tonnes = orders.kg[mine].to_numpy() / 1000
    tonne_km = tonnes * moved["seller_km"][mine, w]
    from_sp = (orders.from_state[mine] == "SP").to_numpy()
    assert p.lanes.tonnes[s, o] == pytest.approx(keep * (tonnes * from_sp).mean())
    assert p.lanes.tonne_km[s, o, w] == pytest.approx(keep * (tonne_km * from_sp).mean(), rel=1e-6)
    trucks = p.lanes.average_price(p.weekly_orders) * keep * tonne_km.mean()
    assert p.order_cost[s, w] == pytest.approx(freight + trucks + keep * assume["handling_per_order"], rel=1e-5)
    days = orders.pay_days[mine] + reroute.warehouse_wait(orders, assume)[mine] + moved["transit"][mine, w]
    late = (orders.total_days[mine] <= assume["service_days"]).mean()
    assert p.within[s, w] == pytest.approx(keep * (days <= assume["service_days"]).mean() + (1 - keep) * late, abs=1e-9)
    assert p.detail["days"][s, w] == pytest.approx(keep * days.mean() + (1 - keep) * orders.total_days[mine].mean(), rel=1e-5)


def test_the_weekend_makes_the_warehouse_slower(real_shape, assume):
    weekdays, every_day = build(real_shape, assume), build(real_shape, assume, pickup_days_per_week=7)
    # about 3 of 7 parcels wait: those paid on Friday two days, those paid on Saturday one day
    gap = (weekdays.detail["days"] - every_day.detail["days"]) / assume["in_stock_rate"]
    assert (gap >= -1e-9).all() and 0.2 < (weekdays.share @ gap).mean() < 0.7
    assert (weekdays.within <= every_day.within + 1e-12).all() and weekdays.within.sum() < every_day.within.sum()


def test_description_adds_up(real_shape, assume):
    p = build(real_shape, assume)
    plan = net.solve(p, 3)
    d = net.describe(p, plan)
    assert d["count"] == 3 == len(d["warehouses"])
    assert sum(d["cost_parts"].values()) == pytest.approx(d["cost_per_order"], abs=0.003)
    assert d["cost_per_order"] == pytest.approx(net.total_cost(p, plan), abs=0.001)
    assert sum(d["order_share"].values()) == pytest.approx(1.0, abs=0.001)
    assert sorted(s for part in d["serves"].values() for s in part) == p.places


def test_more_volume_spreads_the_fixed_cost(real_shape, assume):
    small, large = build(real_shape, assume), build(real_shape, assume, volume=9.0)
    plan = net.solve(small, 2)
    assert net.building_cost(large, plan) < net.building_cost(small, plan)
    assert net.stock_cost(large, plan) < net.stock_cost(small, plan)
    assert net.linehaul_cost(large, plan) <= net.linehaul_cost(small, plan)
    assert net.average(large, plan, large.detail["freight"]) == pytest.approx(net.average(small, plan, small.detail["freight"]))
    stock_month = sum(large.shelves.value(size) for size in net.warehouse_sizes(large, plan)) * assume["holding_rate_year"] / 12
    assert net.stock_month(large, plan) == pytest.approx(stock_month)


def test_the_cost_never_falls_below_the_lowest_possible(real_shape, assume):
    plan = net.solve(build(real_shape, assume), 3)
    floor = net.lowest_possible_cost(build(real_shape, assume), plan)
    costs = [net.total_cost(build(real_shape, assume, volume=v), plan) for v in (1, 10, 100, 1000)]
    assert costs == sorted(costs, reverse=True) and costs[-1] > floor
    endless = build(real_shape, assume, volume=1e6)
    endless.shelves, endless.site_fee = None, 0.0
    assert net.total_cost(endless, plan) == pytest.approx(floor, rel=1e-4)


def test_a_state_without_orders_is_reported(real_shape, assume):
    orders, moved, places, _, _ = real_shape
    keep = (orders.to_state != "RR").to_numpy()
    fewer = {k: v[keep] for k, v in moved.items()}
    with pytest.raises(ValueError, match="RR"):
        net.average_tables(orders[keep], fewer, places, assume)
