"""How firm is the choice of cities? The functions of scripts/step4_network.py on small cases by hand."""
import numpy as np
import pytest

import step4_network as step4
from ecomnet import network as net


@pytest.fixture()
def small():
    """States A, B, C with 10, 20 and 10 orders a week; two warehouses in A and C, both open."""
    return net.Problem(
        states=["A", "B", "C"], places=["A", "B", "C"], weekly_orders=np.array([10.0, 20.0, 10.0]),
        order_cost=np.array([[1.0, 7.0, 5.0], [2.0, 6.0, 2.5], [9.0, 8.0, 1.0]]),
        within=np.array([[0.9, 0.3, 0.1], [0.5, 0.6, 0.4], [0.1, 0.2, 0.9]]),
        site_fee=10.0, block_rent=10.0, block_orders=1000.0, headroom=1.0)


PLAN = net.Plan(open=[0, 2], serve=[0, 0, 2])            # 70% in time: 0.25 * 0.9 + 0.5 * 0.5 + 0.25 * 0.9


def test_interchangeable_states_by_hand(small):
    """Moving B to warehouse C costs 0.5 more per order of B and leaves 65% in time. Moving A as well
    is out of the question. C has a warehouse of its own and is not listed."""
    rows = {r["state"]: r for r in step4.borderline_states(small, PLAN, target=0.6)}
    assert set(rows) == {"A", "B"}
    assert (rows["B"]["now"], rows["B"]["other"], rows["B"]["extra_cost_per_order"]) == ("A", "C", pytest.approx(0.5))
    assert rows["B"]["keeps_target"] and not rows["A"]["keeps_target"]
    assert rows["A"]["extra_cost_per_order"] == pytest.approx(4.0)
    # with a target of 68% the cheap move of B is no longer allowed
    assert not {r["state"]: r for r in step4.borderline_states(small, PLAN, target=0.68)}["B"]["keeps_target"]


def test_states_must_be_movable_together(small):
    """Each of two states could move alone, but not both."""
    small.within = np.array([[0.7, 0.3, 0.6], [0.7, 0.6, 0.6], [0.1, 0.2, 0.7]])
    small.order_cost = np.array([[1.0, 7.0, 1.1], [2.0, 6.0, 2.5], [9.0, 8.0, 1.0]])
    rows = step4.borderline_states(small, net.Plan([0, 2], [0, 0, 2]), target=0.64)
    # A first (0.1 dearer): 67.5% in time. Then B as well: 62.5%, below the target of 64%
    assert [(r["state"], r["keeps_target"]) for r in rows] == [("A", True), ("B", False)]


def test_fastest_sets_by_hand(small):
    one, two = step4.fastest_sets(small, 0.7, largest=2)
    assert one["fastest"] == {"cities": ["A"], "share_in_time": 0.5} and one["sets_that_reach_the_target"] == 0
    assert one["second_fastest"] == {"cities": ["C"], "share_in_time": 0.45}
    # A and C: 0.25 * 0.9 + 0.5 * 0.5 + 0.25 * 0.9; A and B: 0.25 * 0.9 + 0.5 * 0.6 + 0.25 * 0.2
    assert two["fastest"] == {"cities": ["A", "C"], "share_in_time": 0.7} and two["sets_that_reach_the_target"] == 1
    assert two["second_fastest"]["share_in_time"] == 0.6 and two["sets_tried"] == 3


def test_swapping_a_city_by_hand(small):
    """C served from B costs 8 instead of 1 per order, a quarter of the orders: 1.75 more on average."""
    assert step4.swap_one_city(small, PLAN, 0.6, keep="A") == [
        {"instead_of": "C", "city": "B", "extra_cost": 1.75, "share_in_time": 0.525, "meets_target": False}]
