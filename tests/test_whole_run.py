"""The real scripts, run from start to end on the invented data in another folder.

Every number of this run is meaningless, but the results must belong together. This is the only
place where a mistake in scripts/step1 to step8 (not in src/) can show up in the offline tests.
"""
import os
import shutil
import subprocess
import sys

import duckdb
import pytest

import consistency
from conftest import FIXTURE, ROOT

STEPS = ("step1_data", "step3_demand", "step4_network", "step5_replay", "step6_stress", "step8_web")
RUN = "import " + ", ".join(STEPS) + "\n" + "\n".join(f"{step}.main()" for step in STEPS)


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    folder = tmp_path_factory.mktemp("invented")
    shutil.copytree(FIXTURE, folder / "data" / "raw")
    env = {**os.environ, "ECOMNET_HOME": str(folder), "ECOMNET_QUICK": "1", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", RUN], cwd=ROOT / "scripts", env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr[-3000:]
    return folder


@pytest.fixture(scope="module")
def run(home):
    return consistency.Run(home)


@pytest.mark.parametrize("check", consistency.CHECKS, ids=lambda c: c.__name__)
def test_invented_run(run, check):
    check(run)


def test_replay_and_simulation_agree(run):
    consistency.replay_and_simulation_agree(run, days=0.6)


def test_the_target_is_twice_what_customers_see_today(run, home):
    """Recomputed from the orders with plain SQL: today's share in seven days per state, weighted by the forecast."""
    con = duckdb.connect(str(home / "data" / "work" / "orders.duckdb"), read_only=True)
    share = dict(con.execute("""SELECT to_state, avg((total_days <= 7)::INT) FROM orders
        WHERE bought_at >= '2017-03-01' AND bought_at < '2018-03-01' AND delivered_at < '2018-04-02' GROUP BY 1""").fetchall())
    con.close()
    forecast = {s: max(v, 0.1) for s, v in run.demand["forecast_per_week"].items()}
    today = sum(share[s] * v for s, v in forecast.items()) / sum(forecast.values())
    assert run.network["today"]["share_in_time"] == pytest.approx(today, abs=2e-4)
    assert run.network["target_share_in_time"] == pytest.approx(2 * today, abs=2e-4)


def test_later_months_are_judged_by_the_same_rule(run):
    """The check must be able to give another answer than the frozen plan: it uses the target, not the plan's own speed."""
    later = run.replay["rule_on_later_months"]
    assert later["target_set_on_the_decision_day"] == run.network["target_share_in_time"]
    assert later["twice_the_share_of_these_months"] == pytest.approx(2 * later["today_share_in_time"], abs=2e-4)
    for key, target in (("cheapest_plan_for_that_target", later["target_set_on_the_decision_day"]), ("cheapest_plan_for_twice_the_share", later["twice_the_share_of_these_months"])):
        plan = later[key]
        assert plan["warehouses"] is None or plan["share_in_time"] >= target - 1e-4
    assert later["share_in_time_with_all_27_cities_open"] >= max(p["share_in_time"] for p in (later["cheapest_plan_for_that_target"],) if p["warehouses"])
