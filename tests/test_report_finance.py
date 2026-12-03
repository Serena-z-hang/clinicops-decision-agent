"""Tests for the illustrative financial layer and the Weekly Operations Review."""

from __future__ import annotations

import pytest

from src import config as cfg
from src import kpis, report, simulator, tools
from src.data_generator import generate
from src.pipeline import run_deterministic


@pytest.fixture(scope="module")
def data():
    return generate(cfg.RANDOM_SEED)


def _state(data, site, dept):
    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, site, dept)
    return simulator.state_from_kpis(cur, tools.baseline_kpis(data, site, dept))


def test_financials_follow_assumptions(data):
    st = _state(data, "Site 2", "Pediatrics")
    sim = simulator.simulate(st, add_slots=16, revenue_per_visit=100, provider_session_cost=500)
    f = sim["financials"]
    assert f["revenue_recovered_per_week"] == sim["impact"]["visits_recovered"] * 100
    assert f["direct_cost_per_week"] == 2 * 500  # 16 slots = 2 sessions
    assert f["net_impact_per_week"] == f["revenue_recovered_per_week"] - f["direct_cost_per_week"]


def test_no_levers_means_no_money(data):
    f = simulator.simulate(_state(data, "Site 1", "Pediatrics"))["financials"]
    assert f["revenue_recovered_per_week"] == f["direct_cost_per_week"] == 0


def test_decide_brief_includes_validated_dollars(data):
    res = run_deterministic("b", data, "decide", "Site 1", "Primary Care")
    assert "$" in res["answer"] and "illustrative" in res["answer"].lower()
    assert res["validation"]["passed"], res["validation"]


def test_weekly_review_covers_every_flagged_segment(data):
    r = report.build_weekly_review(data)
    flagged = {(f["site"], f["department"]) for f in r["flagged"]}
    assert flagged == {(cfg.SCENARIOS[k]["site"], cfg.SCENARIOS[k]["department"]) for k in ("A", "B", "C")}
    assert "Site 3 / Primary Care" in r["normal"]
    drivers = {f["driver"] for f in r["flagged"]}
    assert drivers == {"Provider capacity reduction", "No-show rate increase", "New-patient access bottleneck"}


def test_weekly_review_renders_and_includes_decisions(data):
    decision = {"time": "2026-12-03 14:00", "segment": "Site 1 / Primary Care",
                "option": "Restore automated reminders", "note": "IT ticket opened"}
    r = report.build_weekly_review(data, [decision])
    md, html = report.render_markdown(r), report.render_html(r)
    for text in (md, html):
        assert "Restore automated reminders" in text and "IT ticket opened" in text
        assert "Synthetic data" in text or "synthetic data" in text
    assert html.startswith("<!DOCTYPE html>") and html.endswith("</html>")
    assert "9.1% → 23.7%" in md
