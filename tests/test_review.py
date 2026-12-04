"""Operations Agent (weekly review): tools, ranking and the rule-based path. No LLM needed."""

from __future__ import annotations

import pytest

from src import config as cfg
from src import review
from src.data_generator import generate
from src.tools import EvidenceStore


@pytest.fixture(scope="module")
def data():
    return generate(cfg.RANDOM_SEED)


def test_playbook_lists_options_for_each_driver(data):
    store = EvidenceStore()
    for driver in review.DRIVERS:
        rec = review.lookup_playbook(data, store, driver)
        assert len(rec["options"]) == 3
        assert all(o["option_id"] in review.OPTION_IDS for o in rec["options"])


def test_simulate_intervention_matches_decide_numbers(data):
    rec = review.simulate_intervention(data, EvidenceStore(), "Site 1", "Primary Care", "restore_reminders")
    assert rec["impact"]["visits_recovered"] == 30
    assert rec["financials"]["net_impact_per_week"] == 5550
    assert rec["driver_detected_in_segment"] is True


def test_bad_tool_arguments_come_back_as_errors(data):
    store = EvidenceStore()
    assert "error" in review.run_review_tool("simulate_intervention", data, store,
                                             {"site": "Site 9", "department": "Pediatrics", "option_id": "restore_reminders"})
    assert "error" in review.run_review_tool("lookup_playbook", data, store, {"driver": "weather"})
    assert "error" in review.run_review_tool("drop_tables", data, store, {})
    assert not store.items


def test_rule_based_review_ranks_all_planted_problems(data):
    r = review.run_review_deterministic(data)
    order = [row["segment"] for row in r["ranking"]["ranking"]]
    assert order == ["Site 1 / Primary Care", "Site 2 / Pediatrics", "Site 3 / Pediatrics"]
    assert r["ranking"]["not_flagged"] == ["Site 1 / Pediatrics", "Site 2 / Primary Care", "Site 3 / Primary Care"]
    assert r["path"] == "fallback" and r["validation"]["passed"], r["validation"]
    top = r["ranking"]["ranking"][0]
    assert top["best_net_option"]["option"] == "Restore automated reminders"


def test_rank_scores_are_transparent(data):
    r = review.run_review_deterministic(data)
    for row in r["ranking"]["ranking"]:
        assert row["priority_score"] == pytest.approx(row["urgency_score"] + row["impact_score"], abs=0.11)
        assert 0 <= row["priority_score"] <= 10


def test_finalize_only_fills_gaps(data):
    """If the agent already simulated a segment, finalize must not redo it."""
    state = review.initial_review_state()
    store = EvidenceStore()
    review.run_review_tool("scan_anomalies", data, store, {})
    review.run_review_tool("simulate_intervention", data, store,
                           {"site": "Site 1", "department": "Primary Care", "option_id": "restore_reminders"})
    state.update({"evidence": store.as_list(), "tool_calls_made": 2})
    out = review.finalize_node(state, data)
    auto = [t for t in out["trace"] if t.get("auto")]
    assert not any(t["tool"] == "scan_anomalies" for t in auto)
    assert not any(t["args"].get("site") == "Site 1" and t["tool"] == "simulate_intervention" for t in auto)
    assert out["path"] == "llm_agent+auto_completion"


def test_interaction_log_records_user_goal(data):
    r = review.run_review_deterministic(data, goal="Find our biggest operational risk this week.")
    assert r["interactions"][0] == {"t": 0.0, "type": "user→agent", "content": "Find our biggest operational risk this week."}
    assert any(i["type"] == "agent→user" for i in r["interactions"])
