"""The committed results, documents and web data belong together and contain nothing private."""
import json
import re
import subprocess

import pytest

import build_docs
from conftest import ROOT
from ecomnet.settings import read_json

TEMPLATES = sorted((ROOT / "docs" / "templates").glob("*.md"))


@pytest.fixture(scope="module")
def tracked():
    """Files that git knows about (everything except .venv, raw data and work files)."""
    listing = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True)
    names = [n for n in listing.stdout.split("\n") if n] if listing.returncode == 0 else []
    if not names:                                          # a plain copy without git
        names = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and not {".venv", "raw", "work", "__pycache__"} & set(p.parts)]
    return [ROOT / n.encode("latin1").decode("unicode_escape").encode("latin1").decode("utf-8").strip('"') if "\\" in n else ROOT / n for n in names]


def test_documents_match_the_results():
    """Nobody edited a number by hand and nobody forgot to rebuild the documents."""
    for path, text in build_docs.render_all().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run scripts/build_docs.py"


# numbers that may stand in a template: definitions, licences and facts with a source next to them
ALLOWED = {"3.11", "4.0", "0.1", "2.0", "95%", "18.22", "0.90", "0.93", "40%", "8%", "10%", "90%"}


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: p.name)
def test_result_numbers_are_never_typed_by_hand(template):
    text = template.read_text(encoding="utf-8")
    text = re.sub(r"\{\{\w+\}\}|https?://\S+|`[^`]*`", " ", text)
    typed = set(re.findall(r"\d+\.\d+%?|\d+%", text))
    assert typed <= ALLOWED


def test_every_fact_has_a_source():
    facts = build_docs.collect()
    assert set(facts.values) == set(facts.sources) and all(facts.sources.values())


def test_plan_is_the_same_everywhere():
    plan = read_json("plan.json")
    network = read_json("network.json")
    count = plan["recommended"]["count"]
    same = next(p for p in network["plans"] if p["count"] == count)
    assert plan["recommended"]["warehouses"] == same["warehouses"] == read_json("replay.json")["by_count"][str(count)]["warehouses"]
    assert plan["recommended"]["serve_by_state"] == same["serve_by_state"] == plan["by_count"][str(count)]
    assert same["meets_target"] and same["share_in_time"] >= network["target_share_in_time"]
    cheaper = [p for p in network["plans"] if p["meets_target"] and p["cost_per_order"] < same["cost_per_order"]]
    assert not cheaper


def test_costs_add_up():
    replay = read_json("replay.json")
    for part in [*replay["by_count"].values(), *replay["networks"].values(), *read_json("network.json")["plans"]]:
        assert sum(part["cost_parts"].values()) == pytest.approx(part["cost_per_order"], abs=0.005)


def test_solver_checks_passed():
    network = read_json("network.json")
    assert network["small_case_check"]["same_answer"] == network["small_case_check"]["cases"]
    assert max(r["gap"] for r in network["full_case_check"]) < 1e-6
    assert network["rules_against_integer_programme"]["greedy"]["average_gap"] >= 0


def test_replay_and_simulation_agree_in_normal_weeks():
    replay, stress = read_json("replay.json"), read_json("stress.json")["results"]["平常"]
    assert stress["今天"]["avg_days"]["average"] == pytest.approx(replay["networks"]["今天（真实）"]["avg_days"], abs=0.05)
    for count, row in replay["by_count"].items():
        assert stress[f"{count} 个仓"]["avg_days"]["average"] == pytest.approx(row["avg_days"], abs=0.05)
        assert stress[f"{count} 个仓"]["cost_per_order"]["average"] == pytest.approx(row["cost_per_order"], abs=0.2)


def test_data_quality_log_covers_all_orders():
    log = read_json("data_quality.json")
    assert sum(r["orders"] for r in log["reasons"]) == log["all_orders"]
    assert log["learning_orders"] + log["test_orders"] < log["usable_orders"]


def test_web_page_shows_the_results():
    text = (ROOT / "web" / "data.js").read_text(encoding="utf-8")
    page = json.loads(text[text.index("{"):text.rindex(";")])
    replay, stress = read_json("replay.json"), read_json("stress.json")
    for choice in page["choices"][1:]:
        row = replay["by_count"][str(choice["count"])]
        assert (choice["avg_days"], choice["share_in_time"], choice["cost_per_order"]) == (row["avg_days"], row["share_in_time"], row["cost_per_order"])
        assert sum(page["costs"]["1|6000"][choice["count"] - 1]) == pytest.approx(row["cost_per_order"], abs=0.01)
        assert page["stress"]["需求涨三成"][choice["count"]]["avg_days"] == stress["results"]["需求涨三成"][f"{choice['count']} 个仓"]["avg_days"]
    assert page["choices"][0]["avg_days"] == replay["networks"]["今天（真实）"]["avg_days"]


def test_web_page_needs_no_network():
    for name in ("index.html", "style.css", "app.js"):
        text = (ROOT / "web" / name).read_text(encoding="utf-8")
        links = [u for u in re.findall(r"https?://[^\s\"')]+", text) if "www.w3.org" not in u]
        assert links == [], name
        assert "fetch(" not in text and "@import" not in text


def test_no_raw_rows_and_nothing_private(tracked):
    """Real order ids are 32 hexadecimal digits; none may be in the repository. No local paths, mails or keys."""
    assert len(tracked) > 40
    assert not [p for p in tracked if "raw" in p.parts or "work" in p.parts]
    for path in tracked:
        if path.suffix in {".png"} or not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", text), path
        assert not re.search(r"[A-Za-z]:[/\\]+Users|/home/\w+|ghp_\w{20}|sk-\w{20}", text), path
        assert not re.search(r"[\w.+-]+@(?!users\.noreply)[\w-]+\.(com|cn|sg|net|org)\b", text), path
        assert "\r\n" not in text, path


def test_manifest_lists_the_six_files():
    manifest = json.loads((ROOT / "data" / "raw_manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 6 and len(manifest["commit"]) == 40
    assert manifest["total_bytes"] == sum(f["bytes"] for f in manifest["files"]) == 105041725
    assert all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) for f in manifest["files"])
