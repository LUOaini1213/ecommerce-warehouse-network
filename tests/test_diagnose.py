"""Slow-route rule: finds planted problems, stays quiet otherwise, never looks ahead."""
import numpy as np
import pandas as pd
import pytest

import step7_diagnose
from ecomnet import diagnose

PERIODS = 9


def quiet_routes(rng, size=200):
    def parcels():
        prep, road = rng.uniform(1, 3, size), rng.lognormal(2, 0.3, size)
        return np.column_stack([prep, road, prep + road + 0.2, rng.uniform(400, 600, size)])
    return {f"A→{i}": {p: parcels() for p in range(PERIODS)} for i in range(6)}


@pytest.fixture()
def routes():
    return quiet_routes(np.random.default_rng(5))


def flags(table):
    return {(r.route, r.period): r.cause for r in table[table.flagged].itertuples()}


def change(routes, period=7, prep=0.0, road=1.0, km=1.0, repeat=1):
    rows = routes["A→0"][period].copy()
    rows[:, diagnose.PREP] += prep
    rows[:, diagnose.TRANSIT] *= road
    rows[:, diagnose.KM] *= km
    rows[:, diagnose.TOTAL] = rows[:, diagnose.PREP] + rows[:, diagnose.TRANSIT] + 0.2
    routes["A→0"][period] = np.repeat(rows, repeat, axis=0)
    return routes


def test_quiet_routes_raise_no_flags(routes):
    table = diagnose.check_routes(routes)
    assert len(table) == 6 * (PERIODS - 3) and not table.flagged.any()


@pytest.mark.parametrize("what, cause", [
    (dict(prep=3.0), diagnose.SELLER), (dict(road=1.6), diagnose.TRANSPORT),
    (dict(road=1.6, km=1.4), diagnose.FARTHER), (dict(road=1.6, repeat=2), diagnose.PEAK),
])
def test_planted_problem_is_found_with_its_cause(routes, what, cause):
    found = flags(diagnose.check_routes(change(routes, **what)))
    assert found == {("A→0", 7): cause}


def test_a_peak_without_delay_is_no_problem(routes):
    assert flags(diagnose.check_routes(change(routes, repeat=3))) == {}


def test_the_rule_never_looks_ahead(routes):
    before = diagnose.check_routes(routes)
    after = diagnose.check_routes(change(routes, period=8, road=3.0, prep=5.0))
    early = lambda t: t[t.period < 8].drop(columns="cause").reset_index(drop=True)
    assert early(before).equals(early(after))
    assert set(flags(after)) == {("A→0", 8)}


def test_flagged_months_do_not_become_the_new_normal(routes):
    for period in (4, 5, 6, 7, 8):
        change(routes, period=period, road=1.8)
    table = diagnose.check_routes(routes)
    assert {p for _, p in flags(table)} >= {4, 5, 6, 7}
    normal = table[table.route == "A→0"].set_index("period").past_median_days
    assert normal[7] == pytest.approx(normal[4], rel=0.05)           # still compared with the quiet months


def test_few_parcels_or_short_history_are_not_judged(routes):
    routes["A→1"][6] = routes["A→1"][6][:20]
    table = diagnose.check_routes(routes)
    assert not ((table.route == "A→1") & (table.period == 6)).any()
    assert table.period.min() == diagnose.FEWEST_PAST_PERIODS


def test_small_routes_need_a_bigger_excess():
    rule = diagnose.Rule()
    assert diagnose.excess_needed(10_000, rule) == pytest.approx(0.10)
    assert diagnose.excess_needed(36, rule) == pytest.approx(3 * np.sqrt(0.16 / 36))


def test_slow_share_by_hand():
    share, limit = diagnose.slow_share(np.array([1.0, 9.0, 9.5, 10.0]), np.arange(1.0, 11.0))
    assert limit == pytest.approx(8.2) and share == 0.75


def test_shuffling_keeps_the_parcels_and_the_sizes(routes):
    routes["A→2"][3] = routes["A→2"][3][:50]
    mixed = diagnose.shuffle_periods(routes, np.random.default_rng(0))
    for route, periods in routes.items():
        assert {p: len(r) for p, r in periods.items()} == {p: len(r) for p, r in mixed[route].items()}
        total = lambda table: np.sort(np.concatenate(list(table.values()))[:, 1])
        assert np.array_equal(total(periods), total(mixed[route]))


def test_planting_reports_the_truth(routes):
    changed, truth = diagnose.plant(routes, [("A→3", 5), ("A→4", 6)], np.random.default_rng(1), share=1.0)
    assert set(truth) == {("A→3", 5), ("A→4", 6)}
    assert not np.array_equal(changed["A→3"][5][: 10], routes["A→3"][5][: 10])
    assert np.array_equal(changed["A→5"][5], routes["A→5"][5])


def test_planted_problems_have_the_stated_size(routes):
    """Every value lies between the two ends that the documents quote, and the small problems are smaller."""
    seen = {}
    for name, sizes in (("clear", diagnose.CLEAR), ("mild", diagnose.MILD)):
        candidates = [(route, period) for route in routes for period in range(3, PERIODS)]
        changed, truth = diagnose.plant(routes, candidates, np.random.default_rng(3), share=1.0, sizes=sizes)
        gaps = {kind: [] for kind in (diagnose.SELLER, diagnose.TRANSPORT, diagnose.PEAK, diagnose.FARTHER)}
        for (route, period), kind in truth.items():
            before, after = routes[route][period], changed[route][period]
            gaps[kind].append({diagnose.SELLER: after[0, diagnose.PREP] - before[0, diagnose.PREP],
                               diagnose.TRANSPORT: after[0, diagnose.TRANSIT] / before[0, diagnose.TRANSIT],
                               diagnose.PEAK: len(after) / len(before),
                               diagnose.FARTHER: after[0, diagnose.KM] / before[0, diagnose.KM]}[kind])
        for kind, (low, high) in ((diagnose.SELLER, sizes.seller_days), (diagnose.TRANSPORT, sizes.slower),
                                  (diagnose.PEAK, sizes.peak), (diagnose.FARTHER, sizes.farther)):
            assert low - 0.01 <= min(gaps[kind]) and max(gaps[kind]) <= high, (name, kind)
        seen[name] = np.mean(gaps[diagnose.TRANSPORT])
    assert seen["mild"] < seen["clear"]


def test_weekly_windows_around_the_truck_stoppage(monkeypatch):
    """The documents quote four windows: ten slow weeks from 12 February, four weeks from 23 April, the
    first week of the stoppage (21 May), and the two weeks after it. One week each is flagged at the edges."""
    weeks = pd.date_range("2018-01-01", "2018-07-30", freq="W-MON")
    flags = pd.to_datetime(["2018-02-05", "2018-02-12", "2018-04-16", "2018-05-14", "2018-05-21", "2018-06-04", "2018-06-11"])
    table = pd.DataFrame({"period": range(len(weeks)), "flagged": weeks.isin(flags)})
    monkeypatch.setattr(diagnose, "check_routes", lambda by_week: table)
    assert step7_diagnose.weekly_check(None) == {
        "ten_slow_weeks_from_12_february": {"checked": 10, "flagged": 2}, "four_weeks_before": {"checked": 4, "flagged": 1},
        "first_week_of_the_stoppage": {"checked": 1, "flagged": 1}, "two_weeks_after_that": {"checked": 2, "flagged": 1}}


def test_score_by_hand():
    checked = {("r", 1), ("r", 2), ("r", 3), ("r", 4)}
    out = diagnose.score(checked, {("r", 1): "x", ("r", 2): "x", ("z", 9): "x"}, {("r", 1), ("r", 3)})
    assert out == {"planted": 2, "flagged": 2, "found": 1, "clean": 2, "false_flags": 1}


def test_naive_rule_by_hand():
    rows = lambda total: np.column_stack([np.zeros(5), np.zeros(5), np.full(5, total), np.zeros(5)])
    routes = {"r": {0: rows(10.0), 1: rows(10.0), 2: rows(10.0), 3: rows(12.0), 4: rows(11.0)}}
    assert diagnose.naive_rule(routes) == {("r", 3)}
