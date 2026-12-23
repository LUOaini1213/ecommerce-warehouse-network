"""The committed results, documents and web data belong together and contain nothing private."""
import json
import re
import subprocess

import pytest

import build_docs
import consistency
import run_all
from conftest import ROOT

TEMPLATES = sorted((ROOT / "docs" / "templates").glob("*.md"))


@pytest.fixture(scope="module")
def run():
    return consistency.Run(ROOT)


@pytest.fixture(scope="module")
def tracked():
    """Files that git knows about (everything except .venv, raw data and work files)."""
    command = ["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"]
    listing = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    names = [n for n in listing.stdout.split("\n") if n] if listing.returncode == 0 else []
    if not names:                                          # a plain copy without git
        names = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and not {".venv", "raw", "work", "__pycache__"} & set(p.parts)]
    return [ROOT / n for n in names]


@pytest.mark.parametrize("check", consistency.CHECKS, ids=lambda c: c.__name__)
def test_committed_results(run, check):
    check(run)


def test_replay_and_simulation_agree(run):
    consistency.replay_and_simulation_agree(run, days=0.05, reais=0.2)


def test_data_quality_log_covers_all_orders(run):
    log = run.data_quality
    assert sum(r["orders"] for r in log["reasons"]) == log["all_orders"]
    assert log["learning_orders"] + log["test_orders"] < log["usable_orders"]


# ---------- documents ----------

def test_documents_match_the_results():
    """Nobody edited a number by hand and nobody forgot to rebuild the documents."""
    for path, text in build_docs.render_all().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run scripts/build_docs.py"


# numbers that may stand in a template: definitions, licences and facts with a source next to them
ALLOWED = {"3.11", "4.0", "90%", "95%", "18.22", "1.28", "1.05", "40%", "8%", "10%"}


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: p.name)
def test_result_numbers_are_never_typed_by_hand(template):
    text = template.read_text(encoding="utf-8")
    text = re.sub(r"\{\{\w+\}\}|https?://\S+|`[^`]*`", " ", text)
    typed = set(re.findall(r"\d+\.\d+%?|\d+%", text))
    assert typed <= ALLOWED


def test_every_fact_has_a_source_and_is_used():
    facts = build_docs.collect()
    assert set(facts.values) == set(facts.sources) and all(facts.sources.values())
    used = {name for t in TEMPLATES for name in re.findall(r"\{\{(\w+)\}\}", t.read_text(encoding="utf-8"))}
    assert set(facts.values) == used


def test_sensitivity_table_starts_with_its_own_base(run):
    """Costs in this table must be read against its first row, which is the plan on the learning orders."""
    rows = build_docs.collect().values["sensitivity_table"].split("\n")
    assert "基准值" in rows[2] and f"{run.plan['recommended']['cost_per_order']:.1f}" in rows[2]
    assert len(rows) == 2 + len(run.network["one_at_a_time"])


def test_demand_table_shows_the_number_of_start_weeks(run):
    rows = build_docs.collect().values["demand_table"].split("\n")[2:]
    for row, known, later in zip(rows, run.demand["result_known_on_decision_day"], run.demand["result_known_only_later"]):
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert (cells[0], cells[2], cells[4]) == (known["method"], str(known["starts"]), str(later["starts"]))


WORDS_TO_AVOID = ["落位", "对齐", "赋能", "抓手", "闭环", "从0到1", "从 0 到 1",       # slang
                  "干线（卖家到仓）", "风险合并"]                                    # not what planners call these things


def test_plain_words(tracked):
    for path in tracked:
        if path.suffix in {".md", ".html"} or path.name in {"app.js", "assumptions.json"}:
            text = path.read_text(encoding="utf-8")
            assert not [w for w in WORDS_TO_AVOID if w in text], path.name


# ---------- the runner ----------

def test_the_runner_shows_why_a_step_failed(tmp_path, monkeypatch):
    """On a Chinese-language Windows the error text must arrive readable, not crash the runner."""
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    step = tmp_path / "step.py"
    step.write_text("print('运费 − 同州')\nraise SystemExit('缺少数据文件')\n", encoding="utf-8")
    code, printed = run_all.run_step(step)
    assert code == 1 and "运费 − 同州" in printed and "缺少数据文件" in printed


def test_the_runner_survives_unreadable_output(tmp_path):
    step = tmp_path / "step.py"
    step.write_text("import sys\nsys.stdout.buffer.write(b'\\xd7\\xff ok')\n", encoding="utf-8")
    code, printed = run_all.run_step(step)
    assert code == 0 and "ok" in printed


# ---------- web page and repository ----------

def test_web_page_needs_no_network():
    for name in ("index.html", "style.css", "app.js"):
        text = (ROOT / "web" / name).read_text(encoding="utf-8")
        links = [u for u in re.findall(r"https?://[^\s\"')]+", text) if "www.w3.org" not in u]
        assert links == [], name
        assert "fetch(" not in text and "@import" not in text


def test_page_wording_is_fair():
    """The page must not call opening one warehouse 'the cheapest', must compare with step one, and
    must say which of its numbers for today are simulated."""
    script, page = ((ROOT / "web" / name).read_text(encoding="utf-8") for name in ("app.js", "index.html"))
    assert "如果一定要开仓，只看钱最便宜的是" in script and "开仓的好处" not in script
    assert "D.stress_quick_sellers[name]" in script and "不开仓，卖家下一个工作日交货" in script
    assert '这里的"今天"也是模拟的' in script and '只有"三种麻烦"那一节的"今天"是模拟的' in page
    assert "`${r.count} 个仓`, r, " in script                  # short row names, so that the table fits on a phone


def test_every_warehouse_of_a_choice_has_its_own_colour(run):
    script = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    colours = dict(re.findall(r"(\w\w): (\d)", re.search(r"const COLOR = \{(.*?)\}", script).group(1)))
    for choice in run.page["choices"]:
        used = [colours[w] for w in choice["warehouses"]]
        assert len(set(used)) == len(used), choice["warehouses"]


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
