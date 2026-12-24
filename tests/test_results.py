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
PAGE = ("index.html", "app.js")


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
        names = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and not {".venv", "raw", "work", "__pycache__"} & set(p.relative_to(ROOT).parts)]
    return [ROOT / n for n in names]


def text_of(name):
    return build_docs.TARGETS[name].read_text(encoding="utf-8")


@pytest.mark.parametrize("check", consistency.CHECKS, ids=lambda c: c.__name__)
def test_committed_results(run, check):
    check(run)


def test_data_quality_log_covers_all_orders(run):
    log = run.data_quality
    assert sum(r["orders"] for r in log["reasons"]) == log["all_orders"]
    assert log["learning_orders"] + log["test_orders"] < log["usable_orders"]


# ---------- documents ----------

def test_documents_match_the_results():
    """Nobody edited a number by hand and nobody forgot to rebuild the documents."""
    for path, text in build_docs.render_all().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run scripts/build_docs.py"


# numbers that may stand in a template: definitions, licences, assumptions and facts with a source next to them
ALLOWED = {"3.11", "4.0", "5%", "20%", "90%", "95%", "18.22", "1.28", "1.05", "40%", "8%"}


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


def test_tables_show_the_rows_of_the_results(run):
    facts = build_docs.collect().values
    cells = lambda name: [[c.strip(" *") for c in row.strip("|").split("|")] for row in facts[name].split("\n")[2:]]
    main = cells("main_table")
    assert len(main) == 3 + len(run.replay["steps"]) and [row[5] for row in main[2:-1]] == [f"{s['extra_cost']:.2f}" for s in run.replay["steps"]]
    assert main[0][1] == f"{run.replay['today']['avg_days']:.2f}" and main[1][3] == f"{run.replay['step_one']['share_in_time']:.1%}"
    fees, lists, costs, steps = cells("fee_table"), cells("list_table"), cells("pilot_cost_table"), cells("next_table")
    contracts, longer, first = run.replay["contracts"], run.replay["lists_for_the_first_warehouse"], run.replay["steps"][0]
    offers = [*contracts["by_fee"], contracts["own_site"]]
    assert fees[0][1:] == [f"{r['reais_per_day']:.1f}" for r in offers] and fees[1][1:] == [f"{r['extra_cost_per_parcel']:.0f}" for r in offers]
    assert [(row[1], row[5], row[6], row[7]) for row in lists] == [(f"{r['products']:,}", *(f"{r[k]:.1f}" for k in ("reais_per_day", "reais_per_day_last_step", "own_site_reais_per_day"))) for r in longer]
    assert [costs[1][2], *costs[-1][1:]] == [f"+{run.assume['fee_per_parcel']:.0f}", f"+{first['extra_cost']:.2f}", f"+{first['extra_cost_per_parcel']:.0f}"]
    assert [row[1] for row in steps[:2]] == [f"{s['reais_per_day_last_step']:.1f}" for s in run.replay["steps"][:2]] and [row[1] for row in steps[3:]] == [f"{longer[2]['reais_per_day_last_step']:.1f}"]
    changes = cells("change_table")
    assert len(changes) == len(run.network["one_at_a_time"]) and "基准值" in changes[0][0] and changes[0][3] == f"{run.network['one_at_a_time'][0]['steps'][0]['price']:.1f}"
    for row, known, later in zip(cells("demand_table"), run.demand["result_known_on_decision_day"], run.demand["result_known_only_later"]):
        assert (row[0], row[2], row[4]) == (known["method"], str(known["starts"]), str(later["starts"]))


def test_the_readme_is_short():
    assert text_of("README.md").count("\n") <= 130


WORDS_TO_AVOID = ["落位", "对齐", "赋能", "抓手", "闭环", "从0到1", "从 0 到 1", "拉通", "颗粒度", "打法", "痛点", "沉淀", "链路"]


def test_plain_words(tracked):
    for path in tracked:
        if path.suffix in {".md", ".html"} or path.name in {"app.js", "assumptions.json"}:
            text = path.read_text(encoding="utf-8")
            assert not [w for w in WORDS_TO_AVOID if w in text], path.name


def test_withdrawn_claims_stay_out():
    """Volume thresholds, the doubled target, the forced assignment and the ladder of sites of our own are only mentioned
    in the record of changes. So are reasons and remedies that did not hold."""
    record = "## 改动记录"
    texts = [text_of(name).split(record)[0] for name in build_docs.TARGETS] + [(ROOT / "web" / name).read_text(encoding="utf-8") for name in PAGE]
    for text in texts:
        assert not re.search(r"翻倍|达标|任何单量|单量达到|第三步|平方根|300 个随机", text)
        assert not re.search(r"拖得最久|门槛定在 3 件|这个季度可能就不好卖|最近几个月的订单重算|大多数州照旧直发|改过[两三]次|两页的", text)
    assert record in text_of("设计说明.md") and "翻倍" in text_of("设计说明.md")


def test_every_term_of_the_glossary_is_used():
    others = "".join(text_of(name) for name in build_docs.TARGETS if name != "术语表.md") + "".join((ROOT / "web" / name).read_text(encoding="utf-8") for name in PAGE)
    glossary = text_of("术语表.md").split("## 用到的外部事实")[0]
    terms = [term for row in re.findall(r"^\| ([^|]+) \|", glossary, re.M) if row not in ("词",) for term in re.sub(r"（.*?）", "", row).split("、")]
    assert len(terms) > 20 and [t for t in terms if t.replace(" ", "") not in others.replace(" ", "")] == []


def test_the_documents_say_what_is_not_certain():
    """The weak points must stay visible: the test weeks were looked at, the contract is an assumption, a parcel costs a
    lot, the gain shrinks, the second city is open."""
    readme = text_of("README.md")
    for words in ("检验期不再是没看过的数据", "没有查到能核实的公开报价", "只有很看重速度的业务才值得开", "把握不大", "不管后来有没有卖掉", "样本只是平台订单的一部分", "AI 助手"):
        assert words in readme, words
    assert "决策日的数据分不出圣保罗" in text_of("规划方案.md") and "所以那个数只能当成下限" in text_of("核对与敏感性.md")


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
        text = text.replace('<a href="https://github.com/LUOaini1213/ecommerce-warehouse-network">', "")      # a link to click, nothing is loaded from it
        links = [u for u in re.findall(r"https?://[^\s\"')]+", text) if "www.w3.org" not in u]
        assert links == [], name
        assert "fetch(" not in text and "@import" not in text


def test_the_page_asks_one_question_and_compares_with_step_one():
    """It also says next to the question which contract the prices belong to."""
    script, page = ((ROOT / "web" / name).read_text(encoding="utf-8") for name in ("app.js", "index.html"))
    assert page.count("<input") == 1 and "你愿意为每单快一天多付多少钱？" in page
    assert page.index('id="price"') < page.index('id="contract"') < page.index('id="tiles"') and "按第三方仓算：每发一个包裹收" in script
    assert "比第一步快" in script and "比第一步贵" in script and "比今天" not in script
    used = set(re.findall(r'\$\("([\w-]+)"\)', script))
    assert used <= set(re.findall(r'id="([\w-]+)"', page))


def test_every_warehouse_on_the_map_has_its_own_colour(run):
    """Only for plans that the slider can reach."""
    script = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    colours = dict(re.findall(r"(\w\w): (\d)", re.search(r"const COLOR = \{(.*?)\}", script).group(1)))
    reached = [row["count"] for row in run.page["by_price"] if row["from"] <= run.page["highest_price"]]
    assert len(reached) >= 3
    for plan in run.page["plans"]:
        if plan["count"] in reached:
            used = [colours[w] for w in plan["warehouses"]]
            assert len(set(used)) == len(used), plan["warehouses"]


def test_no_raw_rows_and_nothing_private(tracked):
    """Real order, product and seller ids are 32 hexadecimal digits; none may be in the repository. No local paths, mails or keys."""
    assert len(tracked) > 40
    assert not [p for p in tracked if {"raw", "work"} & set(p.relative_to(ROOT).parts)]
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
