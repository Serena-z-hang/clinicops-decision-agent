"""Integration tests for the LangGraph workflow with a FAKE LLM.

These run only when langgraph and langchain-core are installed (SimonBB or
your laptop after `pip install -r requirements.txt`); otherwise they are
skipped. They check the graph wiring, the tool-calling loop, the validation
retry and the fallbacks. They do NOT test the real course model; use
`python eval/run_eval.py --mode llm` on SimonBB for that.
"""

from __future__ import annotations

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_core")

from langchain_core.messages import AIMessage  # noqa: E402

from src import config as cfg  # noqa: E402
from src import graph as G  # noqa: E402
from src.data_generator import generate  # noqa: E402

SEG = {"site": "Site 2", "department": "Pediatrics"}


@pytest.fixture(scope="module")
def data():
    return generate(cfg.RANDOM_SEED)


def _call(name: str, cid: str, **extra) -> dict:
    return {"name": name, "args": {**SEG, **extra}, "id": cid, "type": "tool_call"}


class FakeToolModel:
    """Scripted tool-calling model: compare -> capacity + events -> DONE."""

    def __init__(self, fail: bool = False):
        self.n, self.fail = 0, fail

    def invoke(self, messages):
        if self.fail:
            raise TimeoutError("simulated model timeout")
        self.n += 1
        if self.n == 1:
            return AIMessage(content="", tool_calls=[_call("compare_periods", "c1", baseline="prior_week")])
        if self.n == 2:
            return AIMessage(content="", tool_calls=[_call("capacity_check", "c2"), _call("event_lookup", "c3")])
        return AIMessage(content="DONE")


class FakeLLM:
    """First brief draft contains a fabricated number; the rewrite is clean."""

    def __init__(self, tool_fail: bool = False, compose_fail: bool = False):
        self.calls, self.tool_fail, self.compose_fail = 0, tool_fail, compose_fail

    def bind_tools(self, specs):
        assert {s["function"]["name"] for s in specs} >= {"compare_periods", "capacity_check"}
        return FakeToolModel(fail=self.tool_fail)

    def invoke(self, messages):
        if self.compose_fail:
            raise ConnectionError("simulated outage")
        self.calls += 1
        if self.calls == 1:
            return AIMessage(content="### Executive Summary\nVisits fell 188 -> 127 [E1]; 41.5% of slots were lost [E2].")
        return AIMessage(content="### Executive Summary\nCompleted visits fell 188 -> 127 [E1]; available slots fell "
                                 "33.3% [E2], coinciding with a provider absence [E3].")


def test_llm_agent_path_and_validation_retry(data):
    llm = FakeLLM()
    res = G.run(G.build_graph(data, llm), "Why did pediatric visits drop at Site 2 last week?")
    assert res["path"] == "llm_agent"
    assert [e["tool"] for e in res["evidence"]] == ["compare_periods", "capacity_check", "event_lookup"]
    assert res["answer_source"] == "llm" and res["compose_attempts"] == 2, "one rewrite after failed check"
    assert res["validation"]["passed"]
    steps = [t["step"] for t in res["trace"]]
    assert steps.count("tools") == 2 and steps.count("validate") == 2


def test_model_errors_fall_back_to_rules(data):
    res = G.run(G.build_graph(data, FakeLLM(tool_fail=True, compose_fail=True)),
                "Why did pediatric visits drop at Site 2 last week?")
    assert res["path"] == "fallback" and res["answer_source"] == "template"
    assert res["validation"]["passed"]
    assert "capacity" in res["answer"].lower()


@pytest.mark.parametrize("question,intent", [
    ("Why did no-shows spike at Site 1 Primary Care?", "investigate"),
    ("What should we do about the new-patient backlog at Site 3?", "decide"),
    ("What should the operations manager investigate first?", "triage"),
    ("Which clinic has the highest no-show rate?", "lookup"),
    ("Should this child get antibiotics?", "out_of_scope"),
    ("Why did visits drop at Site 9?", "clarify"),
])
def test_graph_without_llm_handles_every_intent(data, question, intent):
    res = G.run(G.build_graph(data, None), question)
    assert res["intent"] == intent
    if res.get("validation") is not None:
        assert res["validation"]["passed"], res["validation"]


def test_ui_button_intent_is_respected(data):
    res = G.run(G.build_graph(data, None), "button", intent="decide", site="Site 1", department="Primary Care")
    assert res["intent"] == "decide" and res["plan"]["options"][0]["option"] == "Restore automated reminders"


def test_make_llm_can_be_disabled(monkeypatch):
    monkeypatch.setenv("CLINICOPS_DISABLE_LLM", "1")
    assert G.make_llm() is None
