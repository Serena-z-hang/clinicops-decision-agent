"""Operations Agent graph with a FAKE LLM (needs langgraph + langchain-core; skipped otherwise)."""

from __future__ import annotations

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_core")

from langchain_core.messages import AIMessage  # noqa: E402

from src import config as cfg  # noqa: E402
from src import graph as G  # noqa: E402
from src.data_generator import generate  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return generate(cfg.RANDOM_SEED)


def call(name, cid, **args):
    return {"name": name, "args": args, "id": cid, "type": "tool_call"}


S1 = {"site": "Site 1", "department": "Primary Care"}
SCRIPT_PARTIAL = [
    [call("scan_anomalies", "a")],
    [call("compare_periods", "b", baseline="prior_week", **S1), call("diagnose_segment", "c", **S1)],
    [call("lookup_playbook", "d", driver="no_show_spike")],
    [call("simulate_intervention", "e", option_id="restore_reminders", **S1)],
    [call("rank_actions", "f")],
]


class FakeToolModel:
    def __init__(self, script, fail=False):
        self.script, self.i, self.fail = script, 0, fail

    def invoke(self, messages):
        if self.fail:
            raise TimeoutError("simulated timeout")
        if self.i < len(self.script):
            self.i += 1
            step = self.script[self.i - 1]
            if step == "DONE":
                return AIMessage(content="DONE")
            return AIMessage(content="", tool_calls=step)
        return AIMessage(content="DONE")


class FakeLLM:
    def __init__(self, script, fail=False):
        self.script, self.fail = script, fail

    def bind_tools(self, specs):
        names = {s["function"]["name"] for s in specs}
        assert {"scan_anomalies", "lookup_playbook", "simulate_intervention", "rank_actions"} <= names
        return FakeToolModel(self.script, self.fail)

    def invoke(self, messages):
        if self.fail:
            raise ConnectionError("down")
        return AIMessage(content="no headings here")  # forces the template fallback for the brief


def test_agent_path_with_auto_completion(data):
    """Agent covers Site 1 only, ignores the self-check -> safety net completes the rest."""
    r = G.run_review(G.build_review_graph(data, FakeLLM(SCRIPT_PARTIAL)))
    reflect = [t for t in r["trace"] if t.get("step") == "reflect"]
    assert len(reflect) == 1 and "gaps found" in reflect[0]["detail"]
    agent_tools = [t["tool"] for t in r["trace"] if t.get("step") == "tool" and not t["auto"]]
    assert agent_tools[:3] == ["scan_anomalies", "compare_periods", "diagnose_segment"]
    assert r["tool_calls_made"] == 6
    assert r["path"] == "llm_agent+auto_completion"   # the agent skipped Site 2 and Site 3
    assert [row["segment"] for row in r["ranking"]["ranking"]][0] == "Site 1 / Primary Care"
    assert r["validation"]["passed"], r["validation"]
    assert any(i["type"] == "agent→tool" for i in r["interactions"])


def test_complete_agent_needs_no_completion(data):
    script = [[call("scan_anomalies", "a")]]
    segs = [("Site 1", "Primary Care", "no_show_spike", ["restore_reminders"]),
            ("Site 2", "Pediatrics", "capacity_reduction", ["backfill_full", "backfill_partial"]),
            ("Site 3", "Pediatrics", "new_patient_access", ["restore_template"])]
    n = 0
    for site, dept, driver, opts in segs:
        seg = {"site": site, "department": dept}
        script.append([call("diagnose_segment", f"d{n}", **seg), call("lookup_playbook", f"p{n}", driver=driver)])
        script.append([call("simulate_intervention", f"s{n}{o}", option_id=o, **seg) for o in opts])
        n += 1
    script.append([call("rank_actions", "r")])
    r = G.run_review(G.build_review_graph(data, FakeLLM(script)))
    assert r["path"] == "llm_agent"
    assert not any(t.get("auto") for t in r["trace"])


def test_model_failure_falls_back_to_rules(data):
    r = G.run_review(G.build_review_graph(data, FakeLLM([], fail=True)))
    assert r["path"] == "fallback" and r["answer_source"] == "template"
    assert r["validation"]["passed"]


def test_stream_yields_each_node(data):
    nodes = [n for n, _ in G.stream_review(G.build_review_graph(data, None))]
    assert nodes[0] == "start" and "finalize" in nodes and nodes[-1] == "validate"


def test_self_check_makes_agent_close_gaps(data):
    """After DONE, the self-check lists gaps; the agent continues and finishes the review itself."""
    s2 = {"site": "Site 2", "department": "Pediatrics"}
    s3 = {"site": "Site 3", "department": "Pediatrics"}
    script = SCRIPT_PARTIAL + ["DONE",
        [call("diagnose_segment", "g1", **s2), call("diagnose_segment", "g2", **s3)],
        [call("lookup_playbook", "g3", driver="capacity_reduction"), call("lookup_playbook", "g4", driver="new_patient_access")],
        [call("simulate_intervention", "g5", option_id="backfill_full", **s2),
         call("simulate_intervention", "g6", option_id="restore_template", **s3)],
        [call("rank_actions", "g7")]]
    r = G.run_review(G.build_review_graph(data, FakeLLM(script)))
    assert r["path"] == "llm_agent", [t for t in r["trace"] if t.get("auto")]
    assert r["tool_calls_made"] == 6 + 7
    assert any(i["type"] == "system→agent" for i in r["interactions"])
