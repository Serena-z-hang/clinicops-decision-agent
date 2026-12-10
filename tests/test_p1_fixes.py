"""Fixes found in the 2026-12-08 audit: out-of-range dates and failed-validation fallback."""
from src import pipeline, review
from src.kpis import load_data
from src.router import out_of_range_period, route_question

DATA = load_data()


def test_out_of_range_dates_are_flagged():
    for q in ["How many visits did Site 1 have in January 2027?",
              "What was the no-show rate at Site 2 in December?",
              "Show visits at Site 3 for 2025",
              "Forecast next week's visits at Site 1",
              "What happened at Site 1 on 2026-12-15?",
              "Visits at Site 1 in May 2026"]:
        assert out_of_range_period(q), q
        assert route_question(q).intent == "clarify", q


def test_in_range_and_ordinary_words_are_not_flagged():
    for q in ["Why did no-shows spike at Site 1 Primary Care last week?",
              "What was utilization at Site 2 in November?",
              "Compare Site 3 visits in October 2026",
              "What may explain the drop at Site 2?",
              "What happened at Site 1 on 2026-11-24?"]:
        assert out_of_range_period(q) is None, q


def test_out_of_range_answer_states_the_data_window():
    state = pipeline.run_deterministic("How many visits did Site 1 have in January 2027?", DATA)
    assert state["intent"] == "clarify"
    assert "Nov 29, 2026" in state["answer"]
    assert "Site 1" not in state["answer"] or "visits" not in state["answer"].split("only")[0]


def _failed_llm_state():
    state = pipeline.run_deterministic("Why did no-shows go up at Site 1 Primary Care?", DATA)
    state.update(answer="### Summary\nVisits fell to 777 [E1].", answer_source="llm",
                 compose_attempts=pipeline.MAX_COMPOSE_RETRIES + 1)
    return state


def test_failed_rewrite_falls_back_to_template():
    state = _failed_llm_state()
    out = pipeline.validate_node(state, DATA)
    assert out["answer_source"] == "template"
    assert out["validation"]["passed"]
    assert "777" not in out["answer"]
    assert "replaced with template" in out["llm_error"]


def test_first_failure_still_gets_a_retry():
    state = _failed_llm_state()
    state["compose_attempts"] = 1
    out = pipeline.validate_node(state, DATA)
    assert "answer" not in out and not out["validation"]["passed"]
    state.update(out)
    assert pipeline.after_validate(state) == "retry"


def test_review_failed_rewrite_falls_back_to_template():
    state = review.run_review_deterministic(DATA)
    state.update(answer="### Executive summary\nRevenue at risk is $999,999 [E1].", answer_source="llm",
                 compose_attempts=2)
    out = review.validate_review_node(state, DATA)
    assert out["answer_source"] == "template" and out["validation"]["passed"]
    assert "999,999" not in out["answer"]
