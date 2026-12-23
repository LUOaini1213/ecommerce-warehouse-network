"""Simulation: paired luck, closed and overloaded warehouses, slow transport."""
import numpy as np
import pytest

from ecomnet import simulate

POOL = 400


def networks(capacity=10_000.0, monthly=0.0):
    rng = np.random.default_rng(0)
    days, cost, km = rng.uniform(5, 15, POOL), rng.uniform(15, 30, POOL), rng.uniform(300, 2000, POOL)
    direct = dict(direct_days=days, direct_cost=cost, direct_km=km, direct_prep=np.full(POOL, 2.0))
    house = dict(warehouse=np.arange(POOL) % 4 // 3, days=days - 3, cost=cost - 5, km=np.full(POOL, 50.0), prep=np.full(POOL, 1.0),
                 capacity=np.array([capacity, capacity]), in_stock=np.array([0.95, 0.95]), in_stock_slow=np.array([0.7, 0.7]), monthly_cost=monthly)
    return [simulate.Network("today", **direct), simulate.Network("plan", **direct, **house)]


def run(stress, nets=None, futures=range(12), **changes):
    options = dict(pool_size=POOL, weekly_level=200.0, swings=np.array([0.8, 1.0, 1.2, 1.0, 1.0, 0.9, 1.1, 1.0]),
                   slow_rule=lambda km: simulate.slow_factor(km, [0, 300], [1.0, 2.0]), service_days=7, futures=futures, weeks=8)
    return simulate.simulate(nets or networks(), [stress], **{**options, **changes})[:, 0]


def test_running_number():
    assert simulate.running_number(np.array([7, 3, 7, 7, 3])).tolist() == [0, 0, 1, 2, 1]


def test_slow_factor_uses_the_right_band():
    assert simulate.slow_factor(np.array([0, 299, 300, 5000]), [0, 300], [1.0, 2.0]).tolist() == [1, 1, 2, 2]


def test_swings_are_blocks_of_real_weeks():
    swings = np.arange(1.0, 13.0)
    path = simulate.draw_swings(np.random.default_rng(4), swings, 8) * swings.mean()
    assert np.allclose(np.diff(path[:4]), 1) and np.allclose(np.diff(path[4:]), 1)
    assert len(simulate.draw_swings(np.random.default_rng(4), swings, 7)) == 7


def test_plan_is_faster_by_the_expected_amount():
    out = run(simulate.Stress("normal", last_week=8))
    gain = out[:, 0, 0] - out[:, 1, 0]
    assert gain.mean() == pytest.approx(0.95 * 3, abs=0.03)
    saving = out[:, 0, 2] - out[:, 1, 2]
    assert saving.mean() == pytest.approx(0.95 * 5, abs=0.05)


def test_splitting_the_futures_changes_nothing():
    whole = run(simulate.Stress("normal", last_week=8), futures=range(6))
    parts = [run(simulate.Stress("normal", last_week=8), futures=r) for r in (range(0, 2), range(2, 6))]
    assert np.array_equal(whole, np.concatenate(parts))


def test_closing_the_busiest_warehouse_hits_its_share():
    """Three of four orders belong to warehouse 0; while it is closed they go direct."""
    out = run(simulate.Stress("closed", closed="busiest", first_week=2, last_week=6))
    assert (out[:, 0, 0] - out[:, 1, 0]).mean() == pytest.approx(0.95 * 3 * 0.25, abs=0.05)
    other = run(simulate.Stress("closed", closed=1, first_week=2, last_week=6))
    assert (other[:, 0, 0] - other[:, 1, 0]).mean() == pytest.approx(0.95 * 3 * 0.75, abs=0.05)


def test_closure_ends_after_its_weeks():
    """About 143 weekly orders reach warehouse 0. If it opens again, its busiest week shows that load."""
    nets = networks(capacity=100.0)
    options = dict(swings=np.ones(8))
    whole = run(simulate.Stress("closed", closed=0, first_week=0, last_week=8), nets, **options)
    part = run(simulate.Stress("closed", closed=0, first_week=2, last_week=6), nets, **options)
    assert whole[:, 1, 4].mean() == pytest.approx(0.95 * 50 / 100, abs=0.2)      # only the small warehouse works
    assert part[:, 1, 4].mean() > 1.3


def test_long_run_demand_equals_the_forecast():
    """Real swings have an average of 1.4 here; the simulated orders must not grow because of it."""
    nets = networks(monthly=10_000.0)
    out = run(simulate.Stress("n", last_week=8), nets, futures=range(60), swings=np.array([1.0, 1.4, 1.8, 1.4, 1.0, 1.4, 1.8, 1.4]))
    fixed = (out[:, 1, 2] - out[:, 0, 2]).mean() + 0.95 * 5
    assert fixed == pytest.approx(10_000 * 12 / 52 / 200, rel=0.04)


def test_a_warehouse_without_capacity_is_like_today():
    out = run(simulate.Stress("normal", last_week=8), networks(capacity=1e-9))
    assert np.allclose(out[:, 0, 0], out[:, 1, 0]) and np.allclose(out[:, 0, 2], out[:, 1, 2])


def test_capacity_limits_the_orders_per_week():
    """150 of about 200 weekly orders go to warehouse 0, which can handle 60."""
    nets = networks(capacity=60.0)
    out = run(simulate.Stress("normal", last_week=8), nets, swings=np.ones(8))
    expected = (60 + 0.95 * 50) / 200 * 3
    assert (out[:, 0, 0] - out[:, 1, 0]).mean() == pytest.approx(expected, abs=0.08)
    assert out[:, 1, 4].min() > 1.0


def test_more_demand_spreads_the_monthly_cost():
    nets = networks(monthly=10_000.0)
    normal, more = run(simulate.Stress("n", last_week=8), nets), run(simulate.Stress("m", demand=1.3, last_week=8), nets)
    fixed = lambda out: (out[:, 1, 2] - out[:, 0, 2]).mean() + 0.95 * 5
    assert fixed(normal) == pytest.approx(10_000 * 12 / 52 / 200, rel=0.05)
    assert fixed(more) == pytest.approx(fixed(normal) / 1.3, rel=0.05)


def test_slow_transport_hits_the_long_way_and_the_shelves():
    normal, slow = run(simulate.Stress("n", last_week=8)), run(simulate.Stress("s", slow=True, last_week=8))
    direct = networks()[0]
    assert slow[:, 0, 0].mean() == pytest.approx((2 + 2 * (direct.direct_days - 2)).mean(), abs=0.1)
    # 50 km from the warehouse nothing slows down, but only 70% of the products are on the shelf
    expected = 0.7 * (direct.direct_days - 3).mean() + 0.3 * slow[:, 0, 0].mean()
    assert slow[:, 1, 0].mean() == pytest.approx(expected, abs=0.1)
    assert slow[:, 1, 0].mean() > normal[:, 1, 0].mean()


def test_parcels_from_the_warehouse_are_slowed_down_too():
    """The warehouse is 500 km away from its customers, where transport takes twice as long."""
    nets = networks()
    nets[1].km = np.full(POOL, 500.0)
    nets[1].in_stock_slow = np.array([1.0, 1.0])
    slow = run(simulate.Stress("s", slow=True, last_week=8), nets)
    house = nets[1].days
    assert slow[:, 1, 0].mean() == pytest.approx((1 + 2 * (house - 1)).mean(), abs=0.1)


def test_interval():
    out = simulate.interval(np.arange(1001.0))
    assert out == {"average": 500.0, "low": 25.0, "high": 975.0}
