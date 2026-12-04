"""Headless UI tests with Streamlit's AppTest (no browser, no LLM).

Run only when streamlit is installed; otherwise skipped.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

os.environ["CLINICOPS_DISABLE_LLM"] = "1"  # never call the real model from tests
APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGES = ["Dashboard", "Operations Agent", "AI Operations Analyst", "What-if Simulator", "Weekly Review", "About & Method"]


def _app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_dashboard_shows_four_kpis():
    at = _app()
    assert len(at.metric) == 4


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(page):
    at = _app()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, at.exception


def test_recommend_button_runs_decide_route():
    at = _app()
    at.button(key="dec-Site 1-Primary Care").click().run()
    assert not at.exception, at.exception
    res = at.session_state["last_result"]
    assert res["intent"] == "decide"
    assert res["validation"]["passed"]


def test_guardrail_from_free_text():
    at = _app()
    at.sidebar.radio[0].set_value("AI Operations Analyst").run()
    at.text_input[0].input("Should this child get antibiotics for an ear infection?")
    next(b for b in at.button if b.label == "Analyze").click().run()
    assert not at.exception, at.exception
    assert at.session_state["last_result"]["intent"] == "out_of_scope"


def test_weekly_review_page_offers_downloads():
    at = _app()
    at.sidebar.radio[0].set_value("Weekly Review").run()
    assert not at.exception, at.exception
    assert "Weekly Operations Review" in " ".join(m.value for m in at.markdown)


def test_dollar_amounts_are_escaped_for_markdown():
    """Streamlit renders text between two '$' as LaTeX; the brief must escape them."""
    at = _app()
    at.button(key="dec-Site 1-Primary Care").click().run()
    shown = " ".join(m.value for m in at.markdown)
    assert "\\$5,550" in shown


def test_dashboard_button_runs_operations_agent():
    at = _app()
    next(b for b in at.button if "Run the Operations Agent" in b.label).click().run()
    assert not at.exception, at.exception
    res = at.session_state["review_result"]
    assert [r["segment"] for r in res["ranking"]["ranking"]][0] == "Site 1 / Primary Care"
    assert res["validation"]["passed"]
