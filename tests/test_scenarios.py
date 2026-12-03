"""Tests for the synthetic data and KPI layer.

These tests prove the data foundation is correct BEFORE any LLM code is
written: every planted scenario is detectable by the KPI functions, normal
segments stay normal, and the raw data is internally consistent.

Run from the project root:
    python -m pytest
"""

from __future__ import annotations

import pandas as pd
import pytest

from src import config as cfg
from src import kpis
from src.data_generator import generate

LAST, PRIOR = cfg.LAST_WEEK_START, cfg.PRIOR_WEEK_START


@pytest.fixture(scope="session")
def data():
    return generate(cfg.RANDOM_SEED)


def kpi(data, week, site=None, dept=None):
    return kpis.compute_kpis(data, week, site, dept)


def wow(data, site, dept):
    """Last week vs prior week comparison for one segment."""
    return kpis.compare_weeks(kpi(data, LAST, site, dept), kpi(data, PRIOR, site, dept))


# ---------------------------------------------------------------------------
# Data integrity
# ---------------------------------------------------------------------------
def test_generator_is_deterministic():
    a = generate(cfg.RANDOM_SEED)["appointments"]
    b = generate(cfg.RANDOM_SEED)["appointments"]
    pd.testing.assert_frame_equal(a, b)


def test_enums_and_dates_are_valid(data):
    appts = data["appointments"]
    assert set(appts["appointment_status"]) <= set(cfg.APPOINTMENT_STATUSES)
    assert set(appts["patient_type"]) <= set(cfg.PATIENT_TYPES)
    assert (appts["request_date"] <= appts["appointment_date"]).all()
    assert (appts["appointment_date"].dt.weekday < 5).all(), "no weekend appointments"
    assert appts["appointment_date"].min() >= pd.Timestamp(cfg.DATA_START)
    assert appts["appointment_date"].max() <= pd.Timestamp(cfg.DATA_END)


def test_bookings_never_exceed_capacity(data):
    appts, cap = data["appointments"], data["provider_capacity"]
    keys = ["provider_id", "appointment_date"]
    booked = appts.groupby(keys).size().rename("booked").reset_index()
    booked_new = (
        appts[appts["patient_type"] == "new"].groupby(keys).size().rename("booked_new").reset_index()
    )
    cap = cap.rename(columns={"date": "appointment_date"})
    merged = cap.merge(booked, on=keys, how="left").merge(booked_new, on=keys, how="left")
    merged = merged.fillna({"booked": 0, "booked_new": 0})
    assert (merged["booked"] <= merged["available_slots"]).all()
    assert (merged["booked_new"] <= merged["new_patient_slots"]).all()
    absent = merged[merged["provider_availability_status"] == "absent"]
    assert (absent["booked"] == 0).all(), "absent providers have no appointments"


def test_baseline_is_realistic(data):
    for wk in kpis.week_starts()[: cfg.BASELINE_WEEKS]:
        k = kpi(data, wk)
        assert 0.07 <= k["no_show_rate"] <= 0.11
        assert 0.72 <= k["slot_utilization"] <= 0.85
        assert 6.0 <= k["new_patient_lead_time"] <= 8.0


# ---------------------------------------------------------------------------
# Planted scenarios
# ---------------------------------------------------------------------------
def test_scenario_a_capacity_reduction(data):
    sc = cfg.SCENARIOS["A"]
    cur = kpi(data, LAST, sc["site"], sc["department"])
    pri = kpi(data, PRIOR, sc["site"], sc["department"])
    cmp = kpis.compare_weeks(cur, pri)

    assert cur["available_slots"] <= 0.70 * pri["available_slots"]
    assert cur["providers_absent_days"] == 5
    assert cmp["completed_visits"]["meaningful"] and cmp["completed_visits"]["change"] < 0
    # Counter-intuitive but correct: utilization does NOT drop.
    assert not cmp["slot_utilization"]["meaningful"]
    assert not cmp["no_show_rate"]["meaningful"]


def test_scenario_b_reminder_failure(data):
    sc = cfg.SCENARIOS["B"]
    cur = kpi(data, LAST, sc["site"], sc["department"])
    pri = kpi(data, PRIOR, sc["site"], sc["department"])
    cmp = kpis.compare_weeks(cur, pri)

    assert cur["no_show_rate"] >= 2 * pri["no_show_rate"]
    assert cur["available_slots"] == pri["available_slots"]
    assert cmp["completed_visits"]["meaningful"] and cmp["completed_visits"]["change"] < 0
    assert cmp["slot_utilization"]["meaningful"] and cmp["slot_utilization"]["change"] < 0


def test_scenario_c_new_patient_bottleneck(data):
    sc = cfg.SCENARIOS["C"]
    site, dept = sc["site"], sc["department"]
    baseline = [kpi(data, wk, site, dept) for wk in kpis.week_starts()[: cfg.BASELINE_WEEKS]]
    base_lead = sum(k["new_patient_lead_time"] for k in baseline) / len(baseline)
    base_slots = sum(k["new_patient_slots"] for k in baseline) / len(baseline)
    cur = kpi(data, LAST, site, dept)

    assert cur["new_patient_slots"] <= 0.60 * base_slots
    assert cur["new_patient_lead_time"] >= 1.8 * base_lead
    assert not wow(data, site, dept)["completed_visits"]["meaningful"], "volume is stable"


def test_control_segment_is_normal(data):
    sc = cfg.SCENARIOS["CONTROL"]
    cmp = wow(data, sc["site"], sc["department"])
    for name, result in cmp.items():
        assert not result["meaningful"], f"control segment changed on {name}"


def test_only_planted_changes_are_meaningful(data):
    """Across every segment and every week, the only meaningful week-over-week
    changes are the ones we planted. This guarantees the agent's anomaly scan
    has a known correct answer."""
    a, b, c = cfg.SCENARIOS["A"], cfg.SCENARIOS["B"], cfg.SCENARIOS["C"]
    last = LAST.isoformat()
    expected = {
        (a["site"], a["department"], last, "completed_visits"),
        (b["site"], b["department"], last, "completed_visits"),
        (b["site"], b["department"], last, "no_show_rate"),
        (b["site"], b["department"], last, "slot_utilization"),
    } | {
        (c["site"], c["department"], wk.isoformat(), "new_patient_lead_time")
        for wk in c["weekly_overrides"]
    }

    weeks = kpis.week_starts()
    found = set()
    for site in cfg.SITES:
        for dept in cfg.DEPARTMENTS:
            for prev, cur in zip(weeks, weeks[1:]):
                cmp = kpis.compare_weeks(kpi(data, cur, site, dept), kpi(data, prev, site, dept))
                found |= {
                    (site, dept, cur.isoformat(), name) for name, r in cmp.items() if r["meaningful"]
                }
    assert found == expected


def test_events_exist_for_each_scenario(data):
    ev = data["operational_events"]
    counts = ev["event_type"].value_counts()
    assert counts.get(cfg.SCENARIOS["A"]["event_type"]) == 5
    assert counts.get(cfg.SCENARIOS["B"]["event_type"]) == 5
    assert counts.get(cfg.SCENARIOS["C"]["event_type"]) == 1
    assert counts.get(cfg.SCENARIOS["CONTROL"]["event_type"]) == 1


# ---------------------------------------------------------------------------
# Committed CSVs match the generator (catches a forgotten regeneration)
# ---------------------------------------------------------------------------
def test_committed_csvs_match_generator(data):
    if not (kpis.DATA_DIR / "appointments.csv").exists():
        pytest.skip("Run `python scripts/generate_data.py` first.")
    saved = kpis.load_data()
    for name in ("appointments", "provider_capacity", "operational_events"):
        assert len(saved[name]) == len(data[name]), f"{name}.csv is out of date"
    assert (
        saved["appointments"]["appointment_status"].value_counts().to_dict()
        == data["appointments"]["appointment_status"].value_counts().to_dict()
    )
