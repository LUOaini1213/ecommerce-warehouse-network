"""Shared fixtures. The whole suite runs offline on invented data: any socket connection fails."""
import socket
from pathlib import Path

import pytest

from ecomnet import data, formulas
from ecomnet.settings import base_values, load_config, load_states

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixture"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise RuntimeError("network access is not allowed in tests")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)


@pytest.fixture(scope="session")
def con():
    """The invented CSV files, cleaned with the real SQL files, in memory."""
    connection = data.build(FIXTURE)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def config():
    return load_config()


@pytest.fixture(scope="session")
def assume(config):
    return base_values(config)


@pytest.fixture(scope="session")
def states():
    return load_states()


@pytest.fixture(scope="session")
def orders(con, states):
    return formulas.add_labels(data.table(con, "orders"), states)


@pytest.fixture(scope="session")
def capitals(con):
    return data.table(con, "capitals")[["state", "lat", "lng"]].to_dict("records")


@pytest.fixture(scope="session")
def learned(orders):
    """Formulas fitted on the invented orders."""
    return formulas.fit_freight(orders), formulas.fit_days(orders)
