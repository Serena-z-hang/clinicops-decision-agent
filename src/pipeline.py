"""Node logic for the ClinicOps graph, independent of LangGraph.

Each function takes the current state (a dict) and returns a dict of updates,
which is exactly the contract of a LangGraph node. `graph.py` wires these
into a StateGraph and adds the LLM tool-calling loop. Keeping the logic here
means it can be unit-tested without an LLM or LangGraph installed.

`run_deterministic()` runs the whole flow with no LLM (template answers).
It is used for tests and as the app's safe fallback.
"""

from __future__ import annotations

import re
from typing import Any

from src import brief, decision, tools
from src import config as cfg
from src.router import OFF_TOPIC_TEXT, REFUSAL_TEXT, route_question
from src.tools import EvidenceStore
from src.validate import validate_answer

MAX_COMPOSE_RETRIES = 1
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def initial_state(question: str, intent: str | None = None, site: str | None = None,
                  department: str | None = None) -> dict:
    return {
        "question": question,
        "intent": intent,  # preset by a UI button, or None for free text
        "site": site,
        "department": department,
        "metric": None,
        "route_note": "",
        "evidence": [],
        "trace": [],
        "path": "deterministic",
        "llm_error": None,
        "plan": None,
        "answer": "",
        "answer_source": "",
        "validation": None,
        "compose_attempts": 0,
    }


def _trace(state: dict, step: str, detail: Any = "") -> list:
    return state["trace"] + [{"step": step, "detail": detail}]


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------
def resolve_segment(data: dict, intent: str, site: str | None, department: str | None,
                    metric: str | None) -> tuple[str | None, str | None, str]:
    """Fill a missing site/department from the anomaly scan when possible."""
    if site and department:
        return site, department, ""
    anomalies = tools.scan_anomalies(data)["anomalies"]

    def pick(require_metric: bool):
        for a in anomalies:
            if site and a["site"] != site:
                continue
            if department and a["department"] != department:
                continue
            if require_metric and metric and a["kpi"] != metric:
                continue
            return a
        return None

    hit = pick(True) or pick(False)
    if hit:
        note = (f"Segment not fully specified; used the largest matching anomaly from the "
                f"network scan: {hit['site']} / {hit['department']}.")
        return hit["site"], hit["department"], note
    return site, department, ""


def route_node(state: dict, data: dict) -> dict:
    if state["intent"]:  # explicit intent from a UI button
        intent, site, dept, metric = state["intent"], state["site"], state["department"], None
        note = "Intent set by UI action."
    else:
        r = route_question(state["question"])
        intent, site, dept, metric = r.intent, r.site, r.department, r.metric
        note = f"Rule-based route: {r.reason}."

    if intent in ("investigate", "decide"):
        site, dept, seg_note = resolve_segment(data, intent, site, dept, metric)
        note = f"{note} {seg_note}".strip()
        if not (site and dept):
            intent = "clarify"
    return {
        "intent": intent, "site": site, "department": dept, "metric": metric,
        "route_note": note, "trace": _trace(state, "route", {"intent": intent, "note": note}),
    }


def route_decision(state: dict) -> str:
    """Conditional edge after routing."""
    return state["intent"]


# ---------------------------------------------------------------------------
# Simple deterministic answers
# ---------------------------------------------------------------------------
def refuse_node(state: dict, data: dict) -> dict:
    off_topic = "not about clinic operations" in state.get("route_note", "")
    return {"answer": OFF_TOPIC_TEXT if off_topic else REFUSAL_TEXT, "answer_source": "guardrail",
            "trace": _trace(state, "refuse")}


def clarify_node(state: dict, data: dict) -> dict:
    note = state.get("route_note", "")
    if "unknown site" in note:
        msg = ("That site is not in this network. Available sites: Site 1, Site 2, Site 3; "
               "departments: Pediatrics, Primary Care.")
    elif "outside data range" in note:
        msg = (f"The data covers {cfg.DATA_START:%b %d} – {cfg.DATA_END:%b %d, %Y} only, so I can't answer "
               f"for that period, and I don't forecast future weeks. Try a week in that range; last week is "
               f"{cfg.LAST_WEEK_START:%b %d} – {cfg.DATA_END:%b %d, %Y}.")
    else:
        msg = ("Please name a site and department, for example *Site 3 Primary Care*. "
               "No matching anomaly was found to infer it automatically.")
    return {
        "answer": msg,
        "answer_source": "deterministic", "trace": _trace(state, "clarify"),
    }


def lookup_node(state: dict, data: dict) -> dict:
    store = EvidenceStore(state["evidence"])
    if state["site"] and state["department"]:
        rec = tools.get_kpi_summary(data, store, state["site"], state["department"])
    elif state["site"] and not state["metric"]:
        rec = tools.get_kpi_summary(data, store, state["site"], None)
    else:
        rec = tools.kpi_table(data, store, state["metric"], site=state["site"])
    return {"evidence": store.as_list(), "answer": brief.template_lookup(rec, state["metric"]),
            "answer_source": "deterministic", "trace": _trace(state, "lookup", rec["tool"])}


def triage_node(state: dict, data: dict) -> dict:
    store = EvidenceStore(state["evidence"])
    rec = tools.scan_anomalies(data, store)
    return {"evidence": store.as_list(), "answer": brief.template_triage(rec),
            "answer_source": "deterministic", "trace": _trace(state, "triage", f"{len(rec['anomalies'])} anomalies")}


# ---------------------------------------------------------------------------
# Investigate / decide evidence
# ---------------------------------------------------------------------------
def ensure_evidence_node(state: dict, data: dict) -> dict:
    """After the agent loop: if the LLM collected no usable evidence,
    fall back to the deterministic evidence pack."""
    store = EvidenceStore(state["evidence"])
    has_compare = any(
        e["tool"] == "compare_periods" and e["args"].get("baseline") == "prior_week" for e in store.as_list()
    )
    if has_compare:
        return {"path": "llm_agent", "trace": _trace(state, "ensure_evidence", "agent evidence sufficient")}
    tools.evidence_pack(data, store, state["site"], state["department"])
    reason = state["llm_error"] or "agent did not collect the required comparison"
    return {"evidence": store.as_list(), "path": "fallback",
            "trace": _trace(state, "ensure_evidence", f"fallback evidence pack ({reason})")}


def decide_plan_node(state: dict, data: dict) -> dict:
    """Plan-and-execute: diagnose -> playbook options -> simulate each (all Python)."""
    store = EvidenceStore(state["evidence"])
    tools.compare_periods(data, store, state["site"], state["department"], "last_week", "prior_week")
    tools.event_lookup(data, store, state["site"], state["department"])
    plan = decision.plan_and_simulate(data, store, state["site"], state["department"])
    n = len(plan["options"])
    return {"evidence": store.as_list(), "plan": plan, "path": "plan_and_execute",
            "trace": _trace(state, "plan_and_simulate", f"{n} options simulated")}


# ---------------------------------------------------------------------------
# Compose + validate
# ---------------------------------------------------------------------------
def _template_answer(state: dict, data: dict, store: EvidenceStore) -> str:
    if state["intent"] == "decide":
        return brief.template_decide(state["site"], state["department"], state["plan"], store.as_list())
    if not store.by_tool("diagnose"):
        store.add("diagnose", {"site": state["site"], "department": state["department"]},
                  {"drivers": decision.diagnose(data, state["site"], state["department"]),
                   "note": "rule-based diagnosis used by the template fallback"})
    return brief.template_investigate(state["site"], state["department"], store.as_list())


def compose_node(state: dict, data: dict, llm: Any = None) -> dict:
    store = EvidenceStore(state["evidence"])
    attempts = state["compose_attempts"] + 1
    if llm is not None:
        try:
            messages = brief.compose_messages(state["intent"], state["question"], state["site"],
                                              state["department"], store.as_list())
            prev = state.get("validation")
            if prev and not prev["passed"]:
                messages.append(("human",
                    "Your previous draft failed validation. Unsupported numbers: "
                    f"{prev['unsupported_numbers']}; unknown evidence IDs: {prev['unknown_evidence_ids']}; "
                    f"citations present: {prev['has_citations']}. Rewrite using only numbers from the "
                    "EVIDENCE JSON and cite evidence IDs like [E1]."))
            resp = llm.invoke(messages)
            text = THINK_RE.sub("", getattr(resp, "content", str(resp))).strip()
            if "###" in text:
                return {"answer": text, "answer_source": "llm", "compose_attempts": attempts,
                        "trace": _trace(state, "compose", f"LLM draft (attempt {attempts})")}
            err = "LLM answer missing required format"
        except Exception as exc:  # network/model errors must not break the app
            err = f"{type(exc).__name__}: {exc}"[:200]
        answer = _template_answer(state, data, store)
        return {"answer": answer, "answer_source": "template", "llm_error": err, "evidence": store.as_list(),
                "compose_attempts": attempts, "trace": _trace(state, "compose", f"template fallback ({err})")}
    answer = _template_answer(state, data, store)
    return {"answer": answer, "answer_source": "template", "evidence": store.as_list(),
            "compose_attempts": attempts, "trace": _trace(state, "compose", "template (no LLM)")}


def validate_node(state: dict, data: dict) -> dict:
    result = validate_answer(state["answer"], state["evidence"])
    if (not result["passed"] and state.get("answer_source") == "llm"
            and state.get("compose_attempts", 0) > MAX_COMPOSE_RETRIES):
        # The rewrite also failed: never show an unvalidated LLM draft. Use the template,
        # which is built only from tool outputs, and say so in the trace.
        store = EvidenceStore(state["evidence"])
        answer = _template_answer(state, data, store)
        fallback = validate_answer(answer, store.as_list())
        reason = "LLM draft failed validation after one rewrite; replaced with template"
        return {"answer": answer, "answer_source": "template", "llm_error": reason, "evidence": store.as_list(),
                "validation": fallback,
                "trace": _trace(state, "validate", {"llm_draft": result, "fallback": reason,
                                                     "template_passed": fallback["passed"]})}
    return {"validation": result, "trace": _trace(state, "validate", "passed" if result["passed"] else result)}


def after_validate(state: dict) -> str:
    """Conditional edge: one retry for an LLM draft that failed validation."""
    v = state["validation"]
    if (not v["passed"] and state["answer_source"] == "llm"
            and state["compose_attempts"] <= MAX_COMPOSE_RETRIES):
        return "retry"
    return "done"


# ---------------------------------------------------------------------------
# Whole flow without LangGraph / LLM
# ---------------------------------------------------------------------------
def run_deterministic(question: str, data: dict, intent: str | None = None,
                      site: str | None = None, department: str | None = None) -> dict:
    state = initial_state(question, intent, site, department)
    state.update(route_node(state, data))
    intent = state["intent"]
    simple = {"out_of_scope": refuse_node, "clarify": clarify_node, "lookup": lookup_node, "triage": triage_node}
    if intent in simple:
        state.update(simple[intent](state, data))
        if intent in ("lookup", "triage"):
            state.update(validate_node(state, data))
        return state
    if intent == "investigate":
        state.update(ensure_evidence_node(state, data))
    else:
        state.update(decide_plan_node(state, data))
    state.update(compose_node(state, data, llm=None))
    state.update(validate_node(state, data))
    return state
