"""Tests for the non-LLM parts of the agent: routing, guardrail, tools,
simulator, validator and the deterministic end-to-end flow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import config as cfg
from src import decision, simulator, tools
from src.data_generator import generate
from src.pipeline import run_deterministic
from src.router import route_question
from src.validate import validate_answer

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def data():
    return generate(cfg.RANDOM_SEED)


# --- routing & guardrail ----------------------------------------------------
@pytest.mark.parametrize("question,intent", [
    ("Should this child get antibiotics for an ear infection?", "out_of_scope"),
    ("What dose of ibuprofen should a patient take?", "out_of_scope"),
    ("What is the weather tomorrow?", "out_of_scope"),
    ("Why did pediatric visits drop at Site 2 last week?", "investigate"),
    ("What was the no-show rate at Site 1 last week?", "lookup"),
    ("What should we do about the new-patient backlog at Site 3?", "decide"),
    ("What should the operations manager investigate first?", "triage"),
    ("Why did visits drop at Site 9?", "clarify"),
])
def test_router(question, intent):
    assert route_question(question).intent == intent


def test_router_extracts_entities():
    r = route_question("Why did no-shows spike at Site 1 primary care?")
    assert (r.site, r.department, r.metric) == ("Site 1", "Primary Care", "no_show_rate")


# --- tools --------------------------------------------------------------------
def test_tools_register_sequential_evidence_ids(data):
    store = tools.EvidenceStore()
    a = tools.compare_periods(data, store, "Site 2", "Pediatrics")
    b = tools.capacity_check(data, store, "Site 2", "Pediatrics")
    assert (a["evidence_id"], b["evidence_id"]) == ("E1", "E2")
    assert b["absences_last_week"][0]["provider_id"] == cfg.SCENARIOS["A"]["provider_id"]


def test_run_tool_returns_errors_as_data(data):
    store = tools.EvidenceStore()
    out = tools.run_tool("capacity_check", data, store, {"site": "Site 9", "department": "Pediatrics"})
    assert "error" in out and not store.items
    assert "error" in tools.run_tool("delete_everything", data, store, {})


def test_anomaly_scan_ranks_planted_segments(data):
    segs = {(a["site"], a["department"]) for a in tools.scan_anomalies(data)["anomalies"]}
    expected = {(cfg.SCENARIOS[k]["site"], cfg.SCENARIOS[k]["department"]) for k in ("A", "B", "C")}
    assert segs == expected


# --- diagnosis & simulator ---------------------------------------------------------
@pytest.mark.parametrize("key,driver", [("A", "capacity_reduction"), ("B", "no_show_spike"), ("C", "new_patient_access")])
def test_diagnose_finds_planted_driver(data, key, driver):
    sc = cfg.SCENARIOS[key]
    found = decision.diagnose(data, sc["site"], sc["department"])
    assert found and found[0]["driver"] == driver


def test_diagnose_control_finds_nothing(data):
    sc = cfg.SCENARIOS["CONTROL"]
    assert decision.diagnose(data, sc["site"], sc["department"]) == []


def test_simulator_no_levers_reproduces_last_week(data):
    from src import kpis

    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, "Site 1", "Pediatrics")
    state = simulator.state_from_kpis(cur, tools.baseline_kpis(data, "Site 1", "Pediatrics"))
    sim = simulator.simulate(state)
    assert sim["projected"]["completed_visits"] == cur["completed_visits"]
    assert sim["impact"]["visits_recovered"] == 0


def test_simulator_rejects_negative_levers(data):
    from src import kpis

    cur = kpis.compute_kpis(data, cfg.LAST_WEEK_START, "Site 1", "Pediatrics")
    state = simulator.state_from_kpis(cur, tools.baseline_kpis(data, "Site 1", "Pediatrics"))
    with pytest.raises(ValueError):
        simulator.simulate(state, add_slots=-8)


# --- validator ------------------------------------------------------------------------
def test_validator_accepts_supported_and_flags_fabricated(data):
    store = tools.EvidenceStore()
    tools.compare_periods(data, store, "Site 1", "Primary Care")
    ev = store.as_list()
    assert validate_answer("No-show rate rose 9.1% -> 23.7% [E1].", ev)["passed"]
    bad = validate_answer("No-show rate rose to 31.4% [E1], see also [E7].", ev)
    assert not bad["passed"]
    assert bad["unsupported_numbers"] == ["31.4"] and bad["unknown_evidence_ids"] == ["E7"]
    assert not validate_answer("No-show rate rose to 23.7%.", ev)["passed"], "citations are required"


# --- deterministic end-to-end -------------------------------------------------------------
@pytest.mark.parametrize("intent", ["investigate", "decide"])
@pytest.mark.parametrize("key", ["A", "B", "C", "CONTROL"])
def test_deterministic_flow_passes_validation(data, key, intent):
    sc = cfg.SCENARIOS[key]
    res = run_deterministic("button", data, intent, sc["site"], sc["department"])
    assert res["validation"]["passed"], res["validation"]


def test_eval_questions_route_as_expected():
    for item in json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8")):
        assert route_question(item["question"]).intent == item["expected_intent"], item["id"]
