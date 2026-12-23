"""Paths, assumptions and the table of the 27 states."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
WORK = ROOT / "data" / "work"
RESULTS = ROOT / "results"
SQL = ROOT / "sql"
CONFIG = ROOT / "config"


def load_config(path=CONFIG / "assumptions.json"):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def base_values(config=None):
    """The base value of every assumption, as a plain {name: number} dictionary."""
    config = config or load_config()
    values = {key: item["base"] for key, item in config["assumptions"].items()}
    values.update({k: v for k, v in config["targets"].items() if k != "note"})
    return values


def load_states(path=CONFIG / "states.csv"):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def save_json(name, content, folder=RESULTS):
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(content, ensure_ascii=False, indent=1, allow_nan=False,
                      default=lambda value: value.item())   # numpy numbers -> plain numbers
    (folder / name).write_text(text + "\n", encoding="utf-8", newline="\n")


def read_json(name, folder=RESULTS):
    return json.loads((folder / name).read_text(encoding="utf-8"))
