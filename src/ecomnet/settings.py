"""Paths, assumptions and the table of the 27 states."""
import csv
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Data, results and web data live under HOME. The end-to-end test rebuilds an invented project in
# another folder (ECOMNET_HOME), with its own assumptions, and tries fewer cases (ECOMNET_QUICK=1).
HOME = Path(os.environ.get("ECOMNET_HOME", ROOT))
QUICK = os.environ.get("ECOMNET_QUICK") == "1"
RAW = HOME / "data" / "raw"
WORK = HOME / "data" / "work"
RESULTS = HOME / "results"
WEB = HOME / "web"
SQL = ROOT / "sql"
CONFIG = ROOT / "config"


def load_config(path=HOME / "config" / "assumptions.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def base_values(config=None):
    """The base value of every assumption, as a plain {name: number} dictionary."""
    config = config or load_config()
    return {**{key: item["base"] for key, item in config["assumptions"].items()}, "service_days": config["report"]["service_days"]}


def load_states(path=CONFIG / "states.csv"):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def rounded(value):
    """Plain Python numbers with six decimals. The documents round once more, so earlier rounding to few decimals
    could turn 4.748 into 4.75 and then into 4.8."""
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(item) for item in value]
    value = value.item() if hasattr(value, "item") else value                # numpy numbers -> plain numbers
    return round(value, 6) if isinstance(value, float) else value


def save_json(name, content, folder=RESULTS):
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(rounded(content), ensure_ascii=False, indent=1, allow_nan=False)
    (folder / name).write_text(text + "\n", encoding="utf-8", newline="\n")


def read_json(name, folder=RESULTS):
    return json.loads((folder / name).read_text(encoding="utf-8"))
